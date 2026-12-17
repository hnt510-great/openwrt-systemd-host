#!/usr/bin/env python3
"""Check host-side VM helpers without starting a guest."""
import gzip
from pathlib import Path
import tempfile
import unittest

from vm_helpers import alternate_kernel, extract_base


class VmHelpers(unittest.TestCase):
    def test_same_kernel_family(self):
        names = ('linux-image-amd64\nlinux-image-7.3.5-70-openwrt\n'
                 'linux-image-7.3.9-106-amd64\nlinux-image-7.3.9-107-amd64\n')
        self.assertEqual(alternate_kernel('7.3.9-106-amd64', names), '7.3.9-107-amd64')
        with self.assertRaisesRegex(ValueError, 'second kernel'):
            alternate_kernel('7.3.5-70-openwrt', names)

    def test_sparse_image_preserves_trailing_zeros(self):
        content = bytes(1024 * 1024) + b'data' + bytes(1024 * 1024 + 33)
        with tempfile.TemporaryDirectory() as tmp:
            for name, data in [('image.gz', gzip.compress(content)), ('image', content)]:
                image = Path(tmp) / name
                image.write_bytes(data)
                base = Path(tmp) / (name + '.raw')
                extract_base(image, base)
                self.assertEqual(base.read_bytes(), content)
                self.assertEqual(base.stat().st_mode & 0o222, 0)


if __name__ == '__main__':
    unittest.main()
