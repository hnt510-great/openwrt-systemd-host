#!/usr/bin/env python3
"""Run installer batches through the native UCI executable."""
import itertools
import os
from pathlib import Path
import shlex
import shutil
import subprocess
import tempfile
import unittest

from installer_fixture import ROOT, answers, core
from native_test import in_native


class InstallerUCI(unittest.TestCase):
    def test_uci_matrix(self):
        uci = Path(os.environ.get('INSTALLER_TEST_UCI', '/usr/sbin/uci'))
        dhcp = ROOT / 'package/network/services/dnsmasq/files/dhcp.conf'
        for proto, ipv6, masq, fullcone, forward in itertools.product(('dhcp', 'pppoe', 'static', 'none'), (True, False), (True, False), (True, False), (True, False)):
            a = answers(); a['network']['wan'] = {'proto': proto}; a['network']['ipv6'] = ipv6
            a['firewall'] = dict(masq=masq, fullcone=fullcone, lan_to_wan=forward)
            if proto == 'pppoe': a['network']['wan'].update(username="user'name", password="p'a ss")
            if proto == 'static': a['network']['wan'].update(ipaddr='10.0.2.20', netmask='255.255.255.0', gateway='10.0.2.2', dns=['1.1.1.1'])
            core.validate_answers(a)
            batch = core.network_batch(a, 'fd00:1234:5678::/48')
            self.assertEqual('network.wan6=' in batch, ipv6 and proto in ('dhcp', 'static'))
            with tempfile.TemporaryDirectory() as tmp:
                config = Path(tmp); (config / 'network').touch()
                (config / 'firewall').write_text("config defaults\n option input 'REJECT'\nconfig zone\n option name 'lan'\nconfig zone\n option name 'wan'\nconfig forwarding\n option src 'lan'\n option dest 'wan'\n"); shutil.copyfile(dhcp, config / 'dhcp')
                def run(*args, input=None):
                    return subprocess.run([str(uci), '-c', tmp, *args], input=input, text=True, capture_output=True, check=True).stdout
                run('batch', input=batch)
                policy = core.policy_batch(a, run('-X', 'show', 'firewall'))
                run('batch', input=policy)
                network = run('show', 'network'); firewall = run('show', 'firewall')
                self.assertIn("network.lan.ipaddr='192.168.1.1'", network)
                self.assertIn(".masq='" + str(int(masq)) + "'", firewall)
                self.assertIn(".fullcone='" + str(2 if masq and fullcone else 0) + "'", firewall)
                self.assertEqual(".src='lan'" in firewall, forward)
                if proto == 'pppoe': self.assertEqual(run('get', 'network.wan.password').strip(), "p'a ss")

    def test_ipv6_policy_survives_odhcpd_firstboot(self):
        uci = Path(os.environ.get('INSTALLER_TEST_UCI', '/usr/sbin/uci'))
        defaults = (ROOT / 'package/network/services/odhcpd/files/odhcpd.defaults').read_text()
        for ipv6, dhcp in itertools.product((False, True), repeat=2):
            with tempfile.TemporaryDirectory() as tmp:
                config = Path(tmp)
                shutil.copyfile(ROOT / 'package/network/services/dnsmasq/files/dhcp.conf', config / 'dhcp')
                (config / 'network').touch()
                (config / 'firewall').write_text("config defaults\nconfig zone\n option name 'wan'\n")
                def run(*args, input=None):
                    return subprocess.run([str(uci), '-c', tmp, *args], input=input, text=True, capture_output=True, check=True).stdout
                a = answers(); a['network']['ipv6'] = ipv6; a['network']['lan']['dhcp'] = dhcp
                run('batch', input=core.network_batch(a))
                run('batch', input=core.policy_batch(a, run('-X', 'show', 'firewall')))
                # Execute the real firstboot script with a static board and an isolated UCI directory.
                body = defaults.replace('. /usr/share/libubox/jshn.sh', '').replace('/etc/config/dhcp', str(config / 'dhcp'))
                prefix = 'uci() { ' + shlex.quote(str(uci)) + ' -c ' + shlex.quote(tmp) + ' "$@"; }\n'
                prefix += 'json_load() { :; }; json_select() { :; }; json_get_vars() { protocol=static; };\n'
                subprocess.run(['/bin/sh', '-c', prefix + 'firstboot() {\n' + body + '\n}\nfirstboot'], check=True, capture_output=True)
                expected = 'server' if ipv6 else 'disabled'
                self.assertEqual(run('get', 'dhcp.lan.ra').strip(), expected)
                self.assertEqual(run('get', 'dhcp.lan.dhcpv6').strip(), expected)
                self.assertEqual(run('get', 'dhcp.lan.ignore').strip(), str(int(not dhcp)))
                self.assertEqual(run('get', 'dhcp.odhcpd.leasedir').strip(), '/tmp/odhcpd/leases')
                dhcp_show = run('show', 'dhcp')
                self.assertNotIn('dhcp.odhcpd.leasefile=', dhcp_show)
                self.assertNotIn('dhcp.odhcpd.leasetrigger=', dhcp_show)
                self.assertEqual(run('get', 'dhcp.odhcpd.maindhcp').strip(), '0')


if __name__ == '__main__':
    if 'INSTALLER_TEST_UCI' not in os.environ:
        in_native('uci', inputs=('package/custom/openwrt-installer', 'package/network/services'))
    unittest.main()
