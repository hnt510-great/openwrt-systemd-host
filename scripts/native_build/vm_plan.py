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


def select(suites, packages, has_iso):
    names = {s.strip() for item in suites for s in item.split(',')} or {'all'}
    unknown = names - GROUPS.keys() - {'all'}
    if unknown:
        raise ValueError('Unknown VM suite. Choose all, ' + ', '.join(GROUPS))
    chosen = {case for group, cases in GROUPS.items() if group in names or 'all' in names for case in cases}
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
