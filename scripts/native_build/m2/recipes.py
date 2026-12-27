"""Stage selections, Make commands and normalized M2 build inputs."""

from pathlib import Path
import subprocess
import tempfile

from native_build import hashing
from native_build.bootstrap import gcc16, parameters, seed as native_seed
from native_build.inputs import digest
from native_build.m2 import gcc_config

M2_FINAL_STAGE = 'm2-final'
OVERLAY_VERSION = 1


def bootstrap_inputs(multilib=False):
    return dict(parameters.bootstrap_inputs(), overlay_packages=overlay_packages(multilib),
                overlay_version=OVERLAY_VERSION, frozen_packages='root')


GLIBC_CORE_PACKAGES = (
    'libc',
    'libpthread',
    'librt',
    'libthread-db',
    'libc-dev',
    'glibc-gconv',
    'ldconfig',
)

GLIBC_MULTILIB = ('libc32', 'libc32-dev')
GLIBC_ALL_PACKAGES = GLIBC_CORE_PACKAGES + GLIBC_MULTILIB + (
    'glibc-getent',
    'ldd',
    'libc-static',
    'glibc-locale-utf8',
    'glibc-extra-libs',
)

# Kconfig names and APK identities are different namespaces. Only core
# packages may enter bootstrap overlays or the compiler root.
GCC_CORE_PACKAGES = {
    'libgcc': 'libgcc1',
    'libstdcpp': 'libstdcpp6',
    'libatomic': 'libatomic1',
    'libquadmath': 'libquadmath1',
    'libgomp': 'libgomp1',
    'gcc': 'gcc',
}
# Only explicitly declared userspace packages may carry GCC i686 payloads.
GCC_MULTILIB_PACKAGES = {p: p for p in (
    'gcc-multilib', 'lib32-gcc1', 'lib32-stdcpp6', 'lib32-atomic1',
    'lib32-gomp1', 'lib32-quadmath1', 'lib32-gcc-extra',
)}
GCC_FRONTENDS = {
    'gcc-gfortran': ('f951',), 'gcc-objc': ('cc1obj',), 'gcc-objcxx': ('cc1objplus',),
    'gcc-go': ('go1',), 'gcc-gm2': ('cc1gm2',), 'gcc-algol68': ('a681',),
    'gcc-gnat': ('gnat1',), 'gcc-gdc': ('d21',), 'gcc-cobol-frontend': ('cobol1',),
}
GCC_EXTRA_SONAMES = {
    'libitm1': 'libitm.so.1', 'libasan8': 'libasan.so.8', 'libhwasan0': 'libhwasan.so.0',
    'libubsan1': 'libubsan.so.1',
    'liblsan0': 'liblsan.so.0', 'libtsan2': 'libtsan.so.2', 'libgfortran5': 'libgfortran.so.5',
    'libobjc4': 'libobjc.so.4', 'libgo25': 'libgo.so.25', 'libga68-2': 'libga68.so.2',
    'libgnat16': 'libgnat-16.so', 'libgnarl16': 'libgnarl-16.so',
    'libgphobos7': 'libgphobos.so.7', 'libgdruntime7': 'libgdruntime.so.7',
    **{f'libm2{lib}21': f'libm2{lib}.so.21' for lib in ('cor', 'iso', 'log', 'min', 'pim')},
}
GCC_OPTIONAL_PACKAGES = {p: p for p in (
    *GCC_MULTILIB_PACKAGES, *GCC_FRONTENDS, *GCC_EXTRA_SONAMES,
    'gcc-libitm', 'gcc-sanitizers', 'gcc-plugin-nvptx',
)}

# The AMD discovery plugin is built against the signed libgomp in userspace.
# It retains its GCC identity for version checks and schema 1 verification.
GCC_LATE_PLUGINS = {'gcc-plugin-amdgcn': 'package/devel/gcc-plugin-amdgcn'}
GCC_CORE_APKS = tuple(GCC_CORE_PACKAGES.values())
GCC_OPTIONAL_APKS = (*GCC_OPTIONAL_PACKAGES.values(), *GCC_LATE_PLUGINS)
GCC_ALL_PACKAGES = (*GCC_CORE_PACKAGES, *GCC_OPTIONAL_PACKAGES)
GCC_APK_NAMES = GCC_CORE_APKS + GCC_OPTIONAL_APKS

BINUTILS_ALL_PACKAGES = (
    'libbfd',
    'libctf',
    'libopcodes',
    'objdump',
    'ar',
    'binutils',
)

ZLIB_ALL_PACKAGES = ('zlib', 'zlib-dev')
ZSTD_ALL_PACKAGES = ('libzstd', 'libzstd-dev')
PKGCONF_ALL_PACKAGES = ('libpkgconf', 'pkgconf')
MAKE_ALL_PACKAGES = ('make',)
UAPI_PACKAGE = 'linux-uapi-headers'
REPACK_SOURCES = ('package/feeds/packages/gcc', 'package/libs/glibc', 'package/libs/zlib',
                  'package/feeds/packages/zstd')


def install_tree(stage, target, version):
    return stage / 'build_dir' / f'{Path(target).name}-{version}' / 'ipkg-install'


def install_receipt(stage, inputs, generation):
    """Keep the unsigned build cache separate from the frozen APK inventory."""
    trees = {}
    for target in REPACK_SOURCES:
        version = inputs['packages'][target]['version']
        tree = install_tree(stage, target, version)
        if not tree.is_dir():
            raise RuntimeError(f'Missing installed files for separate packaging: {tree}')
        trees[target] = hashing.compute_tree_sha256(tree)
    return {'generation_id': generation, 'sha256': trees}

class PackageBuildSpec:
    __slots__ = ('target', 'select_packages', 'extra_make_vars', 'stage', 'rule_file')

    def __init__(
        self,
        target: str,
        select_packages: tuple[str, ...],
        extra_make_vars: dict[str, str] | None = None,
        stage: str = 'm1',
        rule_file: str = 'Makefile',
    ) -> None:
        self.stage = stage
        self.rule_file = rule_file
        self.target = target
        self.select_packages = select_packages
        self.extra_make_vars = dict(extra_make_vars) if extra_make_vars else {}


def build_make_cmd(
    repo: Path,
    seed_dir: Path,
    output_dir: Path,
    stage: str,
    spec: PackageBuildSpec,
    jobs: int,
    overlay_upper: Path | None = None,
    elf_abi_bootstrap_root: Path | None = None,
    root_stage: str | None = None,
    config: Path | None = None,
) -> list[str]:
    repo_root = repo.resolve()
    pkg_dir = repo_root / spec.target
    dotconfig_candidates = [
        (repo_root / 'build_dir/native-host/native-base.config').resolve(),
        (seed_dir / native_seed.TOPDIR_NAME / '.config').resolve(),
        (repo_root / native_seed.DEFAULT_SEED_CONFIG).resolve(),
    ]
    dotconfig = config or next((p for p in dotconfig_candidates if p.is_file()), dotconfig_candidates[1])
    cmd = [
        'make',
        '-r',
        '-C', str(pkg_dir),
        f'TOPDIR={repo_root}',
        f'BUILD_SUBDIR={spec.target}',
        f'DOTCONFIG={dotconfig}',
        'NATIVE_BUILD=1',
        f'NATIVE_WORK_DIR={output_dir.resolve() / "stages" / stage}',
        f'NATIVE_REPO_DIR={output_dir.resolve() / "stages" / stage / "packages"}',
        # These temporary paths disappear after signed import into the unified repo.
        'ROLLING_APK_DIR=',
        f'NATIVE_BOOTSTRAP_SEED={seed_dir.resolve()}',
        f'NATIVE_BOOTSTRAP_STAGE={root_stage or spec.stage}',
        'NATIVE_AUTO_INDEX=0',
        f'NATIVE_JOBS={jobs}',
        f'NATIVE_SELECT_PACKAGES={" ".join(spec.select_packages)}',
    ]
    if overlay_upper is not None:
        cmd.append(f'NATIVE_BOOTSTRAP_UPPER={overlay_upper.resolve()}')
    abi_root = elf_abi_bootstrap_root or (seed_dir / native_seed.SEED_ROOT_NAME)
    cmd.append(f'NATIVE_ELF_ABI_BOOTSTRAP_ROOT={abi_root.resolve()}')
    for key in sorted(spec.extra_make_vars.keys()):
        cmd.append(f'{key}={spec.extra_make_vars[key]}')
    cmd.extend(['compile', 'V=s'])
    return cmd


def gcc_bootstrap_tools(version):
    # The Fedora archive omits gengtype-lex.cc. Build flex with M1, not M2.
    if version == gcc16.VERSION:
        return (PackageBuildSpec('package/feeds/packages/flex', ('flex',), stage='m1-host-tools'),)
    return ()


def effective_build_inputs(
    repo: Path, config: Path, specs: tuple[PackageBuildSpec, ...] | None = None, *, root_stage=None,
) -> dict:
    """Inspect resolved Make inputs, excluding Linux UAPI from the rebuild decision."""
    full = specs is None
    if full:
        _, glibc, libs, tools = m2_2_specs()
        specs = (m2_1_spec(), glibc, *libs, *tools)
    packages = {}
    with tempfile.TemporaryDirectory(prefix='native-m2-inputs.') as temp:
        scratch = Path(temp)
        for spec in specs:
            manifest = scratch / 'inputs'
            cmd = build_make_cmd(repo, scratch, scratch, M2_FINAL_STAGE, spec, 1,
                                 config=config, root_stage=root_stage)[:-2]
            gcc_options = scratch / 'gcc-options'
            if spec.target == m2_1_spec().target:
                gcc_options.unlink(missing_ok=True)
                cmd.append(f'NATIVE_GCC_CONFIG_OUTPUT={gcc_options}')
            subprocess.run(cmd + [f'NATIVE_INPUT_OUTPUT={manifest}', 'native-build-inputs'],
                           cwd=repo, env=native_seed._clean_make_env(), check=True,
                           stdout=subprocess.DEVNULL)
            values = manifest.read_text().splitlines()
            fields = dict(line.split('=', 1) for line in values if '=' in line and not line[0].isspace())
            if not fields.get('PKG_VERSION') or not (fields.get('PKG_HASH') or fields.get('PKG_MIRROR_HASH')):
                raise RuntimeError(f'Missing source version or checksum for {spec.target}')
            source = (repo / spec.target).resolve()
            patch_dir = (source / fields['PATCH_DIR']).resolve()
            series = patch_dir / 'series'
            patches = []
            if series.is_file():
                patches = [name for line in series.read_text().splitlines()
                           if (name := line.split('#', 1)[0].strip())]
            elif patch_dir.is_dir():
                patches = sorted(p.name for p in patch_dir.iterdir() if p.is_file() and not p.name.startswith('.'))
            extra_files = [Path(p) for p in fields.get('NATIVE_INPUT_FILES', '').split()]
            rule_files = dict.fromkeys(p.resolve() for p in [*extra_files, source / spec.rule_file])
            packages[spec.target] = {
                'stage': spec.extra_make_vars.get('NATIVE_BOOTSTRAP_STAGE', root_stage or spec.stage),
                'selection': list(spec.select_packages),
                'variables': spec.extra_make_vars,
                'version': fields['PKG_VERSION'],
                'source_sha256': fields.get('PKG_HASH') or fields['PKG_MIRROR_HASH'],
                'make': '\n'.join(line.replace(str(repo) + '/', '').replace(str(scratch) + '/', '')
                                  for line in values),
                'patches': [(line, native_seed.sha256_file(patch_dir / line.split()[0])) for line in patches],
                'rules': [(str(path.resolve().relative_to(repo)), native_seed.sha256_file(path))
                          for path in rule_files],
            }
            if fields.get('PKG_NAME') == 'gcc' and fields['PKG_VERSION'] == gcc16.VERSION:
                item = packages[spec.target]
                item['sources'], item['patches'] = gcc16.recipe_inputs(repo, fields, item['make'])
                # Build/Configure in the normal Make receipt contains unexpanded conditionals.
                # Keep the original 01B fingerprint when the resolved selection is unchanged.
                flags = [word.strip("'\"") for word in gcc_options.read_text().split()]
                selected = gcc_config.selection(flags)
                if selected != gcc_config.BASELINE:
                    item['gcc_config'] = selected
                if selected['multilib'] == 'yes':
                    _, handoff32 = parameters.handoff_command(
                        Path('<repo>'), '<config>', '<seed>', '<src>', '<work>', '<build>',
                        '<glibc>', '<jobs>', m32=True)
                    item['handoff_i686'] = handoff32
    if full:
        tools = gcc_bootstrap_tools(packages[m2_1_spec().target]['version'])
        if tools:
            packages.update(effective_build_inputs(repo, config, tools)['packages'])
    multilib = packages.get(m2_1_spec().target, {}).get('gcc_config', {}).get('multilib') == 'yes'
    record = dict(schema=2, packages=packages, bootstrap=bootstrap_inputs(multilib))
    return dict(record, sha256=digest(record))


def m2_1_spec() -> PackageBuildSpec:
    return PackageBuildSpec(
        target='package/feeds/packages/gcc',
        select_packages=tuple(GCC_CORE_PACKAGES),
        extra_make_vars={
            'NATIVE_GCC_BOOTSTRAP': '1',
        },
    )


def m2_2_specs() -> tuple[
    PackageBuildSpec,
    PackageBuildSpec,
    list[PackageBuildSpec],
    list[PackageBuildSpec],
]:
    uapi_spec = PackageBuildSpec(
        target='package/devel/linux-uapi-headers',
        select_packages=(UAPI_PACKAGE,),
    )
    glibc_spec = PackageBuildSpec(
        target='package/libs/glibc',
        select_packages=GLIBC_CORE_PACKAGES,
    )
    parallel_libs = [
        PackageBuildSpec(
            stage='m2-base',
            target='package/libs/zlib',
            select_packages=('zlib',),
        ),
        PackageBuildSpec(
            stage='m2-base',
            target='package/feeds/packages/zstd',
            select_packages=('libzstd',),
            rule_file='bootstrap.mk',
        ),
        PackageBuildSpec(
            stage='m2-base',
            target='package/feeds/packages/pkgconf',
            select_packages=PKGCONF_ALL_PACKAGES,
        ),
    ]
    parallel_tools = [
        PackageBuildSpec(
            stage='m2-base',
            target='package/devel/binutils',
            select_packages=BINUTILS_ALL_PACKAGES,
        ),
        PackageBuildSpec(
            stage='m2-base',
            target='package/feeds/packages/make',
            select_packages=MAKE_ALL_PACKAGES,
        ),
    ]
    return uapi_spec, glibc_spec, parallel_libs, parallel_tools


def overlay_packages(multilib=False):
    base = (UAPI_PACKAGE,) + GLIBC_CORE_PACKAGES + GCC_CORE_APKS
    return {
        'stage3': GCC_CORE_APKS,
        **({'glibc32': ('gcc-stage3-i686',)} if multilib else {}),
        'libc': base,
        'libs': base + ZLIB_ALL_PACKAGES + ZSTD_ALL_PACKAGES + PKGCONF_ALL_PACKAGES,
    }
