#!/usr/bin/env python3
"""Test the Gitea CI branch and fast-forward only the tested commit."""
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import time
import xml.etree.ElementTree as ET

CACHE = Path.home() / 'gated.git'
QUEUE = Path.home() / 'openwrt-reviews'
TARGET = 'main'
LOGS = Path.cwd() / 'logs'
CHECKS = Path('/var/lib/openwrt-ci/checks')


class CheckFailed(Exception):
    pass


def redact(line):
    return re.sub(r'(?im)^.*(?:password|passwd|secret|token|authorization|cookie|private.key|://[^/ ]+@).*$',
                  '[redacted]', line)


def save(report):
    for directory in (LOGS, CHECKS / report['commit']):
        directory.mkdir(parents=True, exist_ok=True)
        tmp = directory / 'summary.tmp'
        tmp.write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n')
        tmp.replace(directory / 'summary.json')


def notify(report):
    # Reporting does not decide whether a tested commit may fast-forward.
    repository = os.environ.get('GITEA_REPOSITORY')
    if not repository:
        report['status_update_error'] = 'Set GITEA_REPOSITORY to owner/repository'
        return
    sha = report['commit']
    try:
        subprocess.run(['/opt/jenkins/gt', 'api', f'repos/{repository}/statuses/{sha}', '--silent',
                        '-f', 'context=jenkins/openwrt-ci', '-f', 'state=' + report['status'],
                        '-f', 'target_url=' + report['console_url'],
                        '-f', 'description=Jenkins #' + str(report['build_number']) + ' ' + report['stage']],
                       check=True, timeout=10)
    except (OSError, subprocess.SubprocessError) as exc:
        print(f'Gitea status update failed: {exc}', file=sys.stderr)
        report['status_update_error'] = str(exc)


def run_check(command, cwd, log):
    with subprocess.Popen(command, cwd=cwd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                          text=True, errors='replace') as proc:
        for line in proc.stdout:
            line = redact(line)
            print(line, end='', flush=True)
            log.write(line)
        return proc.wait()



def git(*args):
    return subprocess.check_output(['git', '-C', CACHE, *args], text=True).strip()


def dependency(name, revision, destination):
    """Use Gitea snapshots from the exact feed and submodule revisions."""
    if not re.fullmatch('[a-z0-9_-]+', name) or not re.fullmatch('[0-9a-f]{40}', revision):
        raise ValueError('Invalid dependency revision')
    repo = Path.home() / 'ci-deps' / name.replace('_', '-')
    archive = Path.home() / 'snapshots' / (revision + '.tar')
    if not archive.exists():
        if subprocess.call(['git', '-C', repo, 'cat-file', '-e', revision]):
            subprocess.run(['git', '-C', repo, 'fetch', '-q', '--depth=1', '--no-tags', 'origin', revision], check=True)
        subprocess.run(['git', '-C', repo, 'archive', '-o', archive, revision], check=True)
    destination.mkdir(parents=True, exist_ok=True)
    subprocess.run(['tar', '-xf', archive, '-C', destination], check=True)


def checkout(sha, directory):
    source = directory / 'tree'
    subprocess.run(['git', 'clone', '-qn', CACHE, source], check=True)
    subprocess.run(['git', '-C', source, 'checkout', '-q', '--detach', sha], check=True)
    return source


def restore_dependencies(source, sha):
    for name, spec in json.loads((source / 'configs/feed-mirrors-snapshot.json').read_text()).items():
        dependency(name, spec['commit'], source / 'feeds' / name)
    theme = 'package/custom/luci-theme-argon'
    dependency('luci-theme-argon', git('rev-parse', sha + ':' + theme), source / theme)


def docs_only(source, base, sha):
    # Treat renames as delete + add so moving code to a doc path still gets review.
    raw = subprocess.check_output(
        ['git', 'diff', '--raw', '-z', '--no-renames', '--ignore-submodules=none', base, sha, '--'],
        cwd=source)
    fields = raw.split(b'\0')
    if not raw or len(fields) % 2 != 1 or fields[-1]:
        return False
    for metadata, name in zip(fields[::2], fields[1::2]):
        if not metadata.startswith((b':100644 100644 ', b':000000 100644 ', b':100644 000000 ')):
            return False
        path = Path(os.fsdecode(name))
        if (path.suffix.lower() not in {'.md', '.markdown', '.rst', '.adoc'}
                and path.name.upper() not in {'README', 'CHANGELOG', 'CONTRIBUTING', 'AUTHORS', 'NEWS'}
                and not (name.startswith(b'docs/') and path.suffix.lower() == '.txt')):
            return False
    return True


def schedule_review(source, base, sha, report):
    try:
        if docs_only(source, base, sha):
            report['review'] = dict(mode='advisory', queued=False, skipped='docs-only', base=base)
            print('Gemini review skipped: documentation only', flush=True)
            return
    except (OSError, subprocess.CalledProcessError):
        print('Cannot classify changes, requesting Gemini review', flush=True)
    enqueue_review(base, sha, report)


def enqueue_review(base, sha, report):
    from jenkins_review import load_settings, review_metadata
    try:
        options = load_settings()
        job = QUEUE / f"{report['build_number']}-{sha}.json"
        tmp = job.with_suffix('.tmp')
        tmp.write_text(json.dumps(dict(base=base, commit=sha, build_number=report['build_number'],
                                       settings=options), ensure_ascii=False))
        tmp.replace(job)
        report['review'] = dict(mode='advisory', queued=True, base=base, **review_metadata(options))
        print('Gemini review queued:', CHECKS / sha / 'review.json', flush=True)
    except (OSError, ValueError) as exc:
        report['review'] = dict(mode='advisory', queued=False)
        print('Gemini review settings or queue unavailable:', type(exc).__name__, flush=True)


def review_next():
    from jenkins_review import load_settings, review, validate_settings
    jobs = QUEUE.glob('*.json')
    job = min(jobs, key=lambda p: p.stat().st_mtime_ns, default=None)
    if not job:
        return
    try:
        data = json.loads(job.read_text())
        base, sha = data['base'], data['commit']
        if not all(re.fullmatch('[0-9a-f]{40}', value) for value in (base, sha)):
            raise ValueError('Invalid review revision')
        destination = CHECKS / sha
        print('Reviewing', base, sha, flush=True)
        try:
            # Older tickets predate per-build settings. Never archive editable text.
            options = validate_settings(data['settings']) if 'settings' in data else load_settings()
            with tempfile.TemporaryDirectory(dir='/var/lib/openwrt-check') as tmp:
                directory = Path(tmp)
                source = checkout(sha, directory)
                restore_dependencies(source, sha)
                directory.chmod(0o755)
                review(source, base, sha, directory, redact, options)
                result = json.loads((directory / 'review.json').read_text())
                markdown = (directory / 'review.md').read_text()
        except Exception as exc:
            result = dict(verdict='incomplete', summary=f'审查环境异常 ({type(exc).__name__})',
                          findings=[], mode='advisory')
            markdown = result['summary'] + '\n'
        result.update(base=base, commit=sha, build_number=data['build_number'])
        # Keep the CI summary owned exclusively by the push job. Publish JSON last.
        for name, content in [('review.md', markdown),
                              ('review.json', json.dumps(result, ensure_ascii=False, indent=2) + '\n')]:
            tmp = destination / (name + '.tmp')
            tmp.write_text(content)
            tmp.replace(destination / name)
        print(sha, result['verdict'], flush=True)
    finally:
        job.unlink()


def check(sha, base, directory, report):
    source = checkout(sha, directory)
    report['stage'] = 'static'
    save(report)
    with (LOGS / 'static.log').open('w') as log:
        for cmd in (['git', 'diff', '--check', base, 'HEAD'],
                    ['python3', '-B', Path(__file__).parent / 'tests/static_checks.py', '--base', base]):
            if run_check(cmd, source, log):
                raise CheckFailed('Static checks failed')
    report.update(static='success', stage='dependencies')
    save(report)
    restore_dependencies(source, sha)
    schedule_review(source, base, sha, report)
    directory.chmod(0o755)

    # Only the reporter directory is writable by the unprivileged host tests.
    output = source / 'logs'
    output.mkdir(exist_ok=True)
    subprocess.run(['setfacl', '-m', 'u:owrt-check:rwx', output], check=True)
    lock = source / '.git/openwrt-checkout.lock'
    lock.touch()
    subprocess.run(['setfacl', '-m', 'u:owrt-check:rw', lock], check=True)
    command = ['sudo', '-n', '-u', 'owrt-check', '/usr/bin/python3', '-B', 'scripts/tests/run-host-tests.py',
               '--gate', 'commit', '-j4', '--junit', 'logs/host.xml']
    report['stage'] = 'host-tests'
    save(report)
    with (LOGS / 'host-tests.log').open('w') as log:
        code = run_check(command, source, log)
    xml = output / 'host.xml'
    if xml.is_file():
        suite = ET.parse(xml)
        for case in suite.iter('testcase'):
            if case.find('failure') is not None or case.find('error') is not None:
                report['failed_tests'].append(case.get('name'))
        for node in suite.iter():
            if node.text:
                node.text = redact(node.text)
        suite.write(LOGS / 'host.xml', encoding='utf-8', xml_declaration=True)
    if code == 1 or report['failed_tests']:
        raise CheckFailed('Host checks failed')
    if code:
        raise RuntimeError(f'Host runner exited {code}')
    report.update(host_tests='success', stage='merge')
    save(report)


def main():
    sha = os.environ['CI_SHA']
    if os.environ['CI_REF'] != 'refs/heads/ci/' + TARGET or not re.fullmatch('[0-9a-f]{40}', sha):
        sys.exit('Unknown CI target')
    number = int(os.environ['BUILD_NUMBER'])
    start = time.monotonic()
    build_url = os.environ.get('BUILD_URL') or f'http://127.0.0.1:8080/job/openwrt-ci/{number}/'
    report = dict(commit=sha, target=TARGET, build_number=number, status='pending', merged=False,
                  stage='checkout', failed_stage=None, failed_tests=[],
                  console_url=build_url.rstrip('/') + '/console')
    save(report)
    notify(report)
    try:
        git('fetch', '-q', '--no-tags', 'origin', f'+refs/heads/{TARGET}:refs/heads/{TARGET}',
            f'+refs/heads/ci/{TARGET}:refs/heads/ci/{TARGET}')
        if sha != git('rev-parse', 'refs/heads/ci/' + TARGET):
            raise RuntimeError('Push superseded')
        base = git('rev-parse', 'refs/heads/' + TARGET)
        git('merge-base', '--is-ancestor', base, sha)
        print(f'{TARGET}: {base} -> {sha}', flush=True)
        with tempfile.TemporaryDirectory(dir='/var/lib/openwrt-check') as tmp:
            check(sha, base, Path(tmp), report)
        git('push', 'origin', f'{sha}:refs/heads/{TARGET}')
        report.update(status='success', merged=True, stage='merged')
    except Exception as exc:
        report.update(status='failure' if isinstance(exc, CheckFailed) else 'error',
                      failed_stage=report['stage'], error=redact(str(exc)))
        print(report['error'], file=sys.stderr)
    report['duration'] = round(time.monotonic() - start, 2)
    for path in LOGS.iterdir():
        if path.suffix in ('.xml', '.log'):
            shutil.copyfile(path, CHECKS / sha / ('junit.xml' if path.name == 'host.xml' else path.name))
    notify(report)
    save(report)
    return 0 if report['merged'] else 1


if __name__ == '__main__':
    if sys.argv[1:] == ['--review-next']:
        review_next()
    else:
        sys.exit(main())
