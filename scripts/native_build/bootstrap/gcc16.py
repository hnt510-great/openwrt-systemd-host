"""Fedora 45 GCC sources shared by the M1 sysroot and the M2 recipe."""

from contextlib import contextmanager
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile

from native_build.hashing import compute_tree_sha256, sha256_file

VERSION = '16.2.1'
LOCK = 'toolchain/gcc/gcc16.json'
FEED = 'feeds/packages/devel/gcc'
KEY = Path('/usr/share/distribution-gpg-keys/fedora/RPM-GPG-KEY-fedora-45-primary')
MEMBERS = ('spec', 'gcc', 'isl', 'nvptx_tools', 'newlib_cygwin')
# The policy is independent of the ordered patch table. Dropping a conditional
# row must fail even when all the remaining files match their digests.
FEDORA = '0 2 3 4 5 6 7 8 9 10 11 12 50 100'.split()
LOCAL = '010 820 850 990 991 handoff'.split()
CONDITIONS = {'5': 'isl', '6': 'isl', '7': 'libstdcxx_docs', '10': 'fedora>=29',
              '50': 'isl', '100': 'rhel>=9', 'handoff': 'm2'}
ENV = {'PATH': '/usr/bin:/bin', 'LC_ALL': 'C'}


def install_version(version):
    """GCC 16 uses major-only private directories. Keep historical layouts intact."""
    return version.split('.')[0] if version == VERSION else version


def checked(path, expected):
    if not path.is_file() or path.is_symlink() or sha256_file(path) != expected:
        raise RuntimeError(f'Missing or mismatched GCC source: {path}')
    return path


def selected(series, stage):
    if stage not in ('m1', 'm2'):
        raise ValueError(f'Invalid GCC preparation stage: {stage}')
    enabled = {'always', 'isl', 'fedora>=29', stage}
    return [row for row in series if row['condition'] in enabled]


def validate_series(series):
    if [row['id'] for row in series] != FEDORA + LOCAL:
        raise RuntimeError('Unexpected GCC patch order, duplicate or missing patch')
    if len({row['file'] for row in series}) != len(series):
        raise RuntimeError('Duplicate GCC patch file')
    for row in series:
        number = row['id']
        local = number in LOCAL
        if local:
            expected = 'host-gcc-handoff.patch' if number == 'handoff' else f'patches-15.x/{number}-'
            if not row['file'].startswith(expected):
                raise RuntimeError(f'Wrong local GCC patch: {number}')
        if (row['source'] != ('feed' if local else 'srpm') or row['cwd'] != '.'
                or row['strip'] != int(local or number == '100')
                or row['condition'] != CONDITIONS.get(number, 'always')
                or Path(row['file']).is_absolute() or '..' in Path(row['file']).parts):
            raise RuntimeError(f'Unexpected GCC patch policy: {number}')


def metadata(repo):
    lock = json.loads((repo / LOCK).read_text())
    series = json.loads((repo / FEED / 'gcc16-series.json').read_text())
    if (lock['schema'] != 1 or lock['version'] != VERSION
            or set(lock['math']) != {'gmp', 'mpfr', 'mpc'}
            or lock['gcc']['file'] != f"gcc-{VERSION}-{lock['date']}.tar.xz"
            or lock['isl']['file'] != f"isl-{lock['isl']['version']}.tar.bz2"
            or lock['srpm']['url'].split('/')[-1] != lock['srpm']['file']):
        raise RuntimeError('Invalid GCC source lock')
    for name in ('nvptx_tools', 'newlib_cygwin'):
        if lock[name]['file'] != f"{name.replace('_', '-')}-{lock[name]['gitrev']}.tar.xz":
            raise RuntimeError(f'Invalid GCC {name} revision')
    for item in [lock['srpm'], *(lock[k] for k in MEMBERS), *lock['math'].values()]:
        if Path(item['file']).name != item['file'] or not re.fullmatch('[0-9a-f]{64}', item['sha256']):
            raise RuntimeError('Invalid GCC source name or checksum')
    return lock, series


def check_selection(lock, filename, checksum, math):
    if (filename != lock['gcc']['file'] or checksum != lock['gcc']['sha256']
            or math != [lock['math'][name]['file'] for name in ('gmp', 'mpfr', 'mpc')]):
        raise RuntimeError('GCC source lock disagrees with Make selection')


def recipe_inputs(repo, fields, make):
    """Read only rules and declarations. No downloaded files or RPM tools."""
    lock, series = metadata(repo)
    if fields['PKG_VERSION'] != lock['version'] or fields['PKG_SOURCE_URL']:
        raise RuntimeError('Unexpected GCC source version or download fallback')
    check_selection(lock, fields['PKG_SOURCE'], fields['PKG_HASH'],
                    [fields[name] + '.tar.gz' for name in ('GMPSRC', 'MPFRSRC', 'MPCSRC')])
    for name, item in lock['math'].items():
        download = make.partition(f'Download/{name}=')[2].split('\nDownload/', 1)[0]
        if (f"FILE:=$({name.upper()}SRC).tar.gz" not in download or
                re.findall(r'^\s*HASH:=(\S+)', download, re.M) != [item['sha256']]):
            raise RuntimeError(f'GCC source lock disagrees with Download/{name}')
    patches = []
    for row in selected(series, 'm2'):
        checksum = (sha256_file(repo / FEED / row['file']) if row['source'] == 'feed'
                    else row['sha256'])
        patches.append((f"{row['file']} -p{row['strip']}", checksum))
    return lock, patches


def check_signature(rpm, db, key, fingerprint):
    cmd = ['rpmkeys', '--dbpath', str(db)]
    subprocess.run([*cmd, '--import', key], check=True, env=ENV)
    keys = subprocess.check_output([*cmd, '--list'], text=True, env=ENV)
    if [line.split()[0].upper() for line in keys.splitlines()] != [fingerprint]:
        raise RuntimeError('Wrong Fedora 45 signing key')
    report = subprocess.check_output([*cmd, '-Kv', rpm], text=True, env=ENV)
    signer = re.findall(r'signature, key fingerprint: ([0-9a-fA-F]+): OK$', report, re.M)
    if ([s.upper() for s in signer] != [fingerprint] or 'Header SHA256 digest: OK' not in report
            or 'Payload SHA256 digest: OK' not in report):
        raise RuntimeError(f'Incomplete Fedora SRPM signature verification: {report}')
    return report.strip().splitlines()[1:]


def check_members(directory, lock, series):
    entries = [lock[k] for k in MEMBERS] + [r for r in series if r['source'] == 'srpm']
    if sorted(p.name for p in directory.iterdir()) != sorted(e['file'] for e in entries):
        raise RuntimeError('Unexpected or missing GCC SRPM member')
    for item in entries:
        checked(directory / item['file'], item['sha256'])
    spec = (directory / lock['spec']['file']).read_text()
    macros = dict(re.findall(r'^%global (\w+) (\S+)', spec, re.M))
    for k, expected in {'gcc_version': lock['version'], 'DATE': lock['date'], 'gitrev': lock['gitrev'],
                        'isl_version': lock['isl']['version'], 'nvptx_tools_gitrev': lock['nvptx_tools']['gitrev'],
                        'newlib_cygwin_gitrev': lock['newlib_cygwin']['gitrev']}.items():
        if macros.get(k) != expected:
            raise RuntimeError(f'GCC spec disagrees with {k}')
    if re.findall(r'^Patch(\d+): (\S+)', spec, re.M) != [
            (r['id'], r['file']) for r in series if r['source'] == 'srpm']:
        raise RuntimeError('GCC spec and Fedora patch table disagree')


@contextmanager
def verified_sources(repo, dl, key=KEY):
    lock, series = metadata(repo)
    validate_series(series)
    with tempfile.TemporaryDirectory(prefix='gcc16-') as tmp:
        work = Path(tmp)
        # Check and use the same private copies, including the outer envelope.
        def snapshot(source, item):
            dest = work / source.name
            shutil.copyfile(source, dest)
            return checked(dest, item['sha256'])

        rpm = snapshot(dl / lock['srpm']['file'], lock['srpm'])
        signature = check_signature(rpm, work / 'rpmdb', key, lock['srpm']['fingerprint'])
        members = work / 'members'
        members.mkdir()
        with subprocess.Popen(['rpm2cpio', rpm], stdout=subprocess.PIPE, env=ENV) as process:
            subprocess.run(['cpio', '-id', '--quiet', '--no-absolute-filenames', '--no-preserve-owner'],
                           cwd=members, stdin=process.stdout, check=True, env=ENV)
            if process.wait():
                raise RuntimeError('Cannot extract GCC SRPM')
        check_members(members, lock, series)
        sources = {k: members / lock[k]['file'] for k in MEMBERS}
        for k, item in lock['math'].items():
            sources[k] = snapshot(dl / item['file'], item)
        for row in series:
            sources[row['id']] = (members / row['file'] if row['source'] == 'srpm'
                                  else snapshot(repo / FEED / row['file'], row))
        yield lock, series, sources, signature


def apply_patch(root, row, patch):
    checked(patch, row['sha256'])
    result = subprocess.run(['patch', '--batch', '--forward', '--fuzz=0', '--no-backup-if-mismatch',
                             f"-p{row['strip']}", '-i', patch.resolve()], cwd=root / row['cwd'],
                            env=ENV, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    if result.returncode:
        raise RuntimeError(f"Cannot apply {row['file']}: {result.stdout}")
    offsets = []
    target = None
    for line in result.stdout.splitlines():
        if line.startswith('patching file '):
            target = line.removeprefix('patching file ')
        elif match := re.fullmatch(r'Hunk #(\d+) succeeded at \d+ \(offset (-?\d+) lines?\)\.', line):
            offsets.append([target, int(match[1]), int(match[2])])
        else:
            raise RuntimeError(f"Unexpected patch diagnostic for {row['file']}: {line}")
    if offsets != row['offsets']:
        raise RuntimeError(f"Unexpected offsets for {row['file']}: {offsets}")


def unpack(archive, root, strip=0):
    subprocess.run(['tar', '--extract', '--no-same-owner', '--no-same-permissions',
                    f'--strip-components={strip}', '--file', archive], cwd=root, env=ENV, check=True, umask=0o022)


def replace(path, before, after, count):
    data = path.read_bytes()
    if data.count(before) != count:
        raise RuntimeError(f'Unexpected GCC preparation context: {path}')
    path.write_bytes(data.replace(before, after))


def add_math(root, sources):
    for name in ('gmp', 'mpfr', 'mpc'):
        archive = sources[name]
        unpack(archive, root)
        (root / name).symlink_to(archive.name.removesuffix('.tar.gz'))
    for name, count in [('acinclude.m4', 1), ('configure', 2)]:
        replace(root / 'gmp' / name, b'\nvoid g(){}\n',
                b'\nvoid g(int a,t1 const*b,t1 c,t2 d,t1 const*e,int f){}\n', count)
    replace(root / 'configure', b"extra_mpfr_configure_flags='--with",
            b"extra_mpfr_configure_flags='--disable-lto --with", 1)


def prepare(repo, dl, dest, stage, key=KEY, m1_receipt=None):
    """Materialize a new tree. Make may have created a single preparation stamp."""
    dest.mkdir(parents=True, exist_ok=True)
    if any(not (p.is_file() and not p.is_symlink() and p.match('.prepared*_check'))
           for p in dest.iterdir()):
        raise RuntimeError(f'GCC source directory is not clean: {dest}')
    if stage not in ('m1', 'm2'):
        raise ValueError(f'Invalid GCC preparation stage: {stage}')
    previous = json.loads(m1_receipt.read_text()) if m1_receipt else None
    with tempfile.TemporaryDirectory(dir=dest.parent, prefix='.gcc16-') as scratch:
        root = Path(scratch)
        receipt = materialize(repo, dl, root, stage, key)
        if m1_receipt:
            if (stage != 'm2' or previous['stage'] != 'm1' or previous['sources'] != receipt['sources']
                    or previous['patches'] != receipt['patches'][:-1]
                    or previous['common_sha256'] != previous['tree_sha256']
                    or previous['tree_sha256'] != receipt['common_sha256']):
                raise RuntimeError('M1 and M2 GCC sources differ')
        for path in root.iterdir():
            path.rename(dest / path.name)
        return receipt


def materialize(repo, dl, dest, stage, key):
    with verified_sources(repo, dl, key) as (lock, series, sources, signature):
        unpack(sources['gcc'], dest, strip=1)
        unpack(sources['isl'], dest)
        subprocess.run(['chmod', '-R', 'a+rX,u+w,go-w', '.'], cwd=dest, check=True, env=ENV)
        for row in selected(series, 'm1'):
            apply_patch(dest, row, sources[row['id']])
        m4 = dest / ('isl-' + lock['isl']['version']) / 'm4'
        reference = (m4 / 'ax_prog_cxx_for_build.m4').stat()
        os.utime(m4 / 'ax_prog_cc_for_build.m4', ns=(reference.st_atime_ns, reference.st_mtime_ns))
        gcc = dest / 'gcc'
        for name, value in [('BASE-VER', lock['version'] + '\n'), ('DATESTAMP', lock['date'] + '\n'),
                            ('DEV-PHASE', '')]:
            if (gcc / name).read_text() != value:
                raise RuntimeError(f'Unexpected gcc/{name}')
        replace(gcc / 'config/i386/t-linux64', b'\nMULTILIB_OSDIRNAMES', b'\n# MULTILIB_OSDIRNAMES', 3)
        subprocess.run(['./contrib/gcc_update', '--touch'], cwd=dest, check=True,
                       env=ENV, stdout=subprocess.DEVNULL)
        receipt = dict(stage=stage, signature=signature, sources=lock,
                       patches=selected(series, stage), common_sha256=compute_tree_sha256(dest))
        if stage == 'm2':
            add_math(dest, sources)
            apply_patch(dest, series[-1], sources['handoff'])
            receipt['m2_only'] = ['Makefile.in', 'configure', 'gmp', 'mpfr', 'mpc',
                                  *(lock['math'][k]['file'].removesuffix('.tar.gz')
                                    for k in ('gmp', 'mpfr', 'mpc'))]
        receipt['tree_sha256'] = compute_tree_sha256(dest) if stage == 'm2' else receipt['common_sha256']
        return receipt
