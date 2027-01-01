#!/usr/bin/env python3
"""Manual signed-APK regression with two real versions of a development input."""

import argparse
import fcntl
import json
import os
from pathlib import Path
import resource
import shutil
import signal
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'scripts'))

from native_build.apk import verify_signed_apk_files
from native_build.hashing import sha256_file
from native_build.paths import find_host_apk
from native_build.root import development
from native_build.root.repository.producers import read_producers_ledger
from native_build.root.verification import verify_native_root
from native_build.runner import ninja_state
from native_build.runner.environment import build_sandbox_env
from native_build.runner.sandbox import build_bwrap_apk_overlay_cmd, build_bwrap_ro_cmd

NATIVE_ROOT = ROOT / 'build_dir/native-root'
ROOT_MANIFEST = ROOT / 'build_dir/native-root.manifest.json'
APK = find_host_apk(ROOT)
HEADER = 'X11/extensions/applewmconst.h'
PC = '/usr/share/pkgconfig/applewmproto.pc'
FILES = {
    'CMakeLists.txt': """
cmake_minimum_required(VERSION 3.20)
project(probe C CXX)
include(CheckSymbolExists)
check_symbol_exists(AppleWMForceQuitLocal "X11/extensions/applewmconst.h" FEATURE)
configure_file(config.in config.h)
add_custom_command(OUTPUT version.h COMMAND python3 ../generate.py version.h
                   DEPENDS ../generate.py /usr/share/pkgconfig/applewmproto.pc)
add_executable(probe main.cpp header.c feature.c generator.cpp version.h)
target_include_directories(probe PRIVATE ${CMAKE_BINARY_DIR})
target_link_libraries(probe PRIVATE /work/lib/provider.a)
""",
    'meson.build': """
project('probe', 'c', 'cpp')
cc = meson.get_compiler('c')
data = configuration_data()
data.set10('FEATURE', cc.has_header_symbol('X11/extensions/applewmconst.h', 'AppleWMForceQuitLocal'))
configure_file(output: 'config.h', configuration: data)
version = custom_target('version', output: 'version.h',
    command: [find_program('python3'), files('generate.py'), '@OUTPUT@'])
executable('probe', 'main.cpp', 'header.c', 'feature.c', 'generator.cpp', version,
           link_args: ['/work/lib/provider.a'])
""",
    'generate.py': """
import pathlib, sys
pc = pathlib.Path('/usr/share/pkgconfig/applewmproto.pc').read_text()
version = next(line.split()[1] for line in pc.splitlines() if line.startswith('Version:'))
pathlib.Path(sys.argv[1]).write_text('#define VERSION ' + version.split('.')[1] + '\\n')
""",
    'config.in': '#cmakedefine01 FEATURE\n',
    'main.cpp': """
extern "C" int header(void), feature(void), provider(void);
int generated();
int main(){return header() + feature() + provider() + generated();}
""",
    'header.c': """
#include <X11/extensions/applewmconst.h>
#ifdef AppleWMForceQuitLocal
int header(void){return 8;}
#else
int header(void){return 0;}
#endif
""",
    'feature.c': '#include "config.h"\nint feature(void){return FEATURE;}\n',
    'generator.cpp': '#include "version.h"\nint generated(){return VERSION;}\n',
}


def run(args, **kwargs):
    result = subprocess.run(args, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                            text=True, timeout=120, **kwargs)
    if result.returncode:
        sys.stderr.write(result.stdout[-3000:])
        result.check_returncode()
    return result


def install(base, packages, dev, launcher):
    upper, work, mount = (base / name for name in ('upper', 'work', 'mount'))
    for folder in (upper, work, mount):
        folder.mkdir(parents=True)
    verify_signed_apk_files(APK, NATIVE_ROOT / 'etc/apk/keys',
                            [dev, packages / 'packages.adb', launcher])
    try:
        run(build_bwrap_apk_overlay_cmd(NATIVE_ROOT, upper, work, mount, APK, packages,
                                        ['sccache', str(dev)], apk_upgrade=True))
    finally:
        if (work / 'work').exists():
            (work / 'work').chmod(0o700)
    item = {'apk': sha256_file(dev)}
    item['manifest'] = development._inventory(base.parent, APK, dev, item['apk'])
    for path in (upper / 'usr/include' / HEADER, upper / PC[1:]):
        os.utime(path, (0, 0))
    return upper, {'provider': item}


def signed_output(base, binary):
    payload = base / 'payload'
    payload.mkdir(exist_ok=True)
    shutil.copyfile(binary, payload / 'probe')
    (payload / 'probe').chmod(0o755)
    output = base / 'probe.apk'
    run([APK, 'mkpkg', '--files', payload, '--info', 'name:probe', '--info', 'version:1-r1',
         '--info', 'arch:x86_64', '--output', output, '--sign-key', base / 'key.pem'],
        env=dict(os.environ, SOURCE_DATE_EPOCH='0'))
    verify_signed_apk_files(APK, base / 'keys', [output])
    return sha256_file(output)


def adapter_test(base, adapter, subdir, layers, changes, launcher):
    source = base / 'build_dir' / adapter
    state = base / 'pkg-state' / adapter
    ticket = base / 'tmp' / ('.overlay-' + adapter)
    library = base / adapter
    for path in (source, state, ticket, library):
        path.mkdir(parents=True)
    binary = source / subdir
    target = '/work/src/' + subdir
    for name, text in FILES.items():
        (source / name).write_text(text)
    env = build_sandbox_env(ROOT / 'build_dir/native/tmp/.effective.config', prefix_map_pkg='probe')
    env['SOURCE_DATE_EPOCH'] = '1'

    def execute(command, upper):
        with tempfile.TemporaryDirectory(dir=base) as mount:
            work = Path(mount)
            for name in ('src', 'lib'):
                (work / name).mkdir()
            ro = []
            rw = [(source, '/work/src'), (library, '/work/lib')]
            current = dict(env)
            cmd, private = ninja_state.prepare_command(ticket, source, work, command, current, ro, rw)
            run(build_bwrap_ro_cmd(NATIVE_ROOT, work, current, cmd, overlay_upper=upper,
                                   ro_binds=ro, rw_binds=rw, chdir_sandbox='/work/src',
                                   private_pid=private, as_pid_1=private))
            report = work / 'ninja-report.json'
            return json.loads(report.read_text()) if report.is_file() else {}

    products = {}
    for mode in ('old', 'incremental', 'fresh', 'warm', 'corrupt'):
        upper = layers[int(mode != 'old')]
        if mode == 'incremental':
            binary.rename(ticket / 'previous')
        elif mode != 'old':
            shutil.rmtree(binary)
        if mode == 'corrupt':
            entries = [p for p in (state / 'cpp-cache').rglob('*') if p.is_file() and len(p.name) > 30]
            assert entries
            for entry in entries:
                entry.write_bytes(b'corrupt')
        inputs = dict(source=str(source), binary=subdir, cache=mode != 'fresh', flags='probe',
                      compiler=env['CC'], root=json.loads(ROOT_MANIFEST.read_text())['generation_id'],
                      epoch='1', launcher=launcher)
        (ticket / 'ninja.json').write_text(json.dumps(dict(inputs=inputs, state=str(state), changes=changes,
                                                            incremental=mode in ('old', 'incremental'))))
        value = 16 if mode == 'old' else 32
        (library / 'provider.c').write_text(f'int provider(void){{return {value};}}\n')
        execute(['/bin/sh', '-ec', 'cd /work/lib && gcc -c provider.c && ar rcs provider.a provider.o'], upper)
        os.utime(library / 'provider.a', (0, 0))
        if adapter == 'cmake':
            execute(['/usr/bin/cmake', '-S', '/work/src', '-B', target, '-G', 'Ninja'], upper)
        else:
            execute(['/usr/bin/meson', 'setup', target, '/work/src'], upper)
        assert (binary / '.openwrt-sccache').is_file() == (mode != 'fresh'), (adapter, mode)
        report = execute(['/usr/bin/ninja', '-C', target, '-j16'], upper)
        expected = 20 if mode == 'old' else 46
        execute(['/bin/sh', '-c', f'{target}/probe; test $? -eq {expected}'], upper)
        products[mode] = signed_output(base, binary / 'probe')
        layouts = report.pop('layouts', None)
        print(adapter, mode, products[mode], report, flush=True)
        if mode == 'old':
            prior = dict(sources=ninja_state._tree(source, True), layouts=layouts)
            (state / 'ninja.json').write_text(json.dumps(prior))
        if mode == 'incremental':
            assert report['compiled'] == 3 and report['reused'] == 1 and report['linked'] == 1
            shutil.rmtree(ticket / 'previous')
        if mode == 'warm':
            assert report['cache_hits'] == 4
        if mode == 'corrupt':
            assert report['cache_misses'] == 4
    assert products.pop('old') != products['fresh']
    assert len(set(products.values())) == 1, products


def compiler_identity(base, upper):
    """Identical preprocessor text can still give distinct ELF file symbols."""
    work = base / 'identity'
    (work / 'cache').mkdir(parents=True)
    env = build_sandbox_env(ROOT / 'build_dir/native/tmp/.effective.config', prefix_map_pkg='probe')
    env.update(SOURCE_DATE_EPOCH='1', SCCACHE_DIR='/work/cache', SCCACHE_DIRECT='false',
               SCCACHE_SERVER_UDS='/tmp/test-source.sock')
    for name in ('first', 'second'):
        (work / (name + '.c')).write_text('/* empty translation unit */\n')
    (work / 'epoch.c').write_text('const char when[] = __DATE__ " " __TIME__;\n')
    command = ['/usr/bin/bash', '-ec', """
        sccache --start-server
        trap 'sccache --stop-server' EXIT
        for unit in first second epoch; do
            gcc -c "$unit.c" -o "$unit.ref"
            sccache gcc -c "$unit.c" -o "$unit.o"
            sccache gcc -c "$unit.c" -o "$unit.o"
        done
    """]
    run(build_bwrap_ro_cmd(NATIVE_ROOT, work, env, command, overlay_upper=upper, private_pid=True))
    assert (work / 'first.ref').read_bytes() != (work / 'second.ref').read_bytes()
    for name in ('first', 'second', 'epoch'):
        assert signed_output(base, work / (name + '.ref')) == signed_output(base, work / (name + '.o')), name
    print('ELF source names and SOURCE_DATE_EPOCH OK', flush=True)

    # Exercise the private namespace used by the foreground Ninja supervisor.
    # Detached bubblewrap reapers hide the compiler's rusage from Make.
    def cpu():
        usage = resource.getrusage(resource.RUSAGE_CHILDREN)
        return usage.ru_utime + usage.ru_stime

    probe = ['python3', '-I', '-S', '-c',
             'import os, time\nassert os.getpid() == 1\n'
             'start = time.process_time()\nwhile time.process_time() - start < .1: sum(range(1000))']
    start = cpu()
    run(build_bwrap_ro_cmd(NATIVE_ROOT, work, env, probe, overlay_upper=upper,
                           private_pid=True, as_pid_1=True))
    assert cpu() - start >= .09
    print('Private PID namespace CPU accounting OK', flush=True)

    # Signal only the actual supervisor. A group signal would also terminate
    # the child and could hide a namespace PID 1 ignoring cancellation.
    (work / 'ninja-session.json').write_text('{"cache":true}')
    (work / 'ninja-run.py').touch()
    runner = ROOT / 'scripts/native_build/runner/ninja_sandbox.py'
    command = ['python3', '-I', '-S', '/work/ninja-run.py', 'python3', '-I', '-S', '-c', """
import os, signal, time
from pathlib import Path
parent = os.getppid()
assert parent == 1 and b'/work/ninja-run.py' in Path('/proc/1/cmdline').read_bytes().split(b'\\0')
assert Path(os.environ['SCCACHE_SERVER_UDS']).is_socket()
os.kill(parent, signal.SIGTERM)
time.sleep(1)
"""]
    cancel = build_bwrap_ro_cmd(NATIVE_ROOT, work, env, command, overlay_upper=upper,
                                ro_binds=[(runner, '/work/ninja-run.py')], private_pid=True, as_pid_1=True)
    result = subprocess.run(cancel, timeout=10)
    assert result.returncode == 128 + signal.SIGTERM, result.returncode
    assert not json.loads((work / 'ninja-report.json').read_text()).get('built')
    print('Private PID 1 cancellation with signed sccache OK', flush=True)


def precompiled_headers(base, layers):
    """Exercise the signed launcher with two indistinguishable -E streams."""
    cache = base / 'pch-cache'
    cache.mkdir()
    env = build_sandbox_env(ROOT / 'build_dir/native/tmp/.effective.config', prefix_map_pkg='probe')
    env.update(SOURCE_DATE_EPOCH='1', SCCACHE_DIR='/work/cache', SCCACHE_DIRECT='false',
               SCCACHE_SERVER_UDS='/tmp/test-pch.sock')
    for value, upper in enumerate(layers, 1):
        with tempfile.TemporaryDirectory(dir=base) as tmp:
            work = Path(tmp)
            (work / 'cache').mkdir()
            # Macro definitions disappear from ordinary preprocessor output.
            (work / 'macro.hh').write_text(
                f'#include <{HEADER}>\n#ifdef AppleWMForceQuitLocal\n'
                '#define VALUE 2\n#else\n#define VALUE 1\n#endif\n')
            (work / 'macro.cpp').write_text('int main(){return VALUE;}\n')
            # GCC emits the path of this PCH in place of its inline definitions.
            (work / 'inline.hh').write_text('#include "macro.hh"\ninline int number(){return VALUE;}\n')
            (work / 'inline.cpp').write_text('int main(){return number();}\n')
            command = ['/usr/bin/bash', '-ec', f"""
                sccache --start-server
                trap 'sccache --stop-server' EXIT
                g++ -include macro.hh macro.cpp -o reference
                g++ -include inline.hh inline.cpp -o reference-inline
                sccache g++ -MD -MF macro.d -x c++-header -c macro.hh -o macro.hh.gch
                g++ -include macro.hh macro.cpp -o macro
                g++ -x c++-header -c inline.hh -o inline.hh.gch
                sccache g++ -fpch-preprocess -include inline.hh -MD -MF inline.d -c inline.cpp -o inline.o
                g++ inline.o -o inline
                for probe in reference reference-inline macro inline; do
                    result=0
                    ./$probe || result=$?
                    test "$result" -eq {value}
                done
            """]
            run(build_bwrap_ro_cmd(NATIVE_ROOT, work, env, command, overlay_upper=upper,
                                   rw_binds=[(cache, '/work/cache')], chdir_sandbox='/work', private_pid=True))
            assert signed_output(base, work / 'reference') == signed_output(base, work / 'macro')
            assert signed_output(base, work / 'reference-inline') == signed_output(base, work / 'inline')
            print('PCH macro and inline function', value, 'OK', flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('repo', type=Path, help='signed native repository with sccache')
    parser.add_argument('old', type=Path, help='signed xorgproto 2026.1 APK')
    parser.add_argument('new', type=Path, help='signed xorgproto 2026.2 APK')
    args = parser.parse_args()
    packages = args.repo.resolve()
    errors = verify_native_root(NATIVE_ROOT, ROOT_MANIFEST, ROOT / 'build_dir/native-m2', ROOT,
                                check_tree_hash=True, check_apk_audit=False)
    if errors:
        raise RuntimeError(errors)
    with tempfile.TemporaryDirectory() as tmp:
        base = Path(tmp).resolve()
        (base / 'keys').mkdir()
        run(['openssl', 'genrsa', '-out', base / 'key.pem', '2048'])
        run(['openssl', 'rsa', '-in', base / 'key.pem', '-pubout', '-out', base / 'keys/key.pub.pem'])
        with (packages / '.repo-index.flock').open('rb') as lock:
            fcntl.flock(lock, fcntl.LOCK_SH)
            launcher = packages / read_producers_ledger(packages)['sccache']['filename']
            first, left = install(base / 'old', packages, args.old.resolve(), launcher)
            second, right = install(base / 'new', packages, args.new.resolve(), launcher)
            tool_key = sha256_file(launcher)
        reason, paths = development.development_delta(base, left, right)
        assert not reason and len(paths) == 3
        for name, subdir in [('cmake', 'openwrt-native-build'), ('meson', 'openwrt-build')]:
            adapter_test(base, name, subdir, [first, second], paths, tool_key)
        compiler_identity(base, second)
        precompiled_headers(base, [first, second])


if __name__ == '__main__':
    main()
