"""Shared installer answers and the production planner."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
INSTALLER_DIR = ROOT / 'package/custom/openwrt-installer/files'
sys.path.insert(0, str(INSTALLER_DIR))
import core

HASH = '$6$salt$' + 'a' * 86


def answers():
    return {'disk': '/dev/nvme0n1', 'partitions': core.guided(730 * core.MIB),
            'network': {'wan_port': 'eth1', 'lan_ports': ['eth0', 'eth2'],
                        'lan': {'ipaddr': '192.168.1.1', 'netmask': '255.255.255.0', 'dhcp': True, 'start': 100, 'limit': 150},
                        'wan': {'proto': 'dhcp'}, 'ipv6': True},
            'firewall': {'masq': True, 'fullcone': False, 'lan_to_wan': True},
            'accounts': {'root_password_hash': HASH, 'user': {'name': 'alice', 'password_hash': HASH, 'gnome_autostart': True}}}
