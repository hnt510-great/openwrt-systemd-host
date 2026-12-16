"""Select reviewed, already published APKs for an isolated release bundle."""

from __future__ import annotations

import json
from pathlib import Path
import re


def reviewed_apks(work: Path) -> dict:
    """Only a local review can opt a workspace into retaining published bytes."""
    path = work / 'retain-published.json'
    if not path.exists():
        return {}
    return validate_pairs(json.loads(path.read_text()), path)


def validate_pairs(records, path):
    if not isinstance(records, dict):
        raise ValueError(f'Invalid published APK selections in {path}')
    for name, pair in records.items():
        if (Path(name).name != name or not name.endswith('.apk')
                or not isinstance(pair, dict) or pair.keys() != {'local', 'published'}
                or not all(isinstance(d, str) and re.fullmatch('[0-9a-f]{64}', d) for d in pair.values())):
            raise ValueError(f'Invalid published APK selection for {name} in {path}')
    return records


def published_replacements(active: Path, records: dict, packages: list[dict]) -> dict:
    """New versions and unreviewed builds stay subject to the normal publication checks."""
    matches = {}
    for pkg in packages:
        filename = pkg['filename']
        pair = records.get(filename)
        if not pair or pair['local'] != pkg['sha256']:
            continue
        if pkg['track'] not in ('userspace', 'm2') or pkg['name'] == 'linux-uapi-headers':
            raise ValueError(f'Cannot retain kernel or UAPI input: {filename}')
        matches[filename] = pair['published']
    if not matches:
        return {}
    source = active.resolve(strict=True) / 'current'
    published = json.loads((source / 'manifest.json').read_text())['apk_files']
    for filename, expected in matches.items():
        if published.get(f'native/{filename}') != expected:
            raise ValueError(f'Reviewed APK differs from the active feed: {filename}')
    return {name: (source / 'native' / name, digest) for name, digest in matches.items()}
