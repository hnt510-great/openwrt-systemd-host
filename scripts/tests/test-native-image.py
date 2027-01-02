#!/usr/bin/env python3
"""Unit tests for scripts/native-image.py."""

import gzip
import io
import json
from pathlib import Path
import shutil
import struct
import subprocess
import sys
import tarfile
import tempfile
import unittest
from unittest import mock
import uuid


REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT / 'scripts'))
from apk_world import finalize_world
from native_build.apk import verify_apk_batches
from native_build.hashing import sha256_file
from native_build.image import audit, common, disk, installer, repository, selection
from native_build.image.rootfs import check_amd64_modules, copy_installer_overlay, prepare_rootfs
from native_build.kernel import packaging, verification
from native_build.root import toolchain_packages


class NativeImageTest(unittest.TestCase):
    def test_live_firmware_uses_only_requested_firmware_from_both_tracks(self):
        repo = {'packages': [
            {'name': 'ethernet-blob', 'source': 'kernel:firmware/vendor'},
            {'name': 'wireless-regdb', 'source': 'package/firmware/wireless-regdb'},
            {'name': 'repo-only', 'source': 'kernel:firmware/vendor'},
            {'name': 'grub2-efi', 'source': 'kernel:boot/grub2'},
            {'name': 'qemu-firmware-efi', 'source': 'package/feeds/packages/qemu'},
        ]}
        specs = ['wireless-regdb', 'grub2-efi', 'ethernet-blob=1-r2', 'qemu-firmware-efi']
        self.assertEqual(installer.selected_firmware(repo, specs), ['ethernet-blob', 'wireless-regdb'])
        self.assertEqual(installer.selected_firmware(repo, []), [])

    def test_live_firmware_with_development_amd64_group(self):
        # Imported development groups have no support_packages. Userspace builds the firmware.
        release, version = '7.4.0-1-amd64', '7.4.0-r1'
        km = dict(schema_version=3, kernel_release=release, sequence=1,
                  packages={name: dict(version=version) for name in packaging.graph(release, version)})
        repo = {'packages': [
            dict(name=name, version=version, track='kernel', source='kernel:kernel/linux')
            for name in km['packages']
        ] + [
            dict(name='base-files', version='1-r1', track='userspace', source='package/base-files'),
            dict(name='libc', version='1-r1', track='m2', source='m2'),
            dict(name='r8169-firmware', track='userspace', source='package/firmware/linux-firmware'),
            dict(name='repo-only', track='userspace', source='package/firmware/linux-firmware'),
        ]}
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            info = root / '.packageinfo'
            info.write_text('Source-Makefile: package/firmware/linux-firmware/Makefile\n'
                            'Package: r8169-firmware\nPackage: repo-only\n')
            specs, _ = selection.resolve_install_requests(
                config={'CONFIG_PACKAGE_r8169-firmware': 'y', 'CONFIG_PACKAGE_repo-only': 'm'},
                packageinfo_path=info, pkginfo_dir=root, repo_manifest=repo, kernel_manifest=km,
                repo_root=root)
        self.assertEqual(installer.selected_firmware(repo, specs), ['r8169-firmware'])

    def test_verify_batches_preserve_every_path_and_propagate_errors(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            files = [root / f'{i}.apk' for i in range(425)]
            for i, path in enumerate(files):
                path.write_bytes(b'x' * i)
            batches = []
            with mock.patch('native_build.apk.os.cpu_count', return_value=2):
                verify_apk_batches(files, batches.append)
            self.assertCountEqual([p for group in batches for p in group], files)
            self.assertTrue(all(0 < len(group) <= 200 for group in batches))
            self.assertFalse(any(files[-1] in group and files[-2] in group for group in batches))

            def reject(batch):
                if files[0] in batch:
                    raise RuntimeError('bad signature')

            with self.assertRaisesRegex(RuntimeError, 'bad signature'):
                verify_apk_batches(files, reject)
            with mock.patch('native_build.apk.ThreadPoolExecutor') as pool:
                batches.clear()
                verify_apk_batches([], batches.append)
                verify_apk_batches(files[:1], batches.append)
                self.assertEqual(batches, [files[:1]])
                pool.assert_not_called()

    def test_installer_overlay_excludes_untracked_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / 'scripts').mkdir()
            shutil.copyfile(REPO_ROOT / 'scripts/merge-usr.py', root / 'scripts/merge-usr.py')
            files = root / 'files/etc'
            files.mkdir(parents=True)
            (files / 'public').write_text('tracked')
            (files / 'private').write_text('local only')
            subprocess.run(['git', 'init', '-q'], cwd=root, check=True)
            subprocess.run(['git', 'add', '-f', 'files/etc/public'], cwd=root, check=True)
            dest = root / 'rootfs'
            dest.mkdir()
            copy_installer_overlay(root, dest, root, Path('/usr/bin'))
            self.assertEqual((dest / 'etc/public').read_text(), 'tracked')
            self.assertFalse((dest / 'etc/private').exists())

    def test_kernel_apk_must_match_both_ledger_and_manifest(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / 'packages.adb').touch()
            name = 'linux-image-7.3.5-1-amd64'
            apk = root / f'{name}-1-r1.apk'
            apk.write_bytes(b'kernel')
            record = dict(name=name, version='1-r1', arch='x86_64')
            entry = dict(record, filename=apk.name, sha256=sha256_file(apk), source_path='kernel/linux')
            ledger = dict(entry, track='kernel', source='kernel:kernel/linux')
            (root / repository.PRODUCERS_LEDGER_NAME).write_text(json.dumps({'packages': {name: ledger}}))
            manifest = dict(kernel_release='7.3.5-1-amd64', packages={name: entry})

            def verify():
                return repository.load_and_verify_unified_repo(
                    host_apk=Path('apk'), pub_keys_dir=root, repo_dir=root, kernel_manifest=manifest)

            with mock.patch.object(repository, 'verify_apks'), mock.patch.object(
                repository, 'adbdump_json', return_value={'packages': [record]}
            ), mock.patch.object(repository, 'audit_track1_payloads'):
                self.assertEqual(verify()['package_count'], 1)
                entry['sha256'] = '0' * 64
                with self.assertRaisesRegex(RuntimeError, 'does not match kernel manifest'):
                    verify()
                apk.write_bytes(b'changed')
                with self.assertRaisesRegex(RuntimeError, 'mismatch against producer ledger'):
                    verify()

    def test_amd64_module_tools_after_overlays(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            tools = root / 'usr/sbin'
            tools.mkdir(parents=True)
            (tools / 'kmod').touch()
            for name in ('modprobe', 'depmod', 'modinfo', 'lsmod', 'insmod', 'rmmod'):
                (tools / name).symlink_to('/usr/sbin/kmod')
            check_amd64_modules(root)
            (tools / 'kmodloader').symlink_to('missing')
            with self.assertRaisesRegex(RuntimeError, 'kmodloader'):
                check_amd64_modules(root)
            (tools / 'kmodloader').unlink()
            meta = root / 'usr/lib/apk/packages/ubox.alternatives'
            meta.parent.mkdir(parents=True)
            meta.write_text('100:/usr/sbin/modprobe:/usr/sbin/kmodloader\n')
            with self.assertRaisesRegex(RuntimeError, 'ubox.alternatives'):
                check_amd64_modules(root)
            meta.unlink()
            (tools / 'modprobe').unlink()
            with self.assertRaisesRegex(RuntimeError, 'modprobe'):
                check_amd64_modules(root)

    def test_world_drops_only_image_pins(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            world = root / 'etc/apk/world'
            world.parent.mkdir(parents=True)
            keep = 'kernel=old\nlibc-dev=2\nfoo@lan=1\nbar>=2\n'
            world.write_text('base-files=1~abc\nlibc=2\ngcc=3\nlinux-image-amd64=4\n' + keep)
            finalize_world(root, {'linux-image-amd64'})
            self.assertEqual(world.read_text(), 'base-files\nlibc\ngcc\nlinux-image-amd64\n' + keep)
            world.write_text('base-files=1\nlibc=2\n' + keep)
            finalize_world(root)
            self.assertEqual(world.read_text(), 'base-files\nlibc\n' + keep)

    def test_media_ids_use_the_amd64_group_release_without_an_openwrt_abi_hash(self):
        identity = disk.kernel_media_identity
        self.assertEqual(identity({'schema_version': 2, 'vermagic': 'legacy'}), 'legacy')
        group = {'schema_version': 3, 'kernel_release': '7.3.8-104-amd64'}
        self.assertEqual(identity(group), group['kernel_release'])
        self.assertNotEqual(disk.compute_part_ids(0, identity(group)),
                            disk.compute_part_ids(0, '7.3.8-105-amd64'))

    def test_kbuild_provider_is_unique_and_soname_is_exact(self):
        entries = [{'name': 'libelf1', 'provides': ['so:libelf.so.1=0']}]
        provider = audit.kbuild_helpers.provider
        self.assertEqual(provider(entries, 'libelf.so.1')['name'], 'libelf1')
        with self.assertRaisesRegex(ValueError, 'libelf.so.10'):
            provider(entries, 'libelf.so.10')
        with self.assertRaisesRegex(ValueError, 'Expected one signed provider'):
            provider(entries * 2, 'libelf.so.1')

    def test_init_cpio_uses_only_existing_header_dependencies(self):
        deps = {'scripts/basic/fixdep': {'libc.so.6'}, 'tools/objtool/objtool': {'libgcc_s.so.1'},
                'scripts/gen_init_cpio': {'libc.so.6', 'libgcc_s.so.1'}}
        audit.check_helper_libraries(deps)
        deps['scripts/gen_init_cpio'].add('libz.so.1')
        with self.assertRaisesRegex(RuntimeError, 'Uncovered gen_init_cpio dependencies'):
            audit.check_helper_libraries(deps)

    def test_init_cpio_is_audited_only_for_new_amd64_series(self):
        for release, error in [('7.3.10-108-amd64', 'Unexpected ELF'),
                               ('7.4.0-1-amd64', 'Incompatible Kbuild ELF')]:
            with self.subTest(release=release), tempfile.TemporaryDirectory() as directory:
                dest = Path(directory)

                def run(cmd, **_):
                    if cmd[1] == 'extract' and cmd[-1].name == 'headers.apk':
                        helper = dest / f'headers/usr/src/linux-headers-{release}/scripts/gen_init_cpio'
                        helper.parent.mkdir(parents=True)
                        helper.write_bytes(b'payload')
                    return ''

                with mock.patch.object(audit, 'run', side_effect=run), mock.patch.object(
                    audit, 'inspect_elf_header', return_value=(True, 3)
                ), self.assertRaisesRegex(RuntimeError, error):
                    audit.audit_kbuild_helpers(Path('apk'), Path('keys'), Path('headers.apk'),
                                               Path('libc.apk'), dest, release)

    def test_audit_kbuild_helper_rejects_incompatible_elf(self):
        metadata = ('Machine: Advanced Micro Devices X86-64\n'
                    f'Requesting program interpreter: {audit.KBUILD_LOADER}]\n'
                    '(NEEDED) Shared library: [libc.so.6]\n'
                    'Version needs section\nFile: libc.so.6\nName: GLIBC_2.2.5\n')
        cases = [
            (metadata.replace(audit.KBUILD_LOADER, '/usr/local/ld.so'), 'Incompatible Kbuild ELF'),
            (metadata + '(RPATH) Library rpath: [/tmp/lib]\n', 'Incompatible Kbuild ELF'),
            (metadata.replace('GLIBC_2.2.5', 'GLIBC_99'), 'unsupported libc.so.6 version GLIBC_99'),
            (metadata.replace('libc.so.6', 'libelf.so.1'), 'signed provider for libelf.so.1'),
            (metadata.replace('libc.so.6', 'libunknown.so'), 'unapproved library libunknown.so'),
        ]
        for output, error in cases:
            with self.subTest(error=error), tempfile.TemporaryDirectory() as directory:
                dest = Path(directory)
                def run(cmd, **_):
                    if cmd[1] == 'extract' and cmd[-1].name == 'headers.apk':
                        helper = dest / 'headers/usr/src/linux-headers-test/scripts/basic/fixdep'
                        helper.parent.mkdir(parents=True)
                        helper.write_bytes(b'payload')
                    if cmd[1] == '-VW':
                        return 'Version definition section\nName: GLIBC_2.2.5\n'
                    return output
                with mock.patch.object(audit, 'run', side_effect=run), mock.patch.object(
                    audit, 'inspect_elf_header', return_value=(True, 3)
                ), self.assertRaisesRegex(RuntimeError, error):
                    audit.audit_kbuild_helpers(Path('apk'), Path('keys'), Path('headers.apk'),
                                                      Path('libc.apk'), dest, 'test')

    def test_prepare_rootfs_removes_post_installs_from_short_tar_records(self):
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            host_bin = directory / 'host-bin'
            host_bin.mkdir()
            for name in ('tar', 'gzip', 'bash'):
                (host_bin / name).symlink_to(shutil.which(name))
            rootfs = directory / 'rootfs'
            database = rootfs / 'lib/apk/db'
            database.mkdir(parents=True)
            scripts = database / 'scripts.tar.gz'
            raw = io.BytesIO()
            remaining = []
            with tarfile.open(fileobj=raw, mode='w', format=tarfile.GNU_FORMAT) as archive:
                for number in range(4):
                    prefix = f'pkg-{number:02d}-' + ('longname' * 13 if number == 3 else 'short')
                    for action in ('post-install', 'pre-deinstall', 'post-upgrade'):
                        data = f'printf "%s\\n" {number} >> "$IPKG_INSTROOT/postinst.log"\n'.encode()
                        member = tarfile.TarInfo(f'{prefix}.{action}')
                        member.size, member.mtime, member.mode = len(data), number, 0o755
                        archive.addfile(member, io.BytesIO(data))
                        if action != 'post-install':
                            remaining.append((member.name, member.mtime, member.mode, data))
                archive_end = archive.offset + 1024
            # APK terminates the archive with two blocks and no record padding.
            scripts.write_bytes(gzip.compress(raw.getvalue()[:archive_end], mtime=0))

            prepare_rootfs(
                repo_root=REPO_ROOT, rootfs=rootfs, native_host_bin=host_bin,
                source_date_epoch=0, systemd_enabled=False,
            )

            self.assertEqual((rootfs / 'postinst.log').read_text(), '0\n1\n2\n3\n')
            with tarfile.open(scripts) as archive:
                actual = [(m.name, m.mtime, m.mode, archive.extractfile(m).read()) for m in archive]
            self.assertEqual(actual, remaining)

    def test_images_and_manifest_are_restored_if_final_replace_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            image, candidate, manifest = (directory / name for name in ('image', 'candidate', 'manifest'))
            iso, iso_candidate = (directory / name for name in ('installer.iso', 'installer.new'))
            image.write_bytes(b'previous')
            manifest.write_text('previous manifest')
            candidate.write_bytes(b'new')
            iso.write_bytes(b'previous installer')
            iso_candidate.write_bytes(b'new installer')
            original_replace = common.os.replace

            def fail_manifest(src, dst):
                if Path(dst) == manifest:
                    raise OSError('injected manifest replacement failure')
                original_replace(src, dst)

            with mock.patch.object(common.os, 'replace', side_effect=fail_manifest):
                with self.assertRaisesRegex(OSError, 'injected'):
                    common.commit_image_artifacts(
                        image, candidate, manifest, {
                            'image_sha256': sha256_file(candidate),
                            'installer_iso': {'sha256': sha256_file(iso_candidate)},
                        }, installer=(iso, iso_candidate),
                    )
            self.assertEqual(image.read_bytes(), b'previous')
            self.assertEqual(manifest.read_text(), 'previous manifest')
            self.assertEqual(iso.read_bytes(), b'previous installer')

    def test_format_abi_suffix(self):
        self.assertEqual(selection.format_abi_suffix('libgcc', '1'), '1')
        self.assertEqual(selection.format_abi_suffix('libbz2', '1.0'), '-1.0')
        self.assertEqual(selection.format_abi_suffix('libpython3', '3.14'), '-3.14')
        self.assertEqual(selection.format_abi_suffix('libubox', '20261127'), '20261127')
        self.assertEqual(selection.format_abi_suffix('kmod-fs-vfat', '1'), '')
        self.assertEqual(selection.format_abi_suffix('busybox', ''), '')

    def test_compute_part_ids_matches_openwrt_rules(self):
        sig, disk_guid, root_partuuid = disk.compute_part_ids(
            1796300018, 'b2f83c88aa151760f4a709f84782e381'
        )
        self.assertEqual(len(sig), 8)
        self.assertTrue(disk_guid.endswith('00'))
        self.assertEqual(root_partuuid, disk_guid[:-2] + '02')
        self.assertEqual(str(uuid.UUID(disk_guid)), disk_guid)
        self.assertEqual(str(uuid.UUID(root_partuuid)), root_partuuid)

    def test_render_grub_efi_cfg(self):
        cfg = {
            'CONFIG_GRUB_CONSOLE': 'y',
            'CONFIG_TARGET_SERIAL': 'ttyS0',
            'CONFIG_GRUB_BAUDRATE': '115200',
            'CONFIG_GRUB_BOOTOPTS': 'split_lock_detect=off',
            'CONFIG_GRUB_TIMEOUT': '2',
            'CONFIG_GRUB_TITLE': 'OpenWrt',
        }
        rendered = disk.render_grub_efi_cfg(
            REPO_ROOT / 'target/linux/x86/image/grub-efi.cfg',
            cfg,
            'PARTUUID=11111111-2222-3333-4444-555555555502',
        )
        self.assertNotIn('@', rendered)
        self.assertIn('serial --unit=0 --speed=115200 --word=8 --parity=no --stop=1 --rtscts=off', rendered)
        self.assertIn('terminal_input console serial; terminal_output console serial', rendered)
        self.assertIn('root=PARTUUID=11111111-2222-3333-4444-555555555502 rootwait', rendered)
        self.assertIn('split_lock_detect=off console=tty1 console=ttyS0,115200n8 noinitrd', rendered)
        self.assertIn('failsafe=true root=PARTUUID=11111111-2222-3333-4444-555555555502 rootwait', rendered)

    def test_inspect_elf_header_and_gpt_reader(self):
        with tempfile.TemporaryDirectory() as td:
            td_path = Path(td)
            elf_rel = td_path / 'mod.ko'
            elf_rel.write_bytes(b'\x7fELF\x02\x01\x01' + b'\x00' * 9 + struct.pack('<H', 1) + b'\x00' * 4)
            self.assertEqual(audit.inspect_elf_header(elf_rel), (True, 1))

            elf_dyn = td_path / 'lib.so'
            elf_dyn.write_bytes(b'\x7fELF\x02\x01\x01' + b'\x00' * 9 + struct.pack('<H', 3) + b'\x00' * 4)
            self.assertEqual(audit.inspect_elf_header(elf_dyn), (True, 3))

            txt = td_path / 'text.txt'
            txt.write_text('hello')
            self.assertEqual(audit.inspect_elf_header(txt), (False, None))

            # Build minimal synthetic GPT image with 2 partitions.
            u1 = uuid.UUID('11111111-2222-3333-4444-555555555501')
            u2 = uuid.UUID('11111111-2222-3333-4444-555555555502')
            img = td_path / 'disk.img'
            buf = bytearray(512 * 4)
            # GPT header at LBA 1
            buf[512:520] = b'EFI PART'
            struct.pack_into('<Q', buf, 512 + 72, 2)    # entries LBA
            struct.pack_into('<I', buf, 512 + 80, 4)    # num entries
            struct.pack_into('<I', buf, 512 + 84, 128)  # entry size
            # Partition 1 entry at LBA 2
            buf[1024:1040] = b'\x01' * 16
            buf[1040:1056] = u1.bytes_le
            # Partition 2 entry
            buf[1152:1168] = b'\x02' * 16
            buf[1168:1184] = u2.bytes_le
            img.write_bytes(buf)
            self.assertEqual(disk.read_gpt_partition_uuids(img), [str(u1), str(u2)])

    def test_resolve_install_requests_filters_non_packages_and_pins(self):
        with tempfile.TemporaryDirectory() as td:
            td_path = Path(td)
            pkginfo_file = td_path / '.packageinfo'
            pkginfo_file.write_text(
                'Source-Makefile: package/base-files/Makefile\n'
                'Package: base-files\n'
                'Package: libc\n'
                'Config:\n\tsource "Config.in.features"\n@@\n'
                '\n'
                'Source-Makefile: package/libs/libubox/Makefile\n'
                'Package: libubox\n'
                '\n'
                'Source-Makefile: package/feeds/packages/dbus/Makefile\n'
                'Package: dbus\n'
                'Package: dbus-utils\n'
            )
            (td_path / 'Config.in.features').write_text('config PACKAGE_TAR_GZIP\n\tbool "Test feature"\n')
            pkginfo_dir = td_path / 'pkginfo'
            pkginfo_dir.mkdir()
            (pkginfo_dir / 'libubox.version').write_text('20261127\n')
            (pkginfo_dir / 'base-files.default.install').write_text('base-files\n')
            (pkginfo_dir / 'libubox.default.install').write_text('libubox\n')
            (pkginfo_dir / 'dbus.default.install').write_text('dbus\n')

            cfg = {
                'CONFIG_OPENWRT_KERNEL_UPGRADE': 'y',
                'CONFIG_PACKAGE_TAR_GZIP': 'y',
                'CONFIG_PACKAGE_base-files': 'y',
                'CONFIG_PACKAGE_libubox': 'y',
                'CONFIG_PACKAGE_dbus': 'y',
                'CONFIG_PACKAGE_dbus-utils': 'm',
                'CONFIG_PACKAGE_libc': 'y',
            }
            repo_manifest = {
                'packages': [
                    {'name': 'base-files', 'version': '1782.24-r1', 'arch': 'x86_64', 'filename': 'base-files-1782.24-r1.apk', 'sha256': 'a', 'track': 'userspace'},
                    {'name': 'libubox20261127', 'version': '2026.11.27-r2', 'arch': 'x86_64', 'filename': 'libubox20261127-2026.11.27-r2.apk', 'sha256': 'b', 'track': 'userspace'},
                    {'name': 'dbus', 'version': '1.16.2-r14', 'arch': 'x86_64', 'filename': 'dbus-1.16.2-r14.apk', 'sha256': 'c', 'track': 'userspace'},
                    {'name': 'dbus-utils', 'version': '1.16.2-r14', 'arch': 'x86_64', 'filename': 'dbus-utils-1.16.2-r14.apk', 'sha256': 'd', 'track': 'userspace'},
                    {'name': 'libc', 'version': '2.44-r1', 'arch': 'x86_64', 'filename': 'libc-2.44-r1.apk', 'sha256': 'e', 'track': 'm2'},
                    {'name': 'kernel', 'version': '7.3.7~abc-r1', 'arch': 'x86_64', 'filename': 'kernel-7.3.7~abc-r1.apk', 'sha256': 'f', 'track': 'kernel'},
                    {'name': 'linux-image-openwrt', 'version': '7.3.7-r1', 'arch': 'x86_64', 'filename': 'linux-image-openwrt-7.3.7-r1.apk', 'sha256': 'g', 'track': 'kernel'},
                ]
            }
            km = {
                'packages': {
                    'kernel': {'version': '7.3.7~abc-r1'},
                    'linux-image-openwrt': {'version': '7.3.7-r1'},
                }
            }
            specs, pins = selection.resolve_install_requests(
                config=cfg,
                packageinfo_path=pkginfo_file,
                pkginfo_dir=pkginfo_dir,
                repo_manifest=repo_manifest,
                kernel_manifest=km,
                repo_root=td_path,
            )
            self.assertIn('linux-image-openwrt=7.3.7-r1', specs)
            self.assertIn('base-files=1782.24-r1', specs)
            self.assertIn('libc=2.44-r1', specs)
            self.assertIn('kernel=7.3.7~abc-r1', specs)
            self.assertIn('libubox20261127', specs)
            self.assertIn('dbus', specs)
            self.assertNotIn('dbus-utils', specs)
            self.assertNotIn('TAR_GZIP', specs)
            self.assertEqual(pins['libc'], '2.44-r1')
            self.assertEqual(selection.resolve_configured_package_names(
                config=cfg,
                packageinfo_path=pkginfo_file,
                pkginfo_dir=pkginfo_dir,
                repo_manifest=repo_manifest,
                selection='m',
                repo_root=td_path,
            ), ['dbus-utils'])
            pkginfo_file.write_text(pkginfo_file.read_text().replace('Package: dbus\n', ''))
            with self.assertRaisesRegex(RuntimeError, 'CONFIG_PACKAGE_dbus=y is missing'):
                selection.resolve_install_requests(
                    config=cfg,
                    packageinfo_path=pkginfo_file,
                    pkginfo_dir=pkginfo_dir,
                    repo_manifest=repo_manifest,
                    kernel_manifest=km,
                    repo_root=td_path,
                )

    def test_collect_missing_assets_reports_specific_paths(self):
        with tempfile.TemporaryDirectory() as td:
            td_path = Path(td)
            missing = common.collect_missing_assets(
                config_path=td_path / '.config',
                repo_dir=td_path / 'repo',
                work_dir=td_path / 'work',
                kernel_manifest_path=td_path / 'kernel-manifest.json',
                host_dir=td_path / 'host',
                keys_dir=td_path / 'keys',
            )
            joined = '\n'.join(missing)
            self.assertIn('.config', joined)
            self.assertIn('public-key.pem', joined)
            self.assertIn('mksquashfs4', joined)
            self.assertIn('grub-bios-setup', joined)
            self.assertIn('kernel-manifest.json', joined)
            self.assertIn('.packageinfo', joined)

    def test_kernel_manifest_verification_ignores_kernel_host_bin_dir(self):
        import json
        with tempfile.TemporaryDirectory() as td:
            td_path = Path(td)
            pub_key = td_path / 'public-key.pem'
            pub_key.write_bytes(b'pub-key-bytes\n')
            bz = td_path / 'bzImage'
            bz.write_bytes(b'bzimage-bytes\n')
            grub_dir = td_path / 'grub'
            grub_dir.mkdir()
            for asset in verification.REQUIRED_GRUB_ASSETS:
                (grub_dir / asset).write_bytes(b'grub\n')
            km_path = td_path / 'kernel-manifest.json'
            km_path.write_text(json.dumps({
                'public_key_sha256': sha256_file(pub_key),
                'bzimage_path': str(bz),
                'bzimage_sha256': sha256_file(bz),
                'grub_image_dir': str(grub_dir),
                'grub_image_sha256': {
                    name: sha256_file(grub_dir / name) for name in verification.REQUIRED_GRUB_ASSETS
                },
                'host_bin_dir': str(td_path / 'nonexistent-kernel-host-bin'),
                'packages': {'kernel': {'version': '7.3.7-r1', 'arch': 'x86_64',
                                        'filename': 'kernel-7.3.7-r1.apk', 'sha256': '0',
                                        'source_path': 'kernel/linux'}},
            }), encoding='utf-8')
            km = verification.load_and_verify_kernel_manifest(km_path, pub_key)
            self.assertEqual(km['bzimage_sha256'], sha256_file(bz))
            (grub_dir / 'bootx64.efi').write_bytes(b'damaged grub\n')
            with self.assertRaisesRegex(RuntimeError, 'GRUB asset SHA-256 mismatch'):
                verification.load_and_verify_kernel_manifest(km_path, pub_key)

    def test_daily_cli_and_toolchain_headers_use_their_own_install_evidence(self):
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            info = work / '.packageinfo'
            source = toolchain_packages.ZSTD
            info.write_text(f'Source-Makefile: {source}/Makefile\nPackage: libzstd-dev\nPackage: zstd\n')
            stamp = work / 'zstd.default.install'
            stamp.write_text('zstd\n')
            packages = [
                dict(name=name, track='userspace', source=source, version='1-r1', sha256=name)
                for name in ('zstd', 'libzstd-dev')
            ]
            generation = dict(schema_version=toolchain_packages.m2.M2_SCHEMA, generation_id='current')
            saved = work / 'toolchain-packages/receipts.json'
            saved.parent.mkdir()
            saved.write_text(json.dumps({'libzstd-dev': {
                'generation_id': 'current', 'rules': 'rules', 'sha256': 'libzstd-dev',
            }}))
            with mock.patch.object(toolchain_packages, '_rules', return_value='rules'):
                sources = toolchain_packages.verified_install_sources(REPO_ROOT, work, generation, packages)
            self.assertEqual(sources, {'libzstd-dev': source})
            args = dict(config={'CONFIG_PACKAGE_zstd': 'y', 'CONFIG_PACKAGE_libzstd-dev': 'y'},
                        packageinfo_path=info, pkginfo_dir=work, repo_manifest={'packages': packages})
            with self.assertRaisesRegex(RuntimeError, 'libzstd-dev.*expected in'):
                selection.resolve_configured_package_names(**args, selection='y')
            args['toolchain_sources'] = sources
            self.assertCountEqual(selection.resolve_configured_package_names(**args, selection='y'),
                                  ['libzstd-dev', 'zstd'])
            stamp.write_text('libzstd-dev\n')
            with self.assertRaisesRegex(RuntimeError, 'zstd .*expected in'):
                selection.resolve_configured_package_names(**args, selection='y')
            info.write_text(info.read_text().replace(source, 'package/other/zstd'))
            with self.assertRaisesRegex(RuntimeError, 'libzstd-dev: toolchain producer'):
                selection.resolve_configured_package_names(**args, selection='y')

    def test_toolchain_receipts_must_match_the_selected_signed_packages(self):
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            saved = work / 'toolchain-packages/receipts.json'
            saved.parent.mkdir()
            generation = dict(schema_version=toolchain_packages.m2.M2_SCHEMA, generation_id='current')
            entry = dict(name='libzstd-dev', source=toolchain_packages.ZSTD, track='userspace', sha256='digest')
            receipt = dict(generation_id='current', rules='rules', sha256='digest')
            with mock.patch.object(toolchain_packages, '_rules', return_value='rules'):
                for package, record in (
                    (entry, None),
                    (entry, dict(receipt, generation_id='old')),
                    (entry, dict(receipt, rules='previous')),
                    (entry, dict(receipt, sha256='different')),
                    (dict(entry, source='package/other/zstd'), receipt),
                    (dict(entry, track='m2'), receipt),
                ):
                    with self.subTest(package=package, record=record):
                        if record is not None:
                            saved.write_text(json.dumps({'libzstd-dev': record}))
                        with self.assertRaisesRegex(RuntimeError, 'receipt for libzstd-dev'):
                            toolchain_packages.verified_install_sources(REPO_ROOT, work, generation, [package])

    def test_resolve_install_requests_matches_shared_subpackages_under_active_variant(self):
        with tempfile.TemporaryDirectory() as td:
            td_path = Path(td)
            pkginfo_file = td_path / '.packageinfo'
            pkginfo_file.write_text(
                'Source-Makefile: package/base-files/Makefile\n'
                'Package: base-files\n'
                'Package: libc\n'
                '\n'
                'Source-Makefile: package/feeds/packages/openssh/Makefile\n'
                'Package: openssh-client\n'
                'Package: openssh-server\n'
                'Build-Variant: without-pam\n'
                'Package: openssh-server-pam\n'
                'Build-Variant: with-pam\n'
                '\n'
                'Source-Makefile: package/network/services/hostapd/Makefile\n'
                'Package: hostapd-utils\n'
                'Build-Variant: *\n'
            )
            pkginfo_dir = td_path / 'pkginfo'
            pkginfo_dir.mkdir()
            (pkginfo_dir / 'base-files.default.install').write_text('base-files\n')
            (pkginfo_dir / 'openssh.with-pam.install').write_text('openssh-client\nopenssh-server-pam\n')
            hostapd_manifest = pkginfo_dir / 'hostapd.wpad-full-openssl.install'
            hostapd_manifest.write_text('wpad-openssl\nhostapd-utils\n')

            cfg = {
                'CONFIG_OPENWRT_KERNEL_UPGRADE': 'y',
                'CONFIG_PACKAGE_base-files': 'y',
                'CONFIG_PACKAGE_libc': 'y',
                'CONFIG_PACKAGE_openssh-client': 'y',
                'CONFIG_PACKAGE_openssh-server-pam': 'y',
                'CONFIG_PACKAGE_hostapd-utils': 'y',
            }
            repo_manifest = {
                'packages': [
                    {'name': 'base-files', 'version': '1782.24-r1', 'arch': 'x86_64', 'filename': 'base-files-1782.24-r1.apk', 'sha256': 'a', 'track': 'userspace'},
                    {'name': 'openssh-client', 'version': '10.6_p2-r2', 'arch': 'x86_64', 'filename': 'openssh-client-10.6_p2-r2.apk', 'sha256': 'b', 'track': 'userspace'},
                    {'name': 'openssh-server-pam', 'version': '10.6_p2-r2', 'arch': 'x86_64', 'filename': 'openssh-server-pam-10.6_p2-r2.apk', 'sha256': 'c', 'track': 'userspace'},
                    {'name': 'hostapd-utils', 'version': '1-r1', 'arch': 'x86_64', 'filename': 'hostapd-utils-1-r1.apk', 'sha256': 'd', 'track': 'userspace'},
                    {'name': 'libc', 'version': '2.44-r1', 'arch': 'x86_64', 'filename': 'libc-2.44-r1.apk', 'sha256': 'e', 'track': 'm2'},
                    {'name': 'kernel', 'version': '7.3.7~abc-r1', 'arch': 'x86_64', 'filename': 'kernel-7.3.7~abc-r1.apk', 'sha256': 'f', 'track': 'kernel'},
                    {'name': 'linux-image-openwrt', 'version': '7.3.7-r1', 'arch': 'x86_64', 'filename': 'linux-image-openwrt-7.3.7-r1.apk', 'sha256': 'g', 'track': 'kernel'},
                ]
            }
            km = {
                'packages': {
                    'kernel': {'version': '7.3.7~abc-r1'},
                    'linux-image-openwrt': {'version': '7.3.7-r1'},
                }
            }
            specs, _ = selection.resolve_install_requests(
                config=cfg,
                packageinfo_path=pkginfo_file,
                pkginfo_dir=pkginfo_dir,
                repo_manifest=repo_manifest,
                kernel_manifest=km,
            )
            self.assertIn('openssh-client', specs)
            self.assertIn('openssh-server-pam', specs)
            self.assertIn('hostapd-utils', specs)

            # Selecting an explicit variant not present in its own .install manifest must still fail.
            cfg_bad = dict(cfg, **{'CONFIG_PACKAGE_openssh-server': 'y'})
            repo_manifest['packages'].append(
                {'name': 'openssh-server', 'version': '10.6_p2-r2', 'arch': 'x86_64', 'filename': 'openssh-server-10.6_p2-r2.apk', 'sha256': 'x', 'track': 'userspace'}
            )
            with self.assertRaises(RuntimeError):
                selection.resolve_install_requests(
                    config=cfg_bad,
                    packageinfo_path=pkginfo_file,
                    pkginfo_dir=pkginfo_dir,
                    repo_manifest=repo_manifest,
                    kernel_manifest=km,
                )

            hostapd_manifest.write_text('wpad-openssl\n')
            (pkginfo_dir / 'other.default.install').write_text('hostapd-utils\n')
            with self.assertRaisesRegex(RuntimeError, 'hostapd-utils.*expected in'):
                selection.resolve_install_requests(
                    config=cfg,
                    packageinfo_path=pkginfo_file,
                    pkginfo_dir=pkginfo_dir,
                    repo_manifest=repo_manifest,
                    kernel_manifest=km,
                )


if __name__ == '__main__':
    unittest.main()
