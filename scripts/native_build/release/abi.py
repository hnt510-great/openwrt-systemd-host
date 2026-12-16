"""Check native ELF imports in the selected signed payloads, without running them."""
from collections import namedtuple
from functools import cache
import posixpath

from native_build.compat import load_script

ELF = load_script('elf-abi')
DIAGNOSE = load_script('diagnose-apk-rebuild')
Symbols = namedtuple('Symbols', 'exports imports definitions needs')
VER_FLG_WEAK = 2
# For relocations from unversioned objects glibc also accepts the first
# non-base definition (elf/dl-lookup.c, check_match), even if non-default.
VER_NDX_COMPAT = 2


def symbol_type(symbol):
    kind = symbol['type']
    # pyelftools also renders GNU IFUNC as STT_LOOS on x86-64.
    if kind in ('STT_FUNC', 'STT_GNU_IFUNC', 'STT_LOOS'):
        return 'STT_FUNC'
    if kind in ('STT_OBJECT', 'STT_TLS'):
        return kind
    return None


def inspect_symbols(root, inventory):
    """Reuse the rebuild analyzer. Keep symbols out of the APK and repository inventories."""
    result = {}
    for path in inventory['files']:
        source = root / path.lstrip('/')
        if source.resolve() != source.absolute() or not source.is_file():
            # Inventories use merged-/usr paths even for unmerged payloads.
            source = next((p for p in root.rglob('*') if ELF.canonical(p.relative_to(root).as_posix()) == path
                           and not p.is_symlink() and p.is_file()), None)
        facts = source and DIAGNOSE.inspect_loadable_elf(path, source.read_bytes())
        if not facts or facts['missing_sections']:
            raise ValueError(f"ELF ABI preflight: {inventory['package']}: cannot inspect symbols in {path}")
        exports = {}
        for key, symbol in facts['exported_symbols'].items():
            kind = symbol_type(symbol)
            exports[key.replace('@@', '@')] = kind
            name, _, version = key.partition('@')
            if facts['verdef_indices'].get(version.lstrip('@')) == VER_NDX_COMPAT:
                exports[name] = kind
            elif '@@' in key:
                exports.setdefault(name, kind)
        imports = {key.replace('@@', '@'): symbol_type(symbol)
                   for key, symbol in facts['imported_symbols'].items() if symbol['bind'] == 'STB_GLOBAL'}
        result[path] = Symbols(exports, imports, {v for v, _ in facts['verdef']}, facts['verneed'])
    return result


def resolved_libraries(ctx, path):
    item = ctx.files[path]
    search = ELF.search_paths(path, item, ctx.inherited[path])
    result = {}
    for lib in item['needed'] + ([item['interpreter']] if item['interpreter'] else []):
        for directory in search:
            target = ELF.resolve(posixpath.join(directory, lib), ctx.files, ctx.links)
            if target:
                result[lib] = target
                break
        else:
            raise ValueError(f'ELF ABI preflight: {path} -> {lib}: missing library')
    return result


def validate_metadata(request, record, ctx, capabilities):
    try:
        ELF.validate_record(request[0], record, ctx, capabilities)
    except ValueError:
        # When a missing declaration kept the provider out of the solution,
        # report the package-local metadata error. Never accept a failed lookup.
        ELF.validate_record(request[0], record, None, capabilities)
        raise


def reachable_libraries(path, providers):
    """Walk only resolved DT_NEEDED edges and the interpreter, including cycles."""
    pending = list(providers[path].values())
    seen = {path}
    for target in pending:
        if target not in seen:
            seen.add(target)
            yield target
            pending.extend(providers[target].values())


def validate_symbols(records, symbols, solutions, previous, latest):
    """Check each actual APK solution, including consumers selected as dependencies."""
    def facts(obj):
        key, path = obj
        return symbols[key][path]

    @cache
    def problems(obj, direct, reachable):
        # Cache only by the exact signed objects in this ELF lookup scope.
        imported = facts(obj)
        targets = dict(direct)
        errors = set()
        for lib, version, flags in imported.needs:
            if not flags & VER_FLG_WEAK and (
                    lib not in targets or version not in facts(targets[lib]).definitions):
                errors.add(('missing version', f'{version} in {lib}'))

        missing = set(imported.imports)
        mismatches = {}
        for target in reachable:
            exports = facts(target).exports
            for key in missing.intersection(exports):
                expected, actual = imported.imports[key], exports[key]
                if expected and actual and expected != actual:
                    # Inventories sort NEEDED. Only diagnose a type conflict
                    # when no reachable definition has a compatible type.
                    mismatches[key] = f'{key} ({expected} -> {actual})'
                else:
                    missing.remove(key)
            if not missing:
                break
        key, path = obj
        shared = not records[key]['elf']['files'][path]['interpreter']
        callbacks = set()
        for name in missing:
            if name in mismatches:
                errors.add(('symbol type mismatch', mismatches[name]))
            elif shared and '@' not in name:
                callbacks.add(name)
            else:
                errors.add(('missing strong symbols', name))
        return errors, callbacks

    @cache
    def inspect(selection, request=None):
        chosen = {key[0]: key for key in selection if key in records}
        ctx = ELF.Context({name: records[key]['elf'] for name, key in chosen.items()})
        if request in records:
            capabilities = {value.partition('=')[0] for key in chosen.values()
                            for value in records[key].get('provides', [])}
            validate_metadata(request, records[request], ctx, capabilities)

        objects = {}
        for path, owners in ctx.owners.items():
            for name, _ in owners:
                obj = chosen[name], path
                if facts(objects.setdefault(path, obj)) != facts(obj):
                    raise ValueError(f'ELF ABI preflight: conflicting symbols at {path}')
        providers = {path: resolved_libraries(ctx, path) for path in objects}
        issues = {}
        for path, obj in objects.items():
            direct = tuple((lib, objects[target]) for lib, target in providers[path].items())
            reachable = tuple(objects[target] for target in reachable_libraries(path, providers))
            errors, callbacks = problems(obj, direct, reachable)
            if errors or callbacks:
                issues[obj] = errors, callbacks, direct
        return issues

    retained = []
    empty = set(), set(), ()
    for request, selection in solutions.items():
        issues = inspect(selection, request)
        if not issues:
            continue
        before = previous.get(request, ())
        old = issues if before == selection else inspect(before)
        historical = request in previous and request[0] in latest and request[1] != latest[request[0]]
        for obj, (errors, callbacks, direct) in issues.items():
            key, path = obj
            prior, unresolved, _ = old.get(obj, empty)
            # Unversioned plugin callbacks may come from a host. For a new
            # combination compare with the consumer's own signed solution.
            if callbacks and key not in before:
                reference = previous.get(key, solutions[key])
                unresolved = callbacks if reference == selection else inspect(reference).get(obj, empty)[1]
            failures = errors - prior if historical else errors.copy()
            failures.update(('missing strong symbols', name) for name in callbacks - unresolved)
            if failures:
                kind = 'missing version' if any(k == 'missing version' for k, _ in failures) else min(failures)[0]
                details = sorted(detail for k, detail in failures if k == kind)
                providers = ', '.join(f'{lib} ({owner[0]}={owner[1]})' for lib, (owner, _) in direct)
                raise ValueError(f'ELF ABI preflight: request {request[0]}={request[1]}: '
                                 f'{key[0]}={key[1]}: {path} -> {providers}: '
                                 f'{kind} {", ".join(details[:10])}')
            if errors:
                retained.append(dict(request=f'{request[0]}={request[1]}',
                                     consumer=f'{key[0]}={key[1]}', path=path))
    return retained
