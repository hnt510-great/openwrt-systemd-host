"""Run a LuCI RPC backend with a stub CLI inside the native test sandbox."""
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest


class LuciBackendTest(unittest.TestCase):
    def setup_backend(self, source_path, cli, *, large_size, error_code, error_message):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.work = Path(temp.name)
        self.calls = self.work / 'calls.json'
        fake = self.work / Path(cli).name
        fake.write_text(f'''#!/usr/bin/env python3
import json, os, sys
with open(os.environ['CLI_CALLS'], 'w') as f:
    json.dump(sys.argv[1:], f)
mode = os.environ['CLI_MODE']
if mode == 'large':
    print('x' * {large_size})
elif mode == 'invalid':
    print('{{}}')
elif mode == 'error':
    error = dict(code={error_code}, message={error_message!r})
    print(json.dumps(dict(schema_version=1, ok=False, error=error)))
    sys.exit({error_code})
else:
    print(json.dumps(dict(schema_version=1, ok=True, error=None)))
''')
        fake.chmod(0o755)
        source = source_path.read_text()
        export = "return { '" + source_path.name + "': {"
        self.assertIn(cli, source)
        self.assertIn(export, source)
        source = source.replace(cli, str(fake)).replace(export, 'const methods = {')
        self.source = source.rsplit('} };', 1)[0] + '};\n'
        self.env = dict(os.environ, CLI_CALLS=str(self.calls), CLI_MODE='')

    def call(self, method, **args):
        script = self.work / 'run.uc'
        request = json.dumps(dict(args=args))
        script.write_text(self.source + f'print(sprintf("%J", methods.{method}.call({request})));\n')
        p = subprocess.run(['/usr/bin/ucode', script], env=self.env, capture_output=True, text=True, timeout=5)
        self.assertEqual(p.returncode, 0, p.stderr)
        return json.loads(p.stdout)

    def check_cli_failures(self, expected_code):
        for mode in ('large', 'invalid', 'error'):
            self.env['CLI_MODE'] = mode
            data = self.call('status')
            self.assertFalse(data['ok'], mode)
            self.assertEqual(data['schema_version'], 1)
            if mode == 'error':
                self.assertEqual(data['error']['code'], expected_code)
