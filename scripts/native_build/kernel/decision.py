"""Pure generation and original-asset decisions shared by release and kernel builds."""


def same_inputs(manifest, schema, fields):
    return (manifest.get('schema_version') == schema
            and type(manifest.get('kernel_inputs_version')) is int
            and manifest['kernel_inputs_version'] == fields['kernel_inputs_version']
            and manifest.get('kernel_inputs_sha256') == fields['kernel_inputs_sha256'])


def same_originals(left, right):
    return all(left.get(key) == right.get(key) for key in (
        'sequence', 'kernel_release', 'kernel_version', 'kernel_inputs_version',
        'kernel_inputs_sha256', 'bzimage_sha256', 'config_sha256', 'index_sha256', 'packages',
        'public_key_sha256',
    ))


def reuse_action(local, sequence, schema, fields):
    """Only pass a verified local batch here. Never re-sign its allocated identity."""
    if not local or local['sequence'] < sequence:
        return 'build'
    if local['sequence'] != sequence or not same_inputs(local, schema, fields):
        raise ValueError('Kernel identity already allocated. Select a new sequence with the release coordinator')
    if schema == 3 and local.get('support_inputs_sha256') != fields['support_inputs_sha256']:
        return 'support'
    return 'reuse'


def choose_sequence(floor, schema, fields, active, history, local, reserved):
    """The configured sequence is a floor, not a request to overwrite a signed batch."""
    taken = set(reserved) | set(history)
    minimum = max(floor, active.get('sequence', 0))
    if local:
        candidate = local['sequence']
        taken.add(candidate)
        published = history.get(candidate)
        if published and not same_originals(local, published):
            raise ValueError(f'Local and published kernel originals conflict at sequence {candidate}')
        if candidate >= minimum and candidate not in reserved and same_inputs(local, schema, fields):
            return candidate, 'published inputs match' if published else 'retry verified local candidate'
    if (same_inputs(active, schema, fields) and active['sequence'] >= minimum
            and active['sequence'] not in reserved):
        return active['sequence'], 'published inputs match, restore signed originals'
    sequence = max(minimum, max(taken, default=0) + 1)
    if sequence > 999999:
        raise ValueError('No kernel generation remains available')
    if minimum > max(taken, default=0):
        reason = 'configured sequence floor'
    elif (local or active).get('kernel_inputs_version') != fields['kernel_inputs_version']:
        reason = 'kernel input format changed'
    else:
        reason = 'kernel inputs changed or identity reserved'
    return sequence, reason


def check_plan(plan, sequence, schema, fields, tools_digest, action):
    expected = dict(sequence=sequence, schema_version=schema, inputs=fields, tools_sha256=tools_digest, action=action)
    if not isinstance(plan, dict) or any(plan.get(key) != value for key, value in expected.items()):
        raise RuntimeError('Effective kernel sequence, inputs, tools or original assets differ from plan')
