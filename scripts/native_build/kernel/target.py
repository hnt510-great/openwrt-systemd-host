"""Project the target metadata CPU tables for the configured architecture."""

import hashlib
from pathlib import Path
import re
import subprocess


TARGET_MK = 'include/target.mk'
DUMP_START = re.compile(rb'^ifeq[ \t]+\(\$\(DUMP\),1\)[ \t]*\n', re.M)
CPU_CHECK = re.compile(rb'^ +ifneq[ \t]+\(\$\(CPU_TYPE\),\)[ \t]*$', re.M)


def inactive_table(line: bytes, arch: bytes) -> bool:
    """Recognize only the literal ARCH tests used by the CPU tables."""
    equal = re.fullmatch(rb'ifeq\s+\(\$\(ARCH\),\s*([\w.-]+)\)', line)
    if equal:
        return equal[1] != arch
    contains = re.fullmatch(rb'ifneq\s+\(\$\(findstring ([\w.-]+),\$\(ARCH\)\),\)', line)
    return contains is not None and contains[1] not in arch


def project(data: bytes, arch: bytes) -> bytes:
    """Remove only complete, inactive ARCH tables inside the DUMP=1 CPU section."""
    start = DUMP_START.search(data)
    if not start or data[:start.start()].endswith(b'\\\n'):
        return data
    end = CPU_CHECK.search(data, start.end())
    if not end or b'\\\n' in data[start.end():end.start()]:
        return data
    # Preserve unknown Make constructs, active branches and shared settings.
    lines = data[start.end():end.start()].splitlines(keepends=True)
    stack = []
    for i, raw in enumerate(lines):
        line = raw.strip()
        if not line or line.startswith(b'#'):
            continue
        if raw.startswith(b'\t'):
            return data
        if re.match(rb'if(?:n?eq|n?def)\s', line):
            stack.append((i, not stack and inactive_table(line, arch)))
        elif line == b'else':
            if not stack:
                return data
            stack[-1] = (stack[-1][0], False)
        elif line == b'endif':
            if not stack:
                return data
            first, skip = stack.pop()
            if skip:
                lines[first:i + 1] = [b''] * (i + 1 - first)
        elif not re.match(rb'(?:BuildTarget|CPU_TYPE|CPU_CFLAGS[\w.-]*|FEATURES)\s*[:+?]?=', line):
            return data
    if stack:
        return data
    return data[:start.end()] + b''.join(lines) + data[end.start():]


def historical_source(repo: Path, expected: str) -> bytes | None:
    """Find the original raw input by digest, without relying on a particular revision."""
    def git(*args):
        return subprocess.check_output(['git', '--no-lazy-fetch', '-C', repo, *args], stderr=subprocess.DEVNULL)
    try:
        revisions = git('log', '--diff-filter=AM', '--format=%H', '--', TARGET_MK)
        for commit in revisions.decode('ascii').splitlines():
            blob = git('cat-file', 'blob', f'{commit}:{TARGET_MK}')
            if hashlib.sha256(blob).hexdigest() == expected:
                return blob
    except (OSError, subprocess.CalledProcessError, UnicodeError):
        pass
    return None


def legacy_arch_matches(repo: Path, linux: dict, arch: str) -> bool:
    """A whole-file digest predates the explicit architecture in the input record."""
    name = f"target/linux/{linux['board']}/{linux['subtarget']}/target.mk"
    digest = linux['files'].get(name, {}).get('sha256')
    if not digest:
        return False
    source = (repo / name).read_bytes()
    if hashlib.sha256(source).hexdigest() != digest:
        raise RuntimeError('Subtarget rules changed while collecting kernel inputs')
    # Only bridge the old format when the recorded subtarget declares
    # an unambiguous literal ARCH before any Make condition or include.
    lines = [s.strip() for s in source.splitlines() if s.strip() and not s.lstrip().startswith(b'#')]
    assignments = [s for s in lines if re.match(rb'ARCH\b', s)]
    return (len(assignments) == 1 and lines[0] == assignments[0]
            and re.fullmatch(rb'ARCH\s*:?=\s*' + re.escape(arch.encode()), lines[0]) is not None)


def project_target(repo: Path, config: dict, linux: dict, previous: dict | None) -> None:
    """Scope the target.mk component of the Linux input record in place."""
    configured = re.fullmatch(r'"([\w.-]+)"', config.get('CONFIG_ARCH', ''), re.ASCII)
    raw = linux['files'][TARGET_MK]
    if 'sha256' not in raw or not configured:
        return
    arch = configured[1]
    data = (repo / TARGET_MK).read_bytes()
    if hashlib.sha256(data).hexdigest() != raw['sha256']:
        raise RuntimeError('Target rules changed while collecting kernel inputs')
    active = project(data, arch.encode())
    # Old v1 batches recorded the entire file. Only preserve that identity
    # after proving every other Linux input and the projected rules match.
    if previous:
        old = previous['files'].get(TARGET_MK, {})
        if ('sha256' in old and old['mode'] == raw['mode']
                and previous == dict(linux, files={**linux['files'], TARGET_MK: old})
                and legacy_arch_matches(repo, previous, arch)):
            original = data if old == raw else historical_source(repo, old['sha256'])
            if original is not None and project(original, arch.encode()) == active:
                linux['files'][TARGET_MK] = old
                return
    linux['files'][TARGET_MK] = dict(arch=arch, mode=raw['mode'], active_sha256=hashlib.sha256(active).hexdigest())
