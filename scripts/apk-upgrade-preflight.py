#!/usr/bin/env python3
"""Local snapshot guards and the historical device-specific upgrade checks."""
import hashlib
import base64
import importlib.util
import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import re
import shlex
import subprocess

TREE = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('apk_migrations', TREE / 'scripts/apk-migrations.py')
MIGRATIONS = importlib.util.module_from_spec(spec)
spec.loader.exec_module(MIGRATIONS)
spec = importlib.util.spec_from_file_location('preflight_elf', TREE / 'scripts/elf-abi.py')
ELF = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ELF)


def digest(path):
    with Path(path).open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def production_destination(destination):
    config = json.loads((TREE / 'configs/lan-apk-feeds.json').read_text())
    return Path(config['destination']).resolve() == Path(destination).resolve()


def native_destination(destination):
    public = Path(destination) / 'public'
    return (public / 'active').is_symlink() or (public / 'releases').exists()


def policy(destination):
    """Device settings are only for the historical upgrade workflow."""
    if not production_destination(destination):
        return None
    result = json.loads((TREE / 'configs/lan-apk-feeds.json').read_text()).get('upgrade_preflight')
    return result if result and result.get('ssh_target') else None


def require_coordinator(destination, prepared=False, *, configured=False):
    """Protect the native aliases even on an empty host with no device settings."""
    if prepared:
        return
    if configured or production_destination(destination) or native_destination(destination):
        raise ValueError('Production feeds require the coordinated staged publication; '
                         'use scripts/publish-changed-feeds.sh')


def installed_records(data):
    result = {}
    for record in data.split('\n\n'):
        info, folder, files = {}, '', []
        for line in record.splitlines():
            if len(line) < 2 or line[1] != ':':
                continue
            key, value = line[0], line[2:]
            if key == 'F':
                folder = value
            elif key == 'R':
                files.append(folder + '/' + value)
            elif key in 'PVCDop':
                info[key] = value
        if 'P' in info:
            info['files'] = files
            result[info['P']] = info
    return result


def image_sequence(name):
    """Build number of a kernel image name in either naming scheme."""
    match = re.fullmatch(r'linux-image-.+-(?:g([0-9]+)|([0-9]+)-(?:openwrt|amd64))', name)
    if not match:
        raise ValueError('Invalid kernel image name: ' + name)
    return int(match[1] or match[2])


def validate_transition(baseline, packages, abi, migrations=None):
    if baseline.get('model', 'generations') == 'packages':
        # Kernel packages carry their own modules; kmods are configuration
        # only, so there is no per-module ABI transition to validate.
        return
    records = installed_records(baseline['installed'])
    current = baseline['abi']
    candidates = {p['name']: p for p in packages
                  if 'kernel=' + abi in p.get('depends', []) or
                  (p['name'] == 'kernel' and p['version'] == abi)}
    payloads = {p['name']: p for p in packages if p.get('origin') == 'kernel-generations'}
    logical = {n for n in records if n.startswith('kmod-') and '-owrt-' not in n and n != 'kmod'}
    if current != abi:
        issues = []
        missing = sorted(logical - candidates.keys())
        if missing:
            issues.append('installed modules have no target ABI tracker: ' + ', '.join(missing))
        pinned = []
        for line in baseline['world'].splitlines():
            match = re.fullmatch(r'([^@<>=~\s]+)(?:@[^<>=~\s]+)?(.*)', line)
            if not match:
                continue
            name, constraint = match.groups()
            if name not in logical | {'kernel', 'kernel-dev-headers', 'linux-image-openwrt'}:
                continue
            record, target = records.get(name, {}), candidates.get(name)
            if (not target or not constraint or
                    (constraint.startswith('=') and constraint[1:] == target['version'])):
                continue
            if (constraint == '=' + record.get('V', '') or
                    constraint == '><' + record.get('C', '')):
                pinned.append(line)
        if pinned:
            issues.append('world locks block the target kernel ABI:\n  ' + '\n  '.join(sorted(pinned)) +
                          '\nReview these exact logical tracker locks; keep generation payload protection pins intact.')
        if issues:
            raise ValueError('Upgrade preflight: ' + '\n'.join(issues))
        for name in sorted(logical):
            pins = [d.split('=', 1) for d in candidates[name].get('depends', [])
                    if d.startswith(name + '-') and '-owrt-' in d and '=' in d]
            if (len(pins) != 1 or pins[0][0] not in payloads or
                    payloads[pins[0][0]]['version'] != pins[0][1]):
                raise ValueError('Upgrade preflight: missing target generation payload: ' + name)
    migrations = migrations if migrations is not None else MIGRATIONS.rules(TREE / 'configs/apk-migrations.json')
    for old, rule in migrations.items():
        if old not in records or old not in candidates:
            continue
        for target in rule['to']:
            if target not in candidates or target not in candidates[old].get('depends', []):
                raise ValueError('Upgrade preflight: compatibility dependency missing: ' + old + ' -> ' + target)
        owners = [records[old]]
        for dep in records[old].get('D', '').split():
            name = re.split(r'[<>=~]', dep, 1)[0]
            if name.startswith(old + '-') and '-owrt-' in name and name in records:
                owners.append(records[name])
        for owner in owners:
            for name in owner['files']:
                bookkeeping = (name == 'usr/lib/apk/packages/' + old + '.list' or
                    re.fullmatch(r'usr/lib/openwrt-kernel/[^/]+/kmods/' + re.escape(old) + r'\.json', name))
                if not bookkeeping:
                    raise ValueError('Upgrade preflight: empty compatibility rule would discard a real file: ' + name)


def readiness(destination, packages, abi, full=False):
    """Catch router compatibility omissions before expensive feed staging.

    With full=True this is the one complete (ELF-fingerprinted) router scan
    that preflight(baseline=...) reuses instead of scanning the router again.
    """
    selected_policy = policy(destination)
    if not selected_policy:
        return None
    target = selected_policy['ssh_target']
    baseline = capture(target) if full else remote(target, BASELINE)
    validate_transition(baseline, list(packages), abi)
    return baseline


def solver_error(stderr):
    """Keep the root conflict and final blocker when dependency output is long."""
    if len(stderr) <= 8192:
        return stderr
    return stderr[:6144] + '\n... dependency details omitted ...\n' + stderr[-2048:]


BASELINE = r'''
import fcntl,hashlib,json,os,pathlib
def h(b): return hashlib.sha256(b).hexdigest()
root=pathlib.Path('/')
lock_path='/lib/apk/db/lock'
try:
 lock=open(lock_path,'rb')
except FileNotFoundError:
 # APK creates this file on its first write transaction.
 lock=open(lock_path,'ab')
with lock:
 fcntl.flock(lock,fcntl.LOCK_SH)
 paths={'world':'/etc/apk/world','installed':'/lib/apk/db/installed',
        'protected':'/etc/openwrt-kernel/protected','state':'/etc/openwrt-kernel/state.json'}
 data={k:pathlib.Path(p).read_bytes() for k,p in paths.items()}
 # A cut-off APK commit leaves files ahead of the database until apk-resume.
 if pathlib.Path('/lib/apk/db/transaction/journal').exists():
  raise SystemExit('Router has an interrupted APK transaction; run apk-resume on the router first')
 state=json.loads(data['state']); release=os.uname().release
 if state.get('schema')==2:
  # Kernel packages: userspace is kernel-independent; boot counting never
  # blocks publication.
  if state.get('phase','ready')!='ready' or not any(k==release or e.get('release')==release
                                                  for k,e in state.get('kernels',{}).items()):
   raise SystemExit('Router kernel baseline is not adopted')
  abis={None}; model='packages'
 else:
  abis={g['abi'] for g in state['generations'].values() if g.get('release')==release}; model='generations'
  if len(abis)!=1 or state.get('pending') or state.get('phase')!='ready':
   raise SystemExit('Router kernel baseline is ambiguous or has an unfinished trial')
 hashes={k:h(v) for k,v in data.items()}
 for p in [pathlib.Path('/etc/apk/repositories'),*pathlib.Path('/etc/apk/repositories.d').glob('*'),
           *pathlib.Path('/lib/apk/repositories.d').glob('*'),
           *pathlib.Path('/etc/apk/keys').glob('*')]:
  if p.is_file(): hashes[str(p)]=h(p.read_bytes())
 hashes['apk']=h(pathlib.Path('/usr/bin/apk').read_bytes())
 result={'schema':1,'model':model,'abi':abis.pop(),'release':release,'boot_id':pathlib.Path('/proc/sys/kernel/random/boot_id').read_text().strip(),
         'legacy_modules':model=='generations' or any(
             not (entry.get('release') or name).endswith('-amd64') for name,entry in state.get('kernels',{}).items()),
         'hashes':hashes,'world':data['world'].decode(),'installed':data['installed'].decode()}
 print(json.dumps(result))
'''

SIMULATE = r'''
import hashlib,json,pathlib,subprocess,sys,tempfile,urllib.request
request=json.load(sys.stdin)
with tempfile.TemporaryDirectory(prefix='apk-release-check-') as folder:
 root=pathlib.Path(folder); cache=root/'cache'; cache.mkdir(); repos=[]
 for i,entry in enumerate(request['indexes']):
  with urllib.request.urlopen(entry['url'],timeout=30) as stream: data=stream.read()
  if hashlib.sha256(data).hexdigest()!=entry['sha256']: raise SystemExit('Candidate index changed')
  repo=root/str(i); repo.mkdir(); index=repo/'packages.adb'; index.write_bytes(data)
  repos+=['--repository',str(index)]
 command=['apk','--no-logfile','--cache-dir',str(cache),*repos]
 if request.get('replace_managed'):
  origin=request['origin'].rstrip('/'); lines=[]
  sources=[pathlib.Path('/etc/apk/repositories'),*pathlib.Path('/etc/apk/repositories.d').glob('*.list'),
           *pathlib.Path('/lib/apk/repositories.d').glob('*.list')]
  for source in sources:
   if not source.is_file(): continue
   for line in source.read_text().splitlines():
    if not any(t.startswith((origin+'/abi/',origin+'/current/',origin+'/kernel-upgrades/')) for t in line.split()): lines.append(line)
  config=root/'repositories.list'; config.write_text('\n'.join(lines)+'\n')
  command+=['--repositories-file',str(config)]
 update=subprocess.run(command+['update'],capture_output=True,text=True)
 if update.returncode: print(json.dumps({'returncode':update.returncode,'stdout':update.stdout,'stderr':update.stderr})); sys.exit(0)
 helptext=subprocess.run(['apk','upgrade','--help'],capture_output=True,text=True).stdout
 # The minimal self-upgrade solver leaves per-name flags in the simulated
 # database. Ask directly for the complete final transaction, not that early
 # bootstrap phase, when binding the ELF audit to the transaction plan.
 args=['upgrade','--simulate','--no-preupgrade']; plan=root/'plan.json'
 if request.get('userspace_only'): args.append('--userspace-only')
 if '--plan-json' in helptext: args+=['--plan-json',str(plan)]
 invocation=command+args
 if request.get('migration_world') is not None:
  world=root/'migration-world'; world.write_text(request['migration_world'])
  # Bind only in a private mount namespace; live world/database stay unchanged.
  invocation=['unshare','--mount','--propagation','private','sh','-c',
   'mount --bind "$1" /etc/apk/world || exit; shift; exec "$@"',
   'elf-world-view',str(world),*invocation]
 result=subprocess.run(invocation,capture_output=True,text=True)
 report={'returncode':result.returncode,'stdout':result.stdout,'stderr':result.stderr}
 if plan.exists(): report['plan']=json.loads(plan.read_text())
 print(json.dumps(report))
'''


REMOTE_TIMEOUT = 60
CAPTURE_TIMEOUT = 180


def remote(target, code, request=None, *, timeout=REMOTE_TIMEOUT):
    if not re.fullmatch(r'[A-Za-z0-9_.@:-]+', target) or target.startswith('-'):
        raise ValueError('Invalid preflight SSH target')
    command = 'sudo -n python3 -c ' + shlex.quote(code)
    try:
        result = subprocess.run(['ssh', '-o', 'BatchMode=yes', '-o', 'ConnectTimeout=8',
                                 target, command], input=json.dumps(request) if request else None,
                                text=True, capture_output=True, timeout=timeout)
    except subprocess.TimeoutExpired as error:
        raise ValueError('Router upgrade preflight timed out; release was not promoted') from error
    if result.returncode:
        raise ValueError('Router upgrade preflight failed: ' + result.stderr[-4096:])
    return json.loads(result.stdout)


def apk_identity(digest_hex):
    """Return the APK database's Q1 identity for an index or plan digest."""
    digest_bytes = bytes.fromhex(digest_hex)
    if len(digest_bytes) < 20:
        raise ValueError('Invalid APK identity digest')
    return 'Q1' + base64.b64encode(digest_bytes[:20]).decode()


def capture(target, managed_apks=None):
    code = BASELINE.replace(' print(json.dumps(result))', ' # Combined baseline is emitted below.') + '\n' + ELF_BASELINE.replace('__ELF_SOURCE__', repr(
        (TREE / 'scripts/elf-abi.py').read_text())).replace('__ELF_POLICY__', repr(ELF.POLICY))
    request = {'managed_apks': sorted(managed_apks) if managed_apks is not None else None}
    return remote(target, code, request, timeout=CAPTURE_TIMEOUT)


ELF_BASELINE = r'''
import stat,sys
entries=json.load(sys.stdin)['managed_apks']
managed={tuple(entry) for entry in entries} if entries is not None else None
namespace={'__name__':'remote_elf_inspection','__file__':'/nonexistent/scripts/elf-abi.py'}
exec(__ELF_SOURCE__,namespace)
namespace['POLICY']=__ELF_POLICY__
canonical_fn=namespace['canonical']
elf_fn=namespace['elf']
lstat=os.lstat; readlink=os.readlink; dirname=os.path.dirname; join=os.path.join
islnk=stat.S_ISLNK; isreg=stat.S_ISREG
os_open=os.open; os_read=os.read; os_close=os.close
open_flags=os.O_RDONLY|getattr(os,'O_NOFOLLOW',0)|getattr(os,'O_NONBLOCK',0)
elf_records={}; identities=[]
for record in result['installed'].split('\n\n'):
 fields=dict(line.split(':',1) for line in record.partition('\nF:')[0].splitlines()
             if line.startswith(('P:', 'V:', 'C:', 'D:', 'p:')))
 name,version=fields.get('P'),fields.get('V')
 if not name or (managed is not None and (name,version,fields.get('C')) not in managed): continue
 folder=''; paths=[]
 for line in record.splitlines():
  if line.startswith('F:'): folder=line[2:]
  elif line.startswith('R:'): paths.append('/'+folder+'/'+line[2:])
 inventory={'schema':1,'package':name,'version':version,'files':{},'links':{}}
 for path in paths:
  try:
   before=lstat(path)
   mode=before.st_mode
   if islnk(mode):
    canonical=canonical_fn(path)
    inventory['links'][canonical]=canonical_fn(join(dirname(path),readlink(path)))
   elif isreg(mode):
    if before.st_size<4: continue
    fd=os_open(path,open_flags)
    try:
     magic=os_read(fd,4)
    finally:
     os_close(fd)
    if magic!=b'\x7fELF': continue
    item=elf_fn(path)
    if item:
     after=lstat(path)
     ident_before=(before.st_dev,before.st_ino,before.st_size,before.st_mtime_ns,before.st_ctime_ns)
     ident_after=(after.st_dev,after.st_ino,after.st_size,after.st_mtime_ns,after.st_ctime_ns)
     if ident_before!=ident_after:raise RuntimeError('ELF changed during baseline scan: '+path)
     canonical=canonical_fn(path)
     inventory['files'][canonical]=item
     identities.append((canonical,ident_after))
  except FileNotFoundError:
   continue
 elf_records[name]={'name':name,'version':version,'depends':fields.get('D','').split(),
                    'provides':fields.get('p','').split(),'elf':inventory}
if pathlib.Path('/lib/apk/db/installed').read_bytes()!=data['installed']:
 raise SystemExit('APK database changed during ELF baseline scan')
result['elf']=elf_records
result['hashes']['elf']=h(json.dumps([elf_records,identities],sort_keys=True).encode())
print(json.dumps(result))
'''


def same_baseline(before, after):
    return all(before[k] == after[k] for k in ('abi', 'release', 'boot_id', 'hashes'))


def snapshot_hashes(snapshot):
    root = Path(snapshot)
    paths = [p for p in sorted(root.rglob('*')) if p.is_file()]
    # Rehash every file on EVERY pass. Only independent reads run in parallel;
    # no stat/mtime cache may bypass the post-validation integrity checks.
    with ThreadPoolExecutor(max_workers=4) as workers:
        return dict(zip((str(p.relative_to(root)) for p in paths), workers.map(digest, paths)))


def validate_elf_transition(baseline, userspace_manifest, simulation, managed_apks=None):
    audit = userspace_manifest.get('elf_abi')
    if not audit:
        if baseline.get('elf'):
            raise ValueError('Upgrade preflight: prepared userspace lacks an ELF audit')
        return None
    if 'elf' not in baseline or 'plan' not in simulation:
        raise ValueError('Upgrade preflight: ELF validation requires a fresh baseline and APK transaction plan')
    records = dict(baseline['elf'])
    for change in simulation['plan']['changes']:
        name, version = change['name'], change['after']
        if version is None:
            records.pop(name, None)
            continue
        if managed_apks is not None:
            digest_hex = change.get('package_digest')
            if not digest_hex:
                raise ValueError(f'Upgrade preflight: missing APK identity for {name}-{version}')
            identity = apk_identity(digest_hex)
            if (name, version, identity) not in managed_apks:
                records.pop(name, None)
                continue
        info = audit['package_info'].get(name)
        inventory = audit['inventories'].get(name)
        alternative = audit.get('alternatives', {}).get(name, {}).get(version)
        if alternative:
            info, inventory = alternative, alternative['elf']
        if info and info['version'] == version and (
                managed_apks is None or apk_identity(info['hashes']) == identity):
            records[name] = {**info, 'elf': inventory or {'files': {}, 'links': {}, 'schema': 1}}
        elif name in records and records[name]['elf']['files']:
            raise ValueError(f'Upgrade preflight: {name}-{version} lacks an exact audited ELF inventory')
    # Actual final payloads protect even old/unmanaged consumers without so: locks.
    return ELF.validate(records, require_metadata=False)


def migration_world(baseline, userspace_manifest):
    """Move exact pins to their audited metadata rebuild, preserving pin intent."""
    audit = userspace_manifest.get('elf_abi', {})
    installed = installed_records(baseline['installed'])
    lines, changes = [], []
    for line in baseline['world'].splitlines():
        match = re.fullmatch(r'([^@<>=~\s]+)(@[^<>=~\s]+)?(.*)', line)
        if not match:
            lines.append(line)
            continue
        name, tag, constraint = match.groups()
        entries = audit.get('migration', {}).get(name, [])
        if isinstance(entries, dict):
            entries = [entries]
        info = audit.get('package_info', {}).get(name, {})
        record = installed.get(name, {})
        entry = next((e for e in entries if e['before'] == record.get('V')), None)
        if entry:
            alternative = audit.get('alternatives', {}).get(name, {}).get(entry['after'])
            if alternative:
                info = alternative
        replacement = constraint
        if entry and record.get('V') == entry['before'] and info.get('version') == entry['after']:
            if constraint == '=' + entry['before']:
                replacement = '=' + entry['after']
            elif constraint == '><' + record.get('C', ''):
                identity = info.get('hashes', '')
                if not re.fullmatch(r'(?:[a-f0-9]{40}|[a-f0-9]{64})', identity):
                    raise ValueError('ELF migration lacks a verified APK identity: ' + name)
                # APK checksum dependencies use the first 20 identity bytes,
                # even when a v3 index carries the complete SHA-256 identity.
                replacement = '><Q1' + base64.b64encode(bytes.fromhex(identity)[:20]).decode()
        updated = name + (tag or '') + replacement
        if updated != line:
            changes.append({'package': name, 'before': line, 'after': updated})
        lines.append(updated)
    world = '\n'.join(lines) + '\n'
    return world, changes


def prepared_record(result):
    path = Path(result['snapshot']).resolve()
    return {'snapshot': str(path), 'files': snapshot_hashes(path)}


def check_prepared(result, record):
    if prepared_record(result) != record:
        raise ValueError('Prepared release changed after upgrade validation')


def validate_module_loader(baseline, simulation):
    """The booted kernel alone cannot tell us what the rescue entry needs."""
    if not baseline.get('legacy_modules'):
        return
    name = 'kmodloader-compat'
    installed = installed_records(baseline['installed'])
    requested = any(re.split(r'[@<>=~]', line, 1)[0] == name
                    for line in baseline['world'].splitlines())
    if name not in installed or not requested:
        raise ValueError('Legacy kernel retained. Explicitly install kmodloader-compat with '
                         'the split ubox and systemd-openwrt before publishing.')
    if 'plan' not in simulation or any(change['name'] == name and not change['after']
                                       for change in simulation['plan']['changes']):
        raise ValueError('Upgrade must retain kmodloader-compat for legacy kernels')


def validate_reused_generation(baseline, simulation, reused_generation):
    """Assert zero kernel-payload touches when reusing the router's running generation."""
    if not reused_generation:
        return None
    target_release = reused_generation.get('release')
    target_seq = reused_generation.get('sequence')
    if not target_release or not target_seq:
        raise ValueError('Upgrade preflight: invalid reused_generation specification')
    if baseline.get('release') != target_release:
        return 'router-on-different-generation'
    if 'plan' not in simulation:
        raise ValueError('Upgrade preflight: reused-generation assertion requires an APK transaction plan')
    touched = []
    for change in simulation['plan'].get('changes', []):
        name = change.get('name', '')
        before = change.get('before')
        after = change.get('after')
        if name in ('kernel', 'linux-image-openwrt', 'kernel-dev-headers') or name.startswith(
                ('linux-image-', 'linux-headers-', 'linux-base-', 'linux-binary-', 'linux-modules-', 'kmod-')):
            touched.append(f'{name} ({before} -> {after})')
    if touched:
        raise ValueError(
            f'Upgrade preflight: reused generation {target_release} must not modify kernel payloads '
            f'on a router already running {target_release}: ' + ', '.join(touched)
        )
    return 'passed'


def preflight(destination, origin, userspace, kernel, *, progress=None, expected_baseline=None,
              baseline=None, recheck=True, reused_generation=None, native_policy=None,
              managed_apks=None):
    """Bind simulation to snapshot hashes; authorize() rechecks before promotion.

    baseline: a complete capture() taken earlier in this publication (see
    readiness(full=True)); used as the simulated baseline without rescanning.
    recheck=False skips the post-simulation router rescan. Only a caller that
    itself compares receipt['baseline'] with a fresh capture() before moving
    any pointer may pass it; that later check covers this window too.
    """
    selected_policy = policy(destination) or native_policy
    if progress:
        progress(0, 'Record snapshot hashes')
    stages = {'userspace': prepared_record(userspace), 'kernel': prepared_record(kernel)}
    receipt = {'schema': 1, 'status': 'passed', 'stages': stages, 'baseline': None,
               'policy_sha256': digest(TREE / 'configs/lan-apk-feeds.json'),
               'migrations_sha256': digest(TREE / 'configs/apk-migrations.json'),
               'elf_policy_sha256': digest(ELF.POLICY_FILE),
               'elf_scanner_sha256': digest(TREE / 'scripts/elf-abi.py'),
               'elf_rebuilds_sha256': digest(ELF.REBUILDS_FILE),
               'diagnoser_sha256': digest(TREE / 'scripts/diagnose-apk-rebuild.py'),
               'allocator_sha256': digest(TREE / 'scripts/allocate-rebuild-releases.py'),
               'elf_type_abi_sha256': digest(TREE / 'scripts/elf-type-abi.py'),
               'cold_verify_sha256': digest(TREE / 'scripts/rebuild-cold-verify.py')}
    if userspace.get('reused_published_apks'):
        receipt['reused_published_apks'] = userspace['reused_published_apks']
    if selected_policy:
        if native_policy:
            receipt['native_releases_sha256'] = digest(TREE / 'configs/native-apk-releases.mk')
        target = selected_policy['ssh_target']
        if baseline is not None:
            if 'elf' not in baseline or 'elf' not in baseline.get('hashes', {}):
                raise ValueError('Upgrade preflight: reused router baseline lacks its ELF fingerprint')
            before = baseline
        else:
            if progress:
                progress(10, 'Read router baseline')
            before = capture(target, managed_apks) if managed_apks is not None else capture(target)
        # Readiness captures the APK/configuration baseline only. The full
        # capture adds an ELF fingerprint, which remains mandatory for all
        # subsequent same_baseline() checks and the promotion receipt.
        readiness_view = {**before, 'hashes': {k: v for k, v in before['hashes'].items() if k != 'elf'}}
        if expected_baseline is not None and not same_baseline(expected_baseline, readiness_view):
            raise ValueError('Router baseline changed during feed preparation; retry publication')
        userspace_manifest = json.loads((Path(userspace['snapshot']) / 'manifest.json').read_text()) if (Path(userspace['snapshot']) / 'manifest.json').exists() else {}
        mapped_world, world_changes = migration_world(before, userspace_manifest)
        migration = {'migration_world': mapped_world} if world_changes else {}
        receipt['elf_migration'] = {'changes': world_changes,
            'world_before_sha256': hashlib.sha256(before['world'].encode()).hexdigest(),
            'world_after_sha256': hashlib.sha256(mapped_world.encode()).hexdigest()}
        manifest = json.loads((Path(kernel['snapshot']) / 'manifest.json').read_text())
        latest = max(manifest['images'], key=image_sequence)
        packaged = not latest.endswith('-g' + str(image_sequence(latest)))
        # Kernel packages are versioned by build; the config ABI now only names
        # the userspace alias that legacy clients still follow.
        abi = userspace.get('kernel') if packaged else manifest['images'][latest]
        legacy_router = before.get('model', 'generations') == 'generations'
        # A legacy kernelctl cannot validate a kernel package. Its first step
        # is userspace-only: the new kernelctl, APK and feed list, no kernel.
        migration_step = legacy_router and packaged
        if migration_step:
            receipt['migration_step'] = 'userspace-only'
        validate_transition(before, [e['info'] for e in manifest['packages'].values()], abi)
        indexes = []
        roots = [Path(kernel['snapshot'])]
        # Match the existing client's first transaction: legacy feeds follow
        # the running ABI. The target ABI userspace view is validated on disk.
        if not legacy_router or abi == before['abi']:
            roots.append(Path(userspace['snapshot']))
        for root in roots:
            for index in sorted(root.rglob('packages.adb')):
                relative = index.relative_to(Path(destination) / 'public').as_posix()
                fetch_origin = selected_policy.get('fetch_origin', origin)
                indexes.append({'url': fetch_origin.rstrip('/') + '/' + relative,
                                'sha256': digest(index)})
        if progress:
            progress(30, 'Simulate router upgrade')
        simulation = remote(target, SIMULATE, {'indexes': indexes, **migration,
                                               **({'replace_managed': True, 'origin': origin} if native_policy else {}),
                                               **({'userspace_only': True} if migration_step else {})})
        receipt['simulation'] = simulation
        if simulation['returncode']:
            raise ValueError('Router rejects prepared release: ' + solver_error(simulation['stderr']))
        if native_policy:
            validate_module_loader(before, simulation)
        if not legacy_router or abi == before['abi']:
            receipt['elf_transition'] = validate_elf_transition(
                before, userspace_manifest, simulation, managed_apks)
            if reused_generation:
                receipt['reused_generation'] = reused_generation
                receipt['reused_generation_check'] = validate_reused_generation(
                    before, simulation, reused_generation)
        if legacy_router and abi != before['abi']:
            target_indexes = list(indexes)
            for index in sorted(Path(userspace['snapshot']).rglob('packages.adb')):
                relative = index.relative_to(Path(destination) / 'public').as_posix()
                target_indexes.append({'url': origin.rstrip('/') + '/' + relative,
                                       'sha256': digest(index)})
            if progress:
                progress(60, 'Simulate target ABI upgrade')
            target_simulation = remote(target, SIMULATE, {'indexes': target_indexes,
                                       'replace_managed': True, 'origin': origin, **migration})
            receipt['target_abi_simulation'] = target_simulation
            if target_simulation['returncode']:
                raise ValueError('Router rejects target ABI userspace view: ' +
                                 solver_error(target_simulation['stderr']))
            receipt['elf_transition'] = validate_elf_transition(
                before, userspace_manifest, target_simulation, managed_apks)
            if reused_generation:
                receipt['reused_generation'] = reused_generation
                receipt['reused_generation_check'] = validate_reused_generation(
                    before, target_simulation, reused_generation)
        if recheck:
            if progress:
                progress(80, 'Recheck router baseline')
            after = capture(target, managed_apks) if managed_apks is not None else capture(target)
            if not same_baseline(before, after):
                raise ValueError('Router baseline changed during upgrade validation')
        receipt['baseline'] = {k: v for k, v in before.items() if k not in ('world', 'installed', 'elf')}
    # The coordinator calls authorize() for BOTH views before any pointer can
    # move. Rehashing here would immediately duplicate that integrity check.
    if progress:
        progress(100, 'Upgrade preflight passed')
    return receipt


def authorize(destination, result, receipt, kind):
    if not receipt or receipt.get('schema') != 1 or receipt.get('status') != 'passed':
        raise ValueError('Missing successful upgrade preflight receipt')
    if native_destination(destination) or (production_destination(destination) and not policy(destination)):
        raise ValueError('Native feeds require the coordinated staged publication')
    if policy(destination) and not receipt.get('baseline'):
        raise ValueError('Production release lacks a router baseline')
    if (receipt['policy_sha256'] != digest(TREE / 'configs/lan-apk-feeds.json') or
            receipt['migrations_sha256'] != digest(TREE / 'configs/apk-migrations.json') or
            receipt.get('elf_policy_sha256') != digest(ELF.POLICY_FILE) or
            receipt.get('elf_scanner_sha256') != digest(TREE / 'scripts/elf-abi.py') or
            receipt.get('elf_rebuilds_sha256') != digest(ELF.REBUILDS_FILE) or
            ('diagnoser_sha256' in receipt and
             receipt['diagnoser_sha256'] != digest(TREE / 'scripts/diagnose-apk-rebuild.py')) or
            ('allocator_sha256' in receipt and
             receipt['allocator_sha256'] != digest(TREE / 'scripts/allocate-rebuild-releases.py')) or
            ('elf_type_abi_sha256' in receipt and
             receipt['elf_type_abi_sha256'] != digest(TREE / 'scripts/elf-type-abi.py')) or
            ('cold_verify_sha256' in receipt and
             receipt['cold_verify_sha256'] != digest(TREE / 'scripts/rebuild-cold-verify.py')) or
            ('native_releases_sha256' in receipt and
             receipt['native_releases_sha256'] != digest(TREE / 'configs/native-apk-releases.mk'))):
        raise ValueError('Upgrade policy changed after validation')
    check_prepared(result, receipt['stages'][kind])


def check_alias(result):
    alias = Path(result['alias'])
    previous = result['previous']
    current = str(alias.resolve()) if alias.exists() else None
    if current != previous:
        raise ValueError('Active release changed during preparation')
