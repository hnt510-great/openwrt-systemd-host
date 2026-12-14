"""Deterministic comparisons of JSON build inputs."""

import hashlib
import json


def digest(record):
    return hashlib.sha256(json.dumps(record, sort_keys=True).encode()).hexdigest()


def differences(before, after, path=()):
    """Keep ordered lists atomic, including patch series."""
    for key in sorted(before.keys() | after.keys()):
        field = (*path, key)
        if key not in before:
            yield dict(path=field, change='added', new=after[key])
        elif key not in after:
            yield dict(path=field, change='removed', old=before[key])
        elif isinstance(before[key], dict) and isinstance(after[key], dict):
            yield from differences(before[key], after[key], field)
        elif before[key] != after[key]:
            yield dict(path=field, change='changed', old=before[key], new=after[key])
