"""Compare declared build tools with the APKs used in the previous sandbox."""

import json
from pathlib import Path

from native_build.hashing import sha256_file
from native_build.root.repository.producers import read_producers_ledger


def changed_tools(overlay: Path, manifest: Path, repo: Path, tools: list[str]) -> list[str]:
    """Use the same root-first selection as overlay_install_unified.

    The root and repository have already been checked by prepare-workspace.
    A generation change alone says nothing about a particular generator.
    """
    previous = json.loads((overlay / 'tool-sources.json').read_text())
    owner = json.loads((overlay / 'owner.json').read_text())
    if (owner['status'] not in ('complete', 'kept')
            or owner['generation'] != previous['root_generation_id']):
        return tools
    installed = json.loads(manifest.read_text())['installed_apks']
    producers = read_producers_ledger(repo) if set(tools) - installed.keys() else {}
    changed = []
    for name in sorted(set(tools)):
        if name in installed:
            current = installed[name]
            old = previous['root_tools'].get(name, {}).get('apk')
        else:
            current = producers.get(name)
            old = previous['overlay_packages'].get(name)
        if (not current or not old or not current['sha256'] or current['sha256'] != old['sha256']
                or not current['filename'] or current['filename'] != old['filename']):
            changed.append(name)
        elif name not in installed:
            # The producer ledger alone cannot demonstrate that a same-version
            # APK was not replaced. Verify the file used by the overlay.
            filename = current['filename']
            if Path(filename).name != filename or sha256_file(repo / filename) != current['sha256']:
                changed.append(name)
    return changed
