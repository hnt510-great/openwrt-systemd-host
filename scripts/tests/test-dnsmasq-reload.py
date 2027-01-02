#!/usr/bin/env python3
"""Check dnsmasq reload status and signalling with a simulated procd."""
from pathlib import Path
import subprocess
import tempfile
import unittest


INIT = Path(__file__).resolve().parents[2] / 'package/network/services/dnsmasq/files/dnsmasq.init'
FIXTURE = r'''
. "$1"
BASECONFIGFILE="$PWD/dnsmasq.conf"
config_load() { :; }
config_foreach() {
    local name
    for name in first second; do "$1" "$name"; done
}
service_running() { [ "$1" != "$stopped" ]; }
ubus() { :; }
jsonfilter() { cat; }
rc_procd() {
    [ -z "$changed" ] || echo 'port=1053' > "$BASECONFIGFILE.$changed"
    return "${start_rc:-0}"
}
procd_send_signal() {
    echo "$1 $2"
    [ "$2" != "$fail_hup" ] || return 7
}
reload_service $instance
'''


class DnsmasqReloadTests(unittest.TestCase):
    def test_probe_cgroup_placement(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            procs = root / 'cgroup.procs'
            init = root / 'dnsmasq.init'
            script = INIT.read_text().replace('/sys/fs/cgroup/cgroup.procs', './cgroup.procs')
            init.write_text(script.replace('/run/systemd/system', './systemd'))
            for systemd in (False, True):
                if systemd:
                    (root / 'systemd').mkdir()
                for pid in ('', '123'):
                    with self.subTest(systemd=systemd, pid=pid):
                        procs.write_text('unchanged\n')
                        subprocess.run(['sh', '-c', '. ./dnsmasq.init; dnsmasq_leave_cgroup "$1"',
                                        'test', pid], cwd=root, check=True, timeout=10)
                        expected = 'unchanged' if systemd else pid or '0'
                        self.assertEqual(procs.read_text(), expected + '\n')

    def reload(self, **settings):
        with tempfile.TemporaryDirectory() as tmp:
            result = subprocess.run(['sh', '-c', FIXTURE, 'test', str(INIT)], cwd=tmp,
                                    env=settings, text=True, capture_output=True, timeout=10)
        self.assertEqual(result.stderr, '')
        return result.returncode, result.stdout.splitlines()

    def test_changed_last_instance_is_successful_without_hup(self):
        self.assertEqual(self.reload(changed='second'), (0, ['dnsmasq first']))

    def test_named_instance(self):
        self.assertEqual(self.reload(instance='first', changed='first'), (0, []))
        self.assertEqual(self.reload(instance='first'), (0, ['dnsmasq first']))

    def test_new_instance_does_not_get_hup(self):
        self.assertEqual(self.reload(stopped='first'), (0, ['dnsmasq second']))

    def test_start_error_is_returned_without_hup(self):
        self.assertEqual(self.reload(start_rc='5'), (5, []))

    def test_failed_hup_survives_later_success(self):
        self.assertEqual(self.reload(fail_hup='first'), (7, ['dnsmasq first', 'dnsmasq second']))


if __name__ == '__main__':
    unittest.main()
