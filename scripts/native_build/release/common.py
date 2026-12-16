"""Native publishing configuration and adapters to the existing APK tools."""
import json
from pathlib import Path

from native_build.compat import load_script

TREE = Path(__file__).resolve().parents[3]
LAN = load_script('publish-lan-apk-feeds')
KERNEL = load_script('publish-kernel-upgrade-feed')
GUARD = load_script('apk-upgrade-preflight')


def read_json(path):
    return json.loads(path.read_text())


def write_json(path, data):
    path.write_text(json.dumps(data, indent=2, sort_keys=True) + '\n')


def configuration(path, destination=None, base_url=None):
    """Only the destination and advertised origin are native publication settings."""
    source = read_json(path)
    location = destination or source['destination']
    origin = base_url or source['base_url']
    if not location or not isinstance(origin, str) or not origin or any(c.isspace() for c in origin):
        raise ValueError('A destination and base_url are required for publication')
    return dict(destination=Path(location).resolve(), base_url=origin,
                config_path=path, destination_override=destination, origin_override=base_url)


def policy(data):
    current = data
    if 'config_path' in data:
        current = configuration(data['config_path'], data['destination_override'], data['origin_override'])
        if any(current[key] != data[key] for key in ('destination', 'base_url')):
            raise RuntimeError('Publication configuration changed during preparation')
    return dict(destination=str(current['destination']), base_url=current['base_url'])


def check_tree(directory):
    """A digest of a symlink target does not bind the link or its future contents."""
    if directory.is_symlink() or any(p.is_symlink() for p in directory.rglob('*')):
        raise ValueError(f'Unexpected symlink in native release: {directory}')
