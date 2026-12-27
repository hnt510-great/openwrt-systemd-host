"""Stage selections, Make commands and normalized M2 build inputs."""

from pathlib import Path
import subprocess
import tempfile

from native_build.bootstrap import gcc16, parameters, seed as native_seed
from native_build.inputs import digest

M2_FINAL_STAGE = 'm2-final'
OVERLAY_VERSION = 1


def bootstrap_inputs():
    return dict(parameters.bootstrap_inputs(), overlay_packages=overlay_packages(), overlay_version=OVERLAY_VERSION)


GLIBC_CORE_PACKAGES = (
    'libc',
    'libpthread',
    'librt',
    'libthread-db',
    'libc-dev',
    'glibc-gconv',
    'ldconfig',
    'glibc-getent',
)

GLIBC_ALL_PACKAGES = GLIBC_CORE_PACKAGES + (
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
GCC_REPO_ONLY_PACKAGES: dict[str, str] = {}
# Repository-only frontend APK -> private executables built under stage3-gcc.
GCC_FRONTENDS: dict[str, tuple[str, ...]] = {}

GCC_CORE_APKS = tuple(GCC_CORE_PACKAGES.values())
GCC_REPO_ONLY_APKS = tuple(GCC_REPO_ONLY_PACKAGES.values())
GCC_ALL_PACKAGES = (*GCC_CORE_PACKAGES, *GCC_REPO_ONLY_PACKAGES)
GCC_APK_NAMES = GCC_CORE_APKS + GCC_REPO_ONLY_APKS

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
            cmd = build_make_cmd(repo, scratch, scratch, M2_FINAL_STAGE, spec, 1, config=config, root_stage=root_stage)
            subprocess.run(cmd[:-2] + [f'NATIVE_INPUT_OUTPUT={manifest}', 'native-build-inputs'],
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
    if full:
        tools = gcc_bootstrap_tools(packages[m2_1_spec().target]['version'])
        if tools:
            packages.update(effective_build_inputs(repo, config, tools)['packages'])
    record = dict(schema=2, packages=packages, bootstrap=bootstrap_inputs())
    return dict(record, sha256=digest(record))


def m2_1_spec() -> PackageBuildSpec:
    return PackageBuildSpec(
        target='package/feeds/packages/gcc',
        select_packages=GCC_ALL_PACKAGES,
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
        select_packages=GLIBC_ALL_PACKAGES,
    )
    parallel_libs = [
        PackageBuildSpec(
            stage='m2-base',
            target='package/libs/zlib',
            select_packages=ZLIB_ALL_PACKAGES,
        ),
        PackageBuildSpec(
            stage='m2-base',
            target='package/feeds/packages/zstd',
            select_packages=ZSTD_ALL_PACKAGES,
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


def overlay_packages():
    base = (UAPI_PACKAGE,) + GLIBC_CORE_PACKAGES + GCC_CORE_APKS
    return {
        'stage3': GCC_CORE_APKS,
        'libc': base,
        'libs': base + ZLIB_ALL_PACKAGES + ZSTD_ALL_PACKAGES + PKGCONF_ALL_PACKAGES,
    }
