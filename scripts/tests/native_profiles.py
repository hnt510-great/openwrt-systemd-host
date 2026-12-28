"""Native config snapshots and the features that distinguish their media."""
from pathlib import Path

CONFIGS = Path(__file__).resolve().parents[2] / 'configs'
PROFILES = {
    path.stem.removeprefix('x86-64-native-'): path
    for path in sorted(CONFIGS.glob('x86-64-native-*.config')) if path.is_file()
}

# Both desktop snapshots select gcc-full. Only desktop also selects the
# self-hosting tools. Other installed packages may vary between releases.
PROFILE_PACKAGES = {'openwrt-desktop', 'gcc', 'gcc-full', 'openwrt-build-deps'}


def profiles_with(symbol):
    return [path for path in PROFILES.values() if symbol in path.read_text().splitlines()]


def media_features(config):
    packages = {line.removeprefix('CONFIG_PACKAGE_')[:-2] for line in config
                if line.startswith('CONFIG_PACKAGE_') and line.endswith('=y')}
    return packages, 'CONFIG_INSTALLER_ISO_IMAGES=y' in config


def check_profile(path, packages, has_iso):
    expected, expect_iso = media_features(path.read_text().splitlines())
    differences = (expected ^ packages) & PROFILE_PACKAGES
    if expect_iso != has_iso:
        differences.add('installer ISO')
    if differences:
        raise ValueError(f'Image differs from {path.name} for {", ".join(sorted(differences))}')
