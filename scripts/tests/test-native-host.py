#!/usr/bin/env python3
"""Native host integrity checks using only temporary inputs."""
import json
from pathlib import Path
import shutil
import sys
import tempfile
import unittest

from native_test import ROOT, test_keys

sys.path.insert(0, str(ROOT / 'scripts'))
from native_build.host import tools


class NativeHost(unittest.TestCase):
    def test_relocation_preserves_executable_mode(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'wrapper'
            path.write_text('#!/bin/sh\nexec /old/bin/tool "$@"\n')
            path.chmod(0o751)
            tools._relocate_text_file(path, '/old', '/new')
            self.assertEqual(path.read_text(), '#!/bin/sh\nexec /new/bin/tool "$@"\n')
            self.assertEqual(path.stat().st_mode & 0o777, 0o751)

    def test_key_identity_and_permissions(self):
        openssl = Path(shutil.which('openssl'))
        keys = test_keys(self)
        private, public = keys / 'private-key.pem', keys / 'public-key.pem'
        verify = tools._verify_keypair_match
        self.assertEqual(verify(openssl, private, public), [])
        wrong = test_keys(self) / 'public-key.pem'
        self.assertIn('does not match private key', verify(openssl, private, wrong)[0])
        private.chmod(0o644)
        self.assertIn('mode 0600', verify(openssl, private, public)[0])

    def test_manifest_rejects_changed_or_missing_tool(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            apk = root / 'staging_dir/host/bin/apk'
            apk.parent.mkdir(parents=True)
            apk.write_text('original')
            manifest = {'schema_version': tools.SCHEMA_VERSION, 'tools': {'bin/apk': tools.sha256_file(apk)}}
            (root / tools.MANIFEST_NAME).write_text(json.dumps(manifest))
            apk.write_text('changed')
            self.assertIn('manifest tool SHA-256 mismatch: bin/apk', tools.verify_native_host(root, root))
            apk.unlink()
            self.assertIn(f'missing required host binary: {apk}', tools.verify_native_host(root, root))


if __name__ == '__main__':
    unittest.main()
