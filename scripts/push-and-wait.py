#!/usr/bin/env python3
"""Push to the CI branch and wait for the exact revision's result."""
import argparse
import json
from pathlib import Path
import subprocess
import sys
import time

TARGET = 'main'
CHECKS = Path('/var/lib/openwrt-ci/checks')


def wait(sha, timeout):
    directory = CHECKS / sha
    summary = directory / 'summary.json'
    deadline = time.monotonic() + timeout
    announced = set()
    while time.monotonic() < deadline:
        if summary.is_file():
            data = json.loads(summary.read_text())
            if data.get('target') != TARGET:
                # An earlier branch may have tested the same commit.
                time.sleep(1)
                continue
            if data['commit'] != sha:
                raise ValueError('报告提交哈希不匹配')
            for key, label in [('build_number', f"Jenkins #{data['build_number']} 已启动"),
                               ('static', '静态检查通过'), ('host_tests', '主机测试通过')]:
                if key in data and key not in announced:
                    print('✓', label, flush=True)
                    announced.add(key)
            if 'review' in data and 'review' not in announced:
                if data['review'].get('skipped') == 'docs-only':
                    print('仅文档变更，已跳过 Gemini 审查', flush=True)
                elif data['review']['queued']:
                    print('Gemini 已排队后台审查，不影响合入。报告完成后可查看',
                          directory / 'review.md', flush=True)
                else:
                    print('Gemini 审查未能入队', flush=True)
                announced.add('review')
            if data['status'] != 'pending':
                if data['status'] == 'success' and data['merged']:
                    print(f"✓ 已合入 {TARGET}，耗时 {data['duration']} 秒")
                    result = 0
                else:
                    print(f"✗ {data['failed_stage']} 失败，{data.get('error', '')}")
                    if data['failed_tests']:
                        print('失败测试', ', '.join(data['failed_tests']))
                    print('正式分支未合入' if data['status'] == 'failure' else '未确认正式分支合入')
                    result = 1 if data['status'] == 'failure' else 2
                print('报告', summary)
                print('日志', data['console_url'])
                return result
        time.sleep(1)
    print(f'等待 Jenkins 超时，未确认合入。报告路径 {summary}', file=sys.stderr)
    return 2


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--timeout', type=int, default=600, help='等待秒数，默认 600')
    args = parser.parse_args()
    if subprocess.check_output(['git', 'branch', '--show-current'], text=True).strip() != TARGET:
        parser.error(f'请在 {TARGET} 分支执行')
    sha = subprocess.check_output(['git', 'rev-parse', 'HEAD'], text=True).strip()
    subprocess.run(['git', 'push', 'ci', f'{sha}:refs/heads/ci/{TARGET}'], check=True)
    print('✓ 已推送', sha, flush=True)
    return wait(sha, args.timeout)


if __name__ == '__main__':
    try:
        sys.exit(main())
    except (OSError, ValueError, subprocess.CalledProcessError) as exc:
        print(exc, file=sys.stderr)
        sys.exit(2)
