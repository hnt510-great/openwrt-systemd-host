"""SONAME contracts for the native programs shipped in Linux headers."""
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path

HELPERS = frozenset({
    'scripts/asn1_compiler', 'scripts/basic/fixdep', 'scripts/kallsyms',
    'scripts/kconfig/conf', 'scripts/mod/mk_elfconfig', 'scripts/mod/modpost',
    'scripts/sorttable', 'scripts/tracepoint-update', 'scripts/unifdef',
    'tools/bpf/resolve_btfids/resolve_btfids',
    'tools/objtool/fixdep', 'tools/objtool/libsubcmd/fixdep', 'tools/objtool/objtool',
})
LOADER = '/lib64/ld-linux-x86-64.so.2'
LIBRARIES = {'libc.so.6', Path(LOADER).name, 'libelf.so.1', 'libgcc_s.so.1', 'libz.so.1'}


def provider(entries, name):
    owners = [entry for entry in entries if any(value.partition('=')[0] == 'so:' + name
              for value in entry.get('provides', []))]
    if len(owners) != 1:
        raise ValueError(f'Expected one signed provider for {name}, got {[e["name"] for e in owners]}')
    return owners[0]


def needed_libraries(headers):
    spec = spec_from_file_location('elf_abi', Path(__file__).with_name('elf-abi.py'))
    abi = module_from_spec(spec)
    spec.loader.exec_module(abi)
    needed = set()
    for helper in sorted(HELPERS):
        path = headers / helper
        if path.is_file():
            metadata = abi.elf(path)
            if not metadata or metadata['interpreter'] != LOADER:
                raise ValueError(f'Invalid interpreter for Kbuild helper {helper}')
            for name in metadata['needed']:
                if name not in LIBRARIES:
                    raise ValueError(f'{helper} requires unapproved library {name}')
                needed.add(name)
    return needed
