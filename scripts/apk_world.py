"""Convert image assembly constraints to the installed system's APK world."""
from pathlib import Path


def finalize_world(root: Path, trackers=()):
    world = root / 'etc/apk/world'
    if not world.is_file():
        return
    # glibc ships as libc. GCC may be present only as a dependency.
    rolling = {'base-files', 'libc', 'gcc', *trackers}
    lines = []
    for spec in world.read_text(encoding='utf-8').splitlines():
        name, _, version = spec.partition('=')
        lines.append(name if name in rolling and version else spec)
    world.write_text(''.join(line + '\n' for line in lines), encoding='utf-8')
