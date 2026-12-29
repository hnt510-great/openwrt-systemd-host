"""Build the EFI system partition, GPT disk and BIOS boot sectors."""

from __future__ import annotations

from dataclasses import dataclass
import hashlib
import os
from pathlib import Path
import shutil
import struct
import subprocess
import uuid

from native_build.hashing import sha256_file
from native_build.image.common import run


@dataclass(frozen=True)
class BootPartition:
    directory: Path
    signature: str
    disk_guid: str
    rootpart: str
    expected_uuid: str | None


def kernel_media_identity(manifest: dict) -> str:
    # The versioned amd64 group has no OpenWrt per-kmod ABI hash.
    return manifest['kernel_release'] if manifest.get('schema_version') == 3 else manifest['vermagic']


def compute_part_ids(source_date_epoch: int, kernel_identity: str) -> tuple[str, str, str]:
    """Match include/image.mk:62-63 and target/linux/x86/image/Makefile:34-35."""
    digest = hashlib.md5(f'{source_date_epoch}{kernel_identity}\n'.encode('ascii')).hexdigest()
    signature = digest[:8]
    disk_guid = f'{digest[0:8]}-{digest[8:12]}-{digest[12:16]}-{digest[16:20]}-{digest[20:30]}00'
    root_partuuid = disk_guid[:-2] + '02'
    return signature, disk_guid, root_partuuid


def grub_boot_settings(config: dict[str, str]) -> dict[str, str]:
    terminals: list[str] = []
    cmdline_parts: list[str] = []

    if config.get('CONFIG_GRUB_CONSOLE') == 'y':
        cmdline_parts.append('console=tty1')
        terminals.append('console')

    serial = config.get('CONFIG_TARGET_SERIAL', 'ttyS0')
    baud = config.get('CONFIG_GRUB_BAUDRATE', '115200')
    flow = config.get('CONFIG_GRUB_FLOWCONTROL') == 'y'

    cmdline_parts.append(f"console={serial},{baud}n8{'r' if flow else ''}")
    terminals.append('serial')
    term_str = ' '.join(terminals)
    return {
        'SERIAL_CONFIG': (
            f"serial --unit=0 --speed={baud} --word=8 --parity=no --stop=1 "
            f"--rtscts={'on' if flow else 'off'}"
        ),
        'TERMINAL_CONFIG': f'terminal_input {term_str}; terminal_output {term_str}',
        'CMDLINE': ' '.join(filter(None, [config.get('CONFIG_GRUB_BOOTOPTS', '').strip(), *cmdline_parts])),
        'TIMEOUT': config.get('CONFIG_GRUB_TIMEOUT', '2'),
        'TITLE': config.get('CONFIG_GRUB_TITLE', 'OpenWrt'),
    }


def render_grub_efi_cfg(
    template_path: Path,
    config: dict[str, str],
    gpt_rootpart: str,
) -> str:
    rendered = template_path.read_text(encoding='utf-8')
    replacements = grub_boot_settings(config)
    replacements['GPT_ROOTPART'] = f'root={gpt_rootpart} rootwait'
    for k, v in replacements.items():
        rendered = rendered.replace(f'@{k}@', v)
    return rendered


def read_gpt_partition_uuids(disk_image: Path) -> list[str]:
    """Read unique partition GUIDs (PARTUUIDs) from a GPT disk image."""
    with disk_image.open('rb') as f:
        f.seek(512)
        hdr = f.read(92)
        if hdr[:8] != b'EFI PART':
            raise RuntimeError(f'Missing GPT header in {disk_image}')
        entries_lba = struct.unpack('<Q', hdr[72:80])[0]
        num_entries = struct.unpack('<I', hdr[80:84])[0]
        entry_size = struct.unpack('<I', hdr[84:88])[0]
        f.seek(entries_lba * 512)
        uuids: list[str] = []
        for _ in range(num_entries):
            entry = f.read(entry_size)
            if len(entry) < 56:
                break
            type_guid = entry[0:16]
            if type_guid == b'\x00' * 16:
                continue
            part_guid = uuid.UUID(bytes_le=entry[16:32])
            uuids.append(str(part_guid))
    return uuids


def prepare_esp(repo_root, work, config, kernel, source_date_epoch, *, rootfs, installed):
    grub_image_dir = Path(kernel['grub_image_dir'])
    bzimage_path = Path(kernel['bzimage_path'])
    # Prepare ESP tree and GRUB EFI configuration.
    kernel_identity = kernel_media_identity(kernel)
    signature, disk_guid, default_root_partuuid = compute_part_ids(source_date_epoch, kernel_identity)
    custom_rootpart = config.get('CONFIG_TARGET_ROOTFS_PARTNAME', '').strip()
    gpt_rootpart = custom_rootpart or f'PARTUUID={default_root_partuuid}'

    esp_dir = work / 'esp'
    (esp_dir / 'boot/grub').mkdir(parents=True)
    (esp_dir / 'efi/boot').mkdir(parents=True)

    grub_cfg = render_grub_efi_cfg(
        repo_root / 'target/linux/x86/image/grub-efi.cfg',
        config,
        gpt_rootpart,
    )
    (esp_dir / 'boot/grub/grub.cfg').write_text(grub_cfg, encoding='utf-8')
    shutil.copyfile(bzimage_path, esp_dir / 'boot/vmlinuz')
    shutil.copyfile(grub_image_dir / 'boot.img', esp_dir / 'boot/grub/boot.img')
    shutil.copyfile(grub_image_dir / 'gpt-core.img', esp_dir / 'boot/grub/core.img')
    shutil.copyfile(grub_image_dir / 'bootx64.efi', esp_dir / 'efi/boot/bootx64.efi')

    # Only the two bootable images belong on the ESP. Never import a package's
    # /boot tree wholesale or follow links outside the signed installation.
    for package, name in (('memtest86plus', 'memtest.bin'), ('memtest86plus-efi', 'memtest.efi')):
        if package not in installed:
            continue
        relative = Path('boot/memtest86+') / name
        source = rootfs / relative
        if source.resolve() != rootfs.resolve() / relative or not source.is_file():
            raise RuntimeError(f'Invalid or missing boot image for {package}: {relative}')
        target = esp_dir / relative
        target.parent.mkdir(exist_ok=True)
        shutil.copyfile(source, target)

    if sha256_file(esp_dir / 'boot/vmlinuz') != kernel['bzimage_sha256']:
        raise RuntimeError('EFI kernel differs from the verified bzImage')
    return BootPartition(esp_dir, signature, disk_guid, gpt_rootpart,
                         None if custom_rootpart else default_root_partuuid)


def build_disk(*, repo_root, work, config, host_tools, tools_path, source_date_epoch, boot, sqfs_path, tmp_out):
    esp_dir = boot.directory
    grub_files = esp_dir / 'boot/grub'
    systemd_enabled = config.get('CONFIG_OPENWRT_SYSTEMD') == 'y'
    # Assemble GPT disk image via gen_image_generic.sh with PATH strictly bound to native-host.
    raw_img = work / 'combined-efi.img'
    kernel_partsize = config.get('CONFIG_TARGET_KERNEL_PARTSIZE', '128')
    rootfs_partsize = config.get('CONFIG_TARGET_ROOTFS_PARTSIZE', '1024')
    gen_env = dict(os.environ)
    gen_env['PATH'] = tools_path
    gen_env['KERNELPARTTYPE'] = 'ef'
    gen_env['PADDING'] = 'sparse' if systemd_enabled else '1'
    gen_env['SIGNATURE'] = boot.signature
    gen_env['GUID'] = boot.disk_guid
    gen_env['SOURCE_DATE_EPOCH'] = str(source_date_epoch)
    run(
        [
            repo_root / 'scripts/gen_image_generic.sh',
            raw_img,
            kernel_partsize,
            esp_dir,
            rootfs_partsize,
            sqfs_path,
            '256',
        ],
        env=gen_env,
        capture=True,
    )

    gpt_uuids = read_gpt_partition_uuids(raw_img)
    if len(gpt_uuids) < 2:
        raise RuntimeError(f'Expected >=2 GPT partitions in {raw_img}, found {len(gpt_uuids)}')
    if boot.expected_uuid:
        grub_cfg = (grub_files / 'grub.cfg').read_text()
        if gpt_uuids[1].lower() != boot.expected_uuid.lower():
            raise RuntimeError(
                f'GPT partition 2 PARTUUID mismatch: disk={gpt_uuids[1]} != grub={boot.expected_uuid}'
            )
        if f'root=PARTUUID={gpt_uuids[1]}' not in grub_cfg:
            raise RuntimeError('Rendered grub.cfg does not contain verified root PARTUUID')

    # Install BIOS hybrid boot sectors strictly via native-host grub-bios-setup.
    grub2_tmp = work / 'grub2'
    grub2_tmp.mkdir()
    shutil.copyfile(grub_files / 'boot.img', grub2_tmp / 'boot.img')
    shutil.copyfile(grub_files / 'core.img', grub2_tmp / 'core.img')
    (grub2_tmp / 'device.map').write_text(f'(hd0) {raw_img}\n', encoding='utf-8')
    run(
        [
            host_tools['grub-bios-setup'],
            '-m', grub2_tmp / 'device.map',
            '-d', grub2_tmp,
            '-r', 'hd0,gpt1',
            raw_img,
        ],
        capture=True,
    )

    if tmp_out.name.endswith('.gz'):
        with tmp_out.open('wb') as out_f:
            res = subprocess.run([host_tools['pigz'], '-c', str(raw_img)],
                                 stdout=out_f, stderr=subprocess.PIPE)
            if res.returncode != 0:
                raise RuntimeError(
                    f'pigz failed (exit {res.returncode}): {res.stderr.decode(errors="replace")}'
                )
    else:
        shutil.copyfile(raw_img, tmp_out)
    os.chmod(tmp_out, 0o644)
    return sha256_file(raw_img), {
        'kernel_partsize_mib': int(kernel_partsize),
        'rootfs_partsize_mib': int(rootfs_partsize),
        'disk_guid': boot.disk_guid,
        'signature': boot.signature,
        'gpt_partition_uuids': gpt_uuids,
        'grub_rootpart': boot.rootpart,
        'squashfs_compression': 'lz4',
        'padding': 'sparse' if systemd_enabled else '1',
    }
