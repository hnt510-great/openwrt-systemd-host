#!/usr/bin/env python3
"""Check the shared publisher helpers without signed artifacts."""
import errno
import importlib.util
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest import mock

TREE = Path(__file__).resolve().parents[2]
APK = Path('mock-apk')
PUBLISHER = TREE / 'scripts/publish-lan-apk-feeds.py'

spec = importlib.util.spec_from_file_location('lan_apk_publisher', PUBLISHER)
publisher = importlib.util.module_from_spec(spec)
spec.loader.exec_module(publisher)


class LinkFileTests(unittest.TestCase):
    def test_amd64_channel_and_retired_configuration_apks(self):
        for component in ('image', 'headers', 'modules', 'base', 'binary'):
            self.assertTrue(publisher.kernel_channel_package({'name': f'linux-{component}-7.3.8-104-amd64'}))
        self.assertFalse(publisher.kernel_channel_package({'name': 'kmod'}))
        prior = [dict(name=name, version='1-r1') for name in ('kmod', 'kmod-tun', 'mac80211-uapi-headers')]
        prior.append(dict(name='vpn', version='1-r1', depends=['kmod-tun>=1']))
        with self.assertRaisesRegex(ValueError, 'Missing amd64 replacement'):
            publisher.retired_amd64_apks(prior, prior)
        new = [dict(name='vpn', version='1-r2', depends=['kmod'])]
        self.assertEqual(publisher.retired_amd64_apks(prior, new),
                         {'kmod-tun-1-r1.apk', 'mac80211-uapi-headers-1-r1.apk', 'vpn-1-r1.apk'})

    def test_hardlink_when_available(self):
        with tempfile.TemporaryDirectory() as temporary:
            source = Path(temporary) / 'source.apk'
            destination = Path(temporary) / 'destination.apk'
            source.write_bytes(b'signed package')
            publisher.link_file(source, destination)
            self.assertTrue(source.samefile(destination))

    def test_copy_when_hardlink_is_unavailable(self):
        for code in (errno.EPERM, errno.EXDEV, errno.EOPNOTSUPP, errno.EMLINK):
            with self.subTest(errno=code), tempfile.TemporaryDirectory() as temporary:
                source = Path(temporary) / 'source.apk'
                destination = Path(temporary) / 'destination.apk'
                source.write_bytes(b'signed package')
                source.chmod(0o444)
                destination.write_bytes(b'old staged file')
                with mock.patch.object(publisher.os, 'link', side_effect=OSError(code, 'blocked')):
                    publisher.link_file(source, destination)
                self.assertEqual(destination.read_bytes(), source.read_bytes())
                self.assertFalse(source.samefile(destination))
                self.assertEqual(destination.stat().st_mode & 0o777, 0o644)
                destination.write_bytes(b'new staged file')
                self.assertEqual(source.read_bytes(), b'signed package')

    def test_unexpected_link_errors_propagate(self):
        with tempfile.TemporaryDirectory() as temporary:
            destination = Path(temporary) / 'destination.apk'
            with mock.patch.object(publisher.os, 'link', side_effect=OSError(errno.EIO, 'I/O error')):
                with self.assertRaises(OSError) as raised:
                    publisher.link_file(Path(temporary) / 'source.apk', destination)
            self.assertEqual(raised.exception.errno, errno.EIO)
            self.assertFalse(destination.exists())


class MetadataBatchTests(unittest.TestCase):
    def test_empty_input_does_not_invoke_apk(self):
        with mock.patch.object(publisher.subprocess, 'check_output') as command:
            self.assertEqual(list(publisher.dump_indexes(APK, [])), [])
        command.assert_not_called()

    def test_incomplete_or_extra_output_is_rejected(self):
        paths = [Path('first.apk'), Path('second.apk')]
        for output in ('{}', '{} {} {}', '{} broken'):
            with self.subTest(output=output), mock.patch.object(
                    publisher.subprocess, 'check_output', return_value=output):
                with self.assertRaises(ValueError):
                    list(publisher.dump_indexes(APK, paths))

    def test_failed_batch_does_not_yield_partial_metadata(self):
        with mock.patch.object(publisher.subprocess, 'check_output',
                side_effect=subprocess.CalledProcessError(1, 'apk', output='{}')):
            with self.assertRaises(subprocess.CalledProcessError):
                next(publisher.dump_indexes(APK, [Path('good.apk'), Path('bad.apk')]))


if __name__ == '__main__':
    unittest.main(verbosity=2)
