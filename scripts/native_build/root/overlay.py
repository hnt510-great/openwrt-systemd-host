"""Install build dependencies from the unified repository."""

from __future__ import annotations

import fcntl
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

from native_build import hashing
from native_build.apk import (
    adbdump_json, apk_db_identity, installed_apk_identities, parse_apk_installed_db,
    select_alternatives, verify_signed_apk_files,
)
from native_build.compat import checkout_lock
from native_build.filesystem import rm_tree, write_text_atomic
from native_build.paths import SCRIPTS_DIR, find_host_apk
from native_build.root.metadata import development_closure, package_abi, strip_abi_suffix
from native_build.root.repository.producers import read_producers_ledger
from native_build.root.verification import verify_native_root


def write_overlay_tool_inputs(repo: Path, root_dir: Path, repo_dir: Path,
                              lock_file: Path, output: Path, tools: list[str], *,
                              host_apk: Path | None = None) -> None:
    """Record concrete tool selections without preparing an overlay."""
    installed_db = root_dir / 'usr/lib/apk/db/installed'
    installed = parse_apk_installed_db(installed_db)
    identities = installed_apk_identities(installed_db)
    inputs = {name: {'version': installed[name], 'identity': identities[name], 'source': 'native-root'}
              for name in sorted(set(tools) & installed.keys())}
    requested = sorted(set(tools) - installed.keys())
    if requested:
        with lock_file.open('rb') as lock:
            fcntl.flock(lock, fcntl.LOCK_SH)
            host_apk = host_apk or find_host_apk(repo)
            keys = root_dir / 'etc/apk/keys'
            index = repo_dir / 'packages.adb'
            verify_signed_apk_files(host_apk, keys, [index])
            packages = adbdump_json(host_apk, index)['packages']
            producers = read_producers_ledger(repo_dir)
            files = []
            for name in requested:
                choices = [info for info in packages if info['name'] == name
                           and info['arch'] in ('x86_64', 'noarch')]
                if len(choices) != 1:
                    raise RuntimeError(f'Expected one signed overlay tool APK for {name}, found {len(choices)}')
                info, = choices
                version = info['version']
                apk = repo_dir / f'{name}-{version}.apk'
                producer = producers.get(name, {})
                if (producer.get('filename') != apk.name or producer.get('version') != version
                        or hashing.sha256_file(apk) != producer.get('sha256')):
                    raise RuntimeError(f'Overlay tool APK does not match the producer ledger: {apk.name}')
                files.append(apk)
                inputs[name] = {'version': version, 'identity': apk_db_identity(info), 'source': 'unified-repo'}
            verify_signed_apk_files(host_apk, keys, files)
    write_text_atomic(output, json.dumps(inputs, indent=2, sort_keys=True) + '\n')


def overlay_install_unified(*args, **kwargs):
    if not os.environ.get('NATIVE_OVERLAY_TICKET') or not kwargs.get('build_only'):
        return _overlay_install_unified(*args, **kwargs)
    import native_overlay
    state = kwargs['state_dir'].resolve()
    overlay = state / 'overlay'
    overlay.mkdir(parents=True, exist_ok=True)
    with native_overlay.locked(overlay):
        native_overlay.checked_paths(state.parent.parent, overlay)
        generation = native_overlay.read(kwargs['root_manifest'])['generation_id']
        native_overlay.begin(state, kwargs['repo_dir'].resolve(), generation)
        return _overlay_install_unified(*args, **kwargs)


def _tool_files(upper: Path, tools: set[str]) -> dict[str, set[str]]:
    """Bind commands and alternative declarations to their installed tool APK."""
    db = upper / 'usr/lib/apk/db/installed'
    if not db.is_file():
        db = upper / 'lib/apk/db/installed'
    files = {name: set() for name in tools}
    owner = None
    directory = ''
    for line in db.read_text().splitlines():
        if not line:
            owner = None
            directory = ''
        elif line.startswith('P:'):
            owner = line[2:]
        elif owner in files:
            if line.startswith('F:'):
                directory = line[2:]
            elif line.startswith('R:'):
                files[owner].add(os.path.join(directory, line[2:]))
    return files


def _install_tool_alternatives(root: Path, upper: Path, tools: set[str]) -> None:
    """Apply signed tool command alternatives without running APK post-install scripts."""
    if not tools:
        return
    additions = select_alternatives(upper, tools)
    if not additions:
        return
    installed = select_alternatives(root)
    files = _tool_files(upper, tools)
    for link, (priority, target, owner) in additions.items():
        # Only commands in the standard sandbox PATH are relevant to build tools.
        if Path(link).parent not in (Path('/usr/bin'), Path('/usr/sbin')):
            continue
        if link in installed and installed[link][0] >= priority:
            continue
        if not target.startswith('/usr/') or '..' in Path(target).parts:
            raise ValueError(f'Invalid tool alternative: {link} -> {target}')
        source = upper / target.lstrip('/')
        dest = upper / link.lstrip('/')
        resolved = source.resolve()
        if (f'usr/lib/apk/packages/{owner}.alternatives' not in files[owner]
                or target.lstrip('/') not in files[owner] or not resolved.is_relative_to(upper)
                or str(resolved.relative_to(upper)) not in files[owner]):
            raise ValueError(f'Tool alternative not owned by {owner}: {link} -> {target}')
        if not source.is_file() or not os.access(source, os.X_OK):
            raise ValueError(f'Missing executable in tool overlay: {link} -> {target}')
        if (dest.parent.resolve() != dest.parent
                or (link not in installed and os.path.lexists(root / link.lstrip('/')))):
            raise ValueError(f'Unsafe or conflicting tool alternative: {link}')
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.symlink_to(target)


def _activate_overlay(tmp_upper: Path, upper_dir: Path, sources_file: Path,
                      root_gen: str, root_tools: dict, overlay_added: dict,
                      tool_generation: str | None = None) -> None:
    """Keep the previous upper directory until its replacement receipt is durable."""
    overlay_dir = upper_dir.parent
    old_upper: Path | None = None
    if upper_dir.exists():
        old_upper = Path(tempfile.mkdtemp(dir=overlay_dir, prefix='.upper.old.'))
        old_upper.rmdir()
        os.replace(upper_dir, old_upper)
    try:
        os.replace(tmp_upper, upper_dir)
        write_text_atomic(
            sources_file,
            json.dumps(
                {
                    'mode': 'ro-overlay',
                    'root_generation_id': root_gen,
                    'tool_generation_id': tool_generation or root_gen,
                    'root_tools': root_tools,
                    'overlay_packages': overlay_added,
                },
                indent=2,
                sort_keys=True,
            ) + '\n',
        )

    except BaseException:
        if upper_dir.exists():
            os.replace(upper_dir, tmp_upper)
        if old_upper is not None:
            os.replace(old_upper, upper_dir)
        raise
    if old_upper is not None and old_upper.exists():
        rm_tree(old_upper)


def _development_digest(pkg_info_dir, tool_pkgs, dev_pkgs, dev_closure, after_installed):
    """Prefer development hashes, falling back to versions when metadata is absent."""
    digest_lines: list[str] = [
        'MODE:ro-overlay',
        'TOOLS:' + ' '.join(tool_pkgs),
        'DEV_REQ:' + ' '.join(dev_pkgs),
    ]
    dep_targets: list[str] = []
    for dp in dev_closure:
        dh_path = pkg_info_dir / f'{dp}.dev-hash'
        if dh_path.is_file():
            dh_val = dh_path.read_text().strip()
            dep_targets.append(str(dh_path))
        else:
            dh_val = f'apk-ver:{after_installed.get(dp, "unknown")}'
        digest_lines.append(f'DEV:{dp}={dh_val}')
    new_digest = '\n'.join(digest_lines) + '\n'
    return new_digest, dep_targets


def verify_overlay_packages(tmp_upper, repo_dir, selected_tools, base_installed, base_identities,
                            replacements, indexed, producers, *, requested=()):
    """Bind installed versions and identities to the signed repository snapshot."""
    upper_db = tmp_upper / 'usr/lib/apk/db/installed'
    if not upper_db.is_file():
        upper_db = tmp_upper / 'lib/apk/db/installed'
    if not upper_db.is_file():
        raise RuntimeError(f'Overlay install did not write installed APK DB under {tmp_upper}')
    after_installed = parse_apk_installed_db(upper_db)
    missing = set(requested) - after_installed.keys()
    if missing:
        raise RuntimeError(f'APK did not install the selected build providers: {sorted(missing)}')

    after_identities = installed_apk_identities(upper_db)
    for name, selected in selected_tools.items():
        if (after_installed.get(name) != selected['version']
                or after_identities.get(name) != selected['identity']):
            raise RuntimeError(f'Installed tool differs from the configured input: {name}')
    overlay_added: dict[str, dict] = {}
    for pkg, ver in sorted(after_installed.items()):
        identity = after_identities.get(pkg)
        if pkg not in replacements and base_installed.get(pkg) == ver and base_identities.get(pkg) == identity:
            continue
        info = indexed.get((pkg, ver))
        if info is None or identity != apk_db_identity(info):
            raise RuntimeError(f'Installed APK identity does not match the signed index: {pkg}-{ver}')
        apk_fname = f'{pkg}-{ver}.apk'
        apk_path = repo_dir / apk_fname
        digest = hashing.sha256_file(apk_path)
        record = producers.get(pkg)
        if record is None or record['filename'] != apk_fname or record['sha256'] != digest:
            raise RuntimeError(f'Installed APK does not match the producer ledger: {apk_fname}')
        overlay_added[pkg] = {
            'source': 'unified-repo',
            'version': ver,
            'filename': apk_fname,
            'sha256': digest,
        }
    return overlay_added, after_installed


def _overlay_install_unified(
    repo: Path,
    root_dir: Path,
    root_manifest: Path,
    state_dir: Path,
    repo_dir: Path,
    pkg_info_dir: Path,
    lock_file: Path,
    dev_depends: list[str],
    tool_depends: list[str],
    build_only: bool = False,
    tool_inputs: Path | None = None,
    ninja_inputs: bool = False,
    cpp_cache: bool = False,
) -> bool:
    """Install NATIVE_DEV_DEPENDS and non-root NATIVE_TOOL_DEPENDS from unified repo under LOCK_SH."""
    repo = repo.resolve()
    root_dir = root_dir.resolve()
    root_manifest = root_manifest.resolve()
    state_dir = state_dir.resolve()
    repo_dir = repo_dir.resolve()
    pkg_info_dir = pkg_info_dir.resolve()
    lock_file = lock_file.resolve()

    dev_pkgs = sorted({p for p in dev_depends if p})
    requested_tools = {p for p in tool_depends if p}
    # The cache is an execution aid. Include it in the signed transaction,
    # but don't turn a cache toggle into a change of recipe inputs.
    if (cpp_cache or ninja_inputs) and not build_only:
        raise ValueError('Ninja options require a daily userspace overlay')
    tool_pkgs = sorted(requested_tools | ({'sccache'} if cpp_cache else set()))
    selected_tools = json.loads(tool_inputs.read_text()) if tool_inputs is not None else {}

    overlay_dir = state_dir / 'overlay'
    upper_dir = overlay_dir / 'upper'
    work_dir = overlay_dir / 'work'
    synced_stamp = overlay_dir / '.synced'
    installed_stamp = overlay_dir / '.installed'
    closure_dep_file = overlay_dir / 'dev-closure.d'
    digest_file = overlay_dir / '.digest'
    sources_file = overlay_dir / 'tool-sources.json'
    overlay_dir.mkdir(parents=True, exist_ok=True)

    # Make workers inherit the lock held by prepare-workspace. A direct
    # invocation must check the root payload itself before trusting its tools.
    lock_path = checkout_lock.checkout_lock_path(repo)
    inherited_fd = checkout_lock.inherited_lock_matches(lock_path)
    errs = verify_native_root(
        root_dir, root_manifest, m2_dir=Path(os.environ.get('NATIVE_M2_DIR') or repo / 'build_dir/native-m2'), repo=repo,
        check_tree_hash=inherited_fd is None, check_apk_audit=False,
    )
    if errs:
        raise RuntimeError('native-root verification failed during overlay-install:\n  ' + '\n  '.join(errs))

    manifest_data = json.loads(root_manifest.read_text())
    root_gen = str(manifest_data.get('generation_id', ''))
    root_apks = manifest_data.get('installed_apks') or {}
    base_db = root_dir / 'usr/lib/apk/db/installed'
    base_installed = parse_apk_installed_db(base_db)
    base_identities = installed_apk_identities(base_db)

    root_tools: dict[str, dict] = {}
    overlay_tool_pkgs: list[str] = []
    for t in tool_pkgs:
        if t in base_installed:
            root_tools[t] = {
                'source': 'native-root',
                'version': base_installed[t],
                'generation_id': root_gen,
                'apk': root_apks.get(t),
            }
        # Always ask the solver for the graph's current launcher. A root
        # can predate the signed tool's precompiled-header fix.
        if t not in base_installed or (cpp_cache and t == 'sccache'):
            overlay_tool_pkgs.append(t)

    if not dev_pkgs and not overlay_tool_pkgs:
        if upper_dir.exists():
            rm_tree(upper_dir)
        if work_dir.exists():
            rm_tree(work_dir)
        if not build_only:
            write_text_atomic(closure_dep_file, '')
        write_text_atomic(
            sources_file,
            json.dumps(
                {
                    'mode': 'ro-bind',
                    'root_generation_id': root_gen,
                    'root_tools': root_tools,
                    'overlay_packages': {},
                },
                indent=2,
                sort_keys=True,
            ) + '\n',
        )
        new_digest = f"MODE:ro-bind\nTOOLS:{' '.join(sorted(requested_tools))}\nDEV_REQ:\n"
        if build_only:
            write_text_atomic(digest_file, new_digest)
            return True
        prev_digest = digest_file.read_text() if digest_file.is_file() else None
        if prev_digest != new_digest or not installed_stamp.is_file():
            write_text_atomic(digest_file, new_digest)
            installed_stamp.touch()
            return True
        return False

    lock_file.parent.mkdir(parents=True, exist_ok=True)
    with lock_file.open('a') as lf:
        fcntl.flock(lf, fcntl.LOCK_SH)
        if not (repo_dir / 'packages.adb').is_file():
            raise RuntimeError(f'Unified repo missing signed packages.adb: {repo_dir}')

        host_apk = find_host_apk(repo)
        index = repo_dir / 'packages.adb'
        verify_signed_apk_files(host_apk, root_dir / 'etc/apk/keys', [index])
        indexed = {(info['name'], info['version']): info
                   for info in adbdump_json(host_apk, index)['packages']}
        producers = read_producers_ledger(repo_dir)
        # Development stamps use base names. Install the corresponding APK
        # under the same repository lock as its ABI and signature checks.
        from native_build.image.selection import resolve_apk_name
        dev_apks = {resolve_apk_name(name, pkg_info_dir) for name in dev_pkgs}
        if len(dev_apks) != len(dev_pkgs):
            raise RuntimeError(f'Conflicting development APK names for {dev_pkgs}')
        overlay_req_pkgs = sorted(dev_apks | set(overlay_tool_pkgs))
        replacements = {}
        for pkg in dev_apks:
            ver = base_installed.get(pkg)
            info = indexed.get((pkg, ver))
            if info is not None and apk_db_identity(info) != base_identities.get(pkg):
                replacements[pkg] = str(repo_dir / f'{pkg}-{ver}.apk')

        tmp_upper = Path(tempfile.mkdtemp(dir=overlay_dir, prefix='.upper.new.'))
        tmp_work = Path(tempfile.mkdtemp(dir=overlay_dir, prefix='.work.new.'))
        try:
            cmd = [
                sys.executable,
                str(SCRIPTS_DIR / 'native-run.py'),
                '--repo', str(repo),
                '--root-dir', str(root_dir),
                '--root-manifest', str(root_manifest),
                '--apk-overlay-install',
                '--apk-upgrade',
                '--overlay-upper', str(tmp_upper),
                '--overlay-work', str(tmp_work),
                '--repo-dir', str(repo_dir),
            ]
            if replacements:
                cmd.append('--apk-force-reinstall')
            for pkg in overlay_req_pkgs:
                selected = selected_tools.get(pkg)
                request = f"{pkg}><{selected['identity']}" if selected else pkg
                cmd.extend(['--apk-pkg', replacements.get(pkg, request)])

            pass_fds = (inherited_fd,) if inherited_fd is not None else ()
            res = subprocess.run(cmd, pass_fds=pass_fds)
            if res.returncode != 0:
                raise RuntimeError(f'Overlay apk install failed (exit {res.returncode}) for {overlay_req_pkgs}')

            overlay_added, after_installed = verify_overlay_packages(
                tmp_upper, repo_dir, selected_tools, base_installed, base_identities,
                replacements, indexed, producers, requested=dev_apks | set(tool_pkgs) if build_only else (),
            )
            # Daily userspace runs tools by their public command names. Persistent
            # Kbuild layers are checked byte-for-byte against the original APKs.
            if build_only:
                _install_tool_alternatives(root_dir, tmp_upper, set(overlay_tool_pkgs))
            for pkg in overlay_added:
                root_tools.pop(pkg, None)
            # The signed index also identifies transitive ABI packages.
            added_bases = (strip_abi_suffix(name, package_abi(indexed[name, after_installed[name]]))
                           for name in overlay_added)
            dev_closure = development_closure(pkg_info_dir, dev_pkgs, added_bases)
            new_digest, dep_targets = _development_digest(
                pkg_info_dir, sorted(requested_tools), dev_pkgs, dev_closure, after_installed,
            )
            if ninja_inputs and os.environ.get('NATIVE_OVERLAY_TICKET'):
                from native_build.root.development import development_inputs
                ticket = Path(os.environ['NATIVE_OVERLAY_TICKET'])
                try:
                    inputs = development_inputs(state_dir.parent.parent / 'ninja-manifests',
                                                host_apk, repo_dir, overlay_added, indexed,
                                                new_digest, tool_pkgs)
                    write_text_atomic(ticket / 'ninja-inputs.json', json.dumps(inputs, sort_keys=True))
                except (OSError, ValueError, KeyError, TypeError, subprocess.CalledProcessError) as exc:
                    print(f'native-ninja: inventory unavailable: {exc}', file=sys.stderr)

            _activate_overlay(tmp_upper, upper_dir, sources_file, root_gen, root_tools, overlay_added,
                              manifest_data.get('tool_generation_id'))
            if work_dir.exists():
                rm_tree(work_dir)
            rm_tree(tmp_work)

            if build_only:
                # Daily Make consumes the logical names and payload hashes.
                # Only persistent overlays need a depfile with absolute paths.
                write_text_atomic(digest_file, new_digest)
                return True
            dep_line = f'{synced_stamp}: {" ".join(dep_targets)}\n' if dep_targets else ''
            write_text_atomic(closure_dep_file, dep_line)
            prev_digest = digest_file.read_text() if digest_file.is_file() else None
            if prev_digest != new_digest or not installed_stamp.is_file():
                write_text_atomic(digest_file, new_digest)
                installed_stamp.touch()
                return True
            return False
        except BaseException:
            if tmp_upper.exists():
                rm_tree(tmp_upper)
            if tmp_work.exists():
                rm_tree(tmp_work)
            raise
