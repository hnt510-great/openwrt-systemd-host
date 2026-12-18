"""VM catalog and validation shared by the installed gate and the candidate runner."""
import json
import os
import re
import stat

GROUPS = {
    'smoke': ('network-smoke',),
    'network': ('pppoe', 'daed', 'daed-client'),
    'systemd': ('services',),
    'virtualization': ('virtualization',),
    'desktop': ('plasma', 'kde-iso', 'gnome'),
    'upgrade': ('apk', 'kernel', 'uci-history'),
    'installer': ('iso', 'components'),
}
REQUIRES = {
    'pppoe': 'ppp-mod-pppoe', 'daed': 'daed', 'daed-client': 'daed',
    'virtualization': 'qemu-x86_64-softmmu', 'plasma': 'plasma-workspace',
    'kde-iso': 'plasma-workspace', 'gnome': 'gnome-shell', 'apk': 'apk-transaction-guard',
    'kernel': 'openwrt-kernel-upgrade', 'uci-history': 'uci-history',
}
ISO_CASES = {'gnome', 'kde-iso', 'iso', 'components'}
CASES = {case for cases in GROUPS.values() for case in cases}
MAX_BYTES = 65536
PASTA = 'pasta-forward-guest.py'
KBUILD = 'test-native-kernel-guest.sh'
SERVICE_CHECKS = (KBUILD, 'systemd-guest-smoke.sh', 'boot-readiness-guest.py', 'libvirt-guest-smoke.sh',
                  'test-libvirt-secondary-drivers.py', 'virt-manager-smoke.sh',
                  'virtio-spice-smoke.py', 'desktop-kernel-smoke.py')
INSTALLATIONS = {
    'iso': ('a', 'b', 'c'),
    'gnome': ('full_desktop',),
    'components': ('base_only', 'gnome_core', 'full_desktop', 'headless_virt_containers'),
}
# Each label identifies an independent network exercise in a driver. Even
# drivers sharing media must supply the evidence for their own installation.
NETWORK_LINKS = {
    'network-smoke': ('lan', 'wan'),
    PASTA: ('pasta',),
    **{probe: (probe,) for probe in SERVICE_CHECKS},
    'pppoe': ('lan', 'ac'),
    'daed': ('lan', 'wan', 'reboot-lan', 'reboot-wan'),
    'daed-client': ('lan', 'wan'),
    'apk': ('apk-recovery',),
    'kernel': ('alternate-kernel', 'rollback'),
    'uci-history': ('lan', 'reboot-lan', 'restored-lan'),
    'plasma': ('rdp', 'rdp-reconnect', 'luci'),
    'kde-iso': ('luci', 'rdp', 'sunshine'),
    **{case: tuple(link for name in installs for link in (name, name + '-wan'))
       for case, installs in INSTALLATIONS.items()},
}


def check_network_links(name, links):
    """Reject a passing network result without two live kernels exchanging traffic."""
    if name not in NETWORK_LINKS:
        raise ValueError(f'No VM network policy for {name}')
    for label in NETWORK_LINKS[name]:
        missing = f'Missing two-VM traffic evidence for {name}/{label}'
        pair = links.get(label) if isinstance(links, dict) else None
        if not isinstance(pair, list) or len(pair) != 2:
            raise ValueError(missing)
        for end in pair:
            if (not isinstance(end, dict) or end.keys() != {'boot_id', 'rx', 'tx'}
                    or not isinstance(end['boot_id'], str)
                    or not re.fullmatch('[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}', end['boot_id'])
                    or any(type(end[key]) is not int or end[key] <= 0 for key in ('rx', 'tx'))):
                raise ValueError(missing)
        if pair[0]['boot_id'] == pair[1]['boot_id']:
            raise ValueError(missing)

    def boots(label):
        return tuple(end['boot_id'] for end in links[label])

    # Both sides of a routed test must share exactly one router. Do not
    # accept one peer used for both ends or a reboot between observations.
    routes = [(case, case + '-wan') for case in INSTALLATIONS.get(name, ())]
    if 'lan' in NETWORK_LINKS[name] and name != 'uci-history':
        routes.append(('lan', 'ac' if name == 'pppoe' else 'wan'))
    if name == 'daed':
        routes.append(('reboot-lan', 'reboot-wan'))
    for lan, wan in routes:
        router, client = boots(lan)
        gateway, server = boots(wan)
        if router != gateway or client == server:
            raise ValueError(f'Expected distinct LAN and WAN peers on the same router for {name}/{lan}')
    if name in ('plasma', 'kde-iso') and len({boots(label) for label in NETWORK_LINKS[name]}) != 1:
        raise ValueError(f'Desktop VM pair changed during {name}')
    phases = {'daed': ('lan', 'reboot-lan'), 'kernel': ('alternate-kernel', 'rollback'),
              'uci-history': ('lan', 'reboot-lan', 'restored-lan'), **INSTALLATIONS}.get(name, ())
    if len({boots(label)[0] for label in phases}) != len(phases):
        raise ValueError(f'Expected fresh VM boots for each stage of {name}')


def check_shared_peer(name, links, smoke):
    """Bind every shared guest probe to the LAN pair that passed network-smoke."""
    if name == PASTA or name in SERVICE_CHECKS:
        pair = links[NETWORK_LINKS[name][0]]
        if not smoke or [end['boot_id'] for end in pair] != [end['boot_id'] for end in smoke['lan']]:
            raise ValueError(f'Expected network-smoke LAN pair for {name}')


def check_pasta(transfers, links):
    """A tiny successful request does not exercise pasta's queue accounting."""
    if not isinstance(transfers, list) or len(transfers) != 3:
        raise ValueError('Missing rootless pasta transfers')
    for row in transfers:
        if (not isinstance(row, dict) or row.keys() != {'bytes', 'mss', 'lan_mtu', 'tap_mtu', 'seconds'}
                or any(type(row[k]) is not int for k in ('bytes', 'mss', 'lan_mtu', 'tap_mtu'))
                or row['bytes'] != 32 << 20 or not 0 < row['mss'] <= row['lan_mtu'] - 40
                or not row['lan_mtu'] < row['tap_mtu'] <= 65535
                or type(row['seconds']) not in (float, int) or not 0 <= row['seconds'] <= 150):
            raise ValueError('Invalid rootless pasta transfer or segment size')
    server, client = links['pasta']
    if min(server['tx'], client['rx']) < sum(row['bytes'] for row in transfers):
        raise ValueError('Insufficient traffic across the pasta LAN link')


def select(suites, packages, has_iso):
    names = {s.strip() for item in suites for s in item.split(',')} or {'all'}
    unknown = names - GROUPS.keys() - {'all'}
    if unknown:
        raise ValueError('Unknown VM suite. Choose all, ' + ', '.join(GROUPS))
    chosen = {case for group, cases in GROUPS.items() if group in names or 'all' in names for case in cases}
    if 'network' in names:
        chosen.add('network-smoke')
    if 'components' in chosen:
        chosen.discard('gnome')  # full_desktop already boots GNOME
    return availability(chosen, packages, has_iso)


def availability(chosen, packages, has_iso):
    plan = {}
    for cases in GROUPS.values():
        for name in cases:
            if name not in chosen:
                continue
            reason = ''
            if name in ISO_CASES and not has_iso:
                reason = 'Profile does not produce an installer ISO'
            elif name in REQUIRES and REQUIRES[name] not in packages:
                reason = f'{REQUIRES[name]} not installed in this image'
            plan[name] = reason
    return plan


def guest_checks(plan, packages):
    checks = []
    if plan.get('network-smoke') == '' and {'passt', 'openwrt-podman-rootless'} <= set(packages):
        checks.append(PASTA)
    if plan.get('network-smoke') == '' and {'gcc', 'binutils', 'make', 'linux-headers-amd64', 'kmod'} <= set(packages):
        checks.append(KBUILD)
    if plan.get('services') == '':
        checks.append('systemd-guest-smoke.sh')
        if 'systemd-hostnamed' in packages:
            checks.append('boot-readiness-guest.py')
    if plan.get('virtualization') == '':
        checks.append('libvirt-guest-smoke.sh')
        if 'python3-libvirt' in packages:
            checks.append('test-libvirt-secondary-drivers.py')
        if 'virt-manager' in packages:
            checks += ['virt-manager-smoke.sh', 'virtio-spice-smoke.py', 'desktop-kernel-smoke.py']
    return checks


def unique_fields(pairs):
    fields = dict(pairs)
    if len(fields) != len(pairs):
        raise ValueError('Duplicate VM plan field')
    return fields


def read_plan(path, *, archive=None):
    # A sidecar in incoming is developer-controlled. Never follow links into Jenkins.
    with open(path, 'rb', opener=lambda p, flags: os.open(p, flags | os.O_NOFOLLOW | os.O_NONBLOCK)) as stream:
        if not stat.S_ISREG(os.fstat(stream.fileno()).st_mode):
            raise ValueError('Expected a regular VM plan file')
        raw = stream.read(MAX_BYTES + 1)
    if len(raw) > MAX_BYTES:
        raise ValueError('VM plan exceeds 64 KiB')
    plan = json.loads(raw.decode('utf-8'), object_pairs_hook=unique_fields)
    validate(plan)
    if archive is not None:
        archive.write_bytes(raw)
    return plan


def validate(plan):
    common = {'schema', 'mode', 'manifest_sha256', 'baseline', 'risk', 'summary'}
    if not isinstance(plan, dict) or not common <= plan.keys():
        raise ValueError('Missing VM plan fields')
    if type(plan['schema']) is not int or plan['schema'] != 1 or plan['mode'] not in ('selected', 'all'):
        raise ValueError('Unknown VM plan schema or mode')
    if not all(isinstance(plan[key], str) and plan[key].strip() for key in common - {'schema'}):
        raise ValueError('Expected nonempty VM plan metadata')
    if (not re.fullmatch('[0-9a-f]{64}', plan['manifest_sha256'])
            or not re.fullmatch(r'releases/native-[a-zA-Z0-9_-]+', plan['baseline'])
            or plan['risk'] not in ('low', 'medium', 'high')):
        raise ValueError('Invalid VM plan digest, baseline or risk')
    if plan['mode'] == 'all':
        if plan.keys() != common:
            raise ValueError('Full VM plan accepts only common fields')
        return
    if plan.keys() != common | {'cases', 'reasons', 'excluded'}:
        raise ValueError('Invalid selected VM plan fields')
    cases = plan['cases']
    if (not isinstance(cases, list) or not cases or not all(isinstance(c, str) and c in CASES for c in cases)
            or len(set(cases)) != len(cases)):
        raise ValueError('Expected unique, known VM case names and at least one case')
    for key in ('reasons', 'excluded'):
        if not isinstance(plan[key], dict) or not all(isinstance(v, str) and v.strip() for v in plan[key].values()):
            raise ValueError('Invalid VM case explanations')
    if plan['reasons'].keys() != set(cases):
        raise ValueError('Explain every requested VM case')
    chosen = set(cases) | {'network-smoke'}
    for name in plan['excluded']:
        if name not in CASES | GROUPS.keys() or chosen.intersection(GROUPS.get(name, (name,))):
            raise ValueError('Unknown or selected VM case in exclusions')


def decide(plan, digest, baseline):
    """Return exact cases or None for all applicable tests, plus an audit reason."""
    if plan is None:
        return None, 'no plan'
    if plan['manifest_sha256'] != digest:
        return None, 'candidate digest changed'
    if plan['baseline'] != baseline:
        return None, 'active release changed'
    if plan['mode'] == 'all':
        return None, 'explicit all'
    return set(plan['cases']) | {'network-smoke'}, 'selected'


def required_cases(cases, packages, has_iso):
    # Explicit requests must run even when another driver normally covers the same case.
    result = availability(cases, packages, has_iso)
    for name, reason in result.items():
        if reason:
            raise ValueError(f'Required VM case {name} unavailable: {reason}')
    return result


def required_results(selection, packages):
    drivers = {name for name, reason in selection.items() if not reason} - {'services', 'virtualization'}
    return drivers | set(guest_checks(selection, packages))
