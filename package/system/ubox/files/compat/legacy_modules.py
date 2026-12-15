"""Saved autoload rules and full module trees for legacy OpenWrt kernels."""

import shlex
import shutil

CAPABILITIES = {'kmodloader-policy': '1'}


def prepare(manager, state, release):
    entry = state['kernels'].get(release) or next(
        (e for e in state['kernels'].values() if e.get('release') == release), {})
    runtime = manager.path('/run/openwrt-kernel')
    legacy = entry.get('kind', '').startswith('legacy-')
    fallback = release.endswith('-openwrt') and (
        manager.path('/usr/lib/modules') / release / 'openwrt/.fallback').is_file()
    for directory in ('modules.d', 'modules-boot.d', 'modprobe.d'):
        target = runtime / directory
        if not legacy and not fallback:
            # Kernel packages use the standard /etc rules of the kmod packages.
            if target.is_dir() and not target.is_symlink():
                shutil.rmtree(target)
            continue
        if entry.get('kind') == 'legacy-rescue':
            base = manager.path('/usr/lib/openwrt-kernel') / state['rescue']
        else:
            base = manager.path('/usr/lib/modules') / release / 'openwrt'
        target.mkdir(parents=True, exist_ok=True)
        for old in target.iterdir():
            if old.is_symlink():
                old.unlink()
        for source in (base / directory, manager.path('/etc') / directory):
            if source.is_dir():
                for item in sorted(source.iterdir()):
                    link = target / item.name
                    if not link.exists() and not link.is_symlink():
                        link.symlink_to(item.resolve())
    modprobe = manager.path('/run/modprobe.d')
    if legacy or fallback:
        modprobe.mkdir(parents=True, exist_ok=True)
        for item in (runtime / 'modprobe.d').iterdir():
            link = modprobe / item.name
            if link.is_symlink():
                link.unlink()
            if not link.exists():
                link.symlink_to(item.resolve())
        firmware = manager.path('/usr/lib/openwrt-kernel') / (
            state['rescue'] if entry.get('kind') == 'legacy-rescue' else release) / 'firmware'
        parameter = manager.path('/sys/module/firmware_class/parameters/path')
        if parameter.exists() and firmware.is_dir():
            parameter.write_text(str(firmware))


def bootstrap(manager, root, release, available):
    modules = manager.path('/usr/lib/modules') / release
    shutil.copytree(modules, root / 'usr/lib/modules' / release, symlinks=True,
                    ignore=shutil.ignore_patterns('build', 'source'))
    early = root / 'etc/modules-boot.d'
    early.mkdir()
    # The old loader accepts parameters and ignores unavailable platform drivers.
    names = []
    for directory in (modules / 'openwrt/modules-boot.d', manager.path('/etc/modules-boot.d')):
        if not directory.is_dir():
            continue
        for rule in sorted(directory.iterdir()):
            if not rule.is_file() or (early / rule.name).exists():
                continue
            shutil.copy2(rule.resolve(), early / rule.name)
            for line in rule.read_text().splitlines():
                words = shlex.split(line, comments=True)
                if words and words[0].replace('-', '_') in available:
                    names.append(words[0])
    (root / 'load-modules').write_text("kmodloader /etc/modules-boot.d/ || fail 'early module loading failed'\n")
    return '/usr/sbin/kmodloader', names
