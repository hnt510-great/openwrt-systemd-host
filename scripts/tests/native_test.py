"""Native test inputs. Use a disposable overlay, never the host signing key."""
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]
HOST = ROOT / os.environ.get('NATIVE_HOST_ROOT', 'build_dir/native-host')
HOST_BIN = ROOT / os.environ.get('NATIVE_HOST_DIR', HOST / 'staging_dir/host') / 'bin'
APK = HOST_BIN / 'apk'
WORK = ROOT / os.environ.get('NATIVE_WORK_DIR', 'build_dir/native')
REPO = ROOT / os.environ.get('NATIVE_REPO_DIR', 'bin/systemd/packages/x86_64')
IMAGES = ROOT / os.environ.get('NATIVE_IMAGES_DIR', 'bin/systemd/targets/x86/64-glibc')
SERVICE_DEPS = ('libubus-dev', 'libubox-dev', 'libjson-c-dev', 'systemd-dev')


def test_keys(test):
    directory = tempfile.TemporaryDirectory(prefix='test-keys-')
    test.addCleanup(directory.cleanup)
    keys = Path(directory.name)
    key = keys / 'private-key.pem'
    subprocess.run(['openssl', 'ecparam', '-name', 'prime256v1', '-genkey', '-noout',
                    '-out', key], check=True)
    subprocess.run(['openssl', 'pkey', '-in', key, '-pubout', '-out', keys / 'public-key.pem'], check=True)
    return keys


def in_native(*packages, inputs=(), output=None):
    """Re-execute the current test under native-run with only its inputs mounted."""
    if ROOT == Path('/work') and os.environ.get('OPENWRT_TEST_SANDBOX') == '1':
        return
    command = [sys.executable, '-B', str(ROOT / 'scripts/native-run.py'),
               '--repo-dir', str(REPO), '--env', 'OPENWRT_TEST_SANDBOX=1']
    for flag, key in [('--root-dir', 'NATIVE_ROOT_DIR'), ('--root-manifest', 'NATIVE_ROOT_MANIFEST'),
                      ('--config', 'NATIVE_CONFIG')]:
        if os.environ.get(key):
            command.extend([flag, str(ROOT / os.environ[key])])
    for package in packages:
        command.extend(['--overlay-pkg', package])
    for path in ('scripts/tests', *inputs):
        command.extend(['--ro-bind-src', f'{ROOT / path}:/work/{path}'])
    args = sys.argv[1:]
    if output is not None:
        output.mkdir(parents=True, exist_ok=True)
        command.extend(['--bind-rw', f'{output.resolve()}:/work/output'])
        args = ['/work/output']
    command.extend(['--', '/usr/bin/python3', '-B', f'/work/scripts/tests/{Path(sys.argv[0]).name}', *args])
    os.execv(sys.executable, command)


def unsquashfs_tool():
    for name in ('unsquashfs4', 'unsquashfs'):
        path = HOST_BIN / name
        if path.is_file() and os.access(path, os.X_OK):
            return path
    tool = shutil.which('unsquashfs')
    if tool:
        return tool
    raise FileNotFoundError('unsquashfs is required to inspect the installer payload')
