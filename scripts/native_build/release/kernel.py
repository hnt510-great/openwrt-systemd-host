"""Read-only native kernel preflight and release generation allocation."""

from functools import partial
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile

from native_build.hashing import sha256_file
from native_build.inputs import differences, digest
from native_build.kernel import evidence, profile, tools
from native_build.kernel.decision import choose_sequence, input_series, manifest_series, reuse_action, same_inputs
from native_build.kernel.history import GenerationConflict, manifest_at, published_history, reserved_sequences
from native_build.kernel.inputs import cached_inputs, kernel_build_inputs, manifest_inputs, original_inputs
from native_build.kernel.phase import normalize_phase
from native_build.kernel.verification import verify_assets

ERRORS = (OSError, ValueError, KeyError, TypeError, AttributeError, RuntimeError,
          StopIteration, subprocess.CalledProcessError)
FIELDS = ('schema_version', 'sequence', 'kernel_release', 'kernel_inputs_version',
          'kernel_inputs_sha256', 'linux_inputs_sha256', 'packaging_inputs_sha256',
          'support_inputs_sha256', 'bzimage_sha256')
SEQUENCE = re.compile(r'^CONFIG_OPENWRT_KERNEL_SEQUENCE=([1-9][0-9]{0,5})$', re.M)


def normalize(tree, paths, scratch, local, source=None):
    source = source or paths.config
    scan = paths.work / 'tmp'
    output = scratch / 'effective.config'
    subprocess.run([tree / 'scripts/config/conf', '-s', '--fatalrecursive', '--defconfig=' + str(source),
                    tree / 'Config.in'], cwd=tree, check=True, stdout=subprocess.DEVNULL,
                   env={**os.environ, 'KCONFIG_CONFIG': str(output), 'OPENWRT_KCONFIG_TMP_DIR': str(scan)})
    output.write_text(profile.project(output.read_text(), local))
    return output


def compare(manifest, cached, inputs):
    fields = manifest_inputs(inputs)
    categories, changes = [], []
    if manifest.get('schema_version') != inputs['schema']:
        categories.append('layout')
    if manifest.get('kernel_inputs_version') != fields['kernel_inputs_version']:
        categories.append('format')
    if categories:
        # Compare only equivalent data across formats, never the shape of the JSON.
        if cached is not None and 'layout' not in categories:
            current = inputs.get('linux', inputs)
            for key in ('files', 'tools'):
                before, after = cached.get(key) or {}, current.get(key) or {}
                if key == 'tools' and inputs['schema'] == 3:
                    after = {**after, 'host': inputs['support']['host']}
                if key == 'files':
                    after = {**after, **inputs.get('packaging', {}).get('files', {})}
                    shared = before.keys() & after.keys()
                    before, after = ({k: side[k] for k in shared} for side in (before, after))
                changes.extend(differences(before, after, (key,)))
    else:
        for scope in ('linux', 'packaging', 'support') if inputs['schema'] == 3 else ('kernel',):
            key = scope + '_inputs_sha256'
            if manifest.get(key) != fields[key]:
                categories.append(scope)
        if cached is not None:
            changes.extend(differences(cached, inputs))
    return dict(inputs_match=same_inputs(manifest, inputs['schema'], fields), categories=categories,
                changes=changes, history_details='verified' if cached is not None else 'unavailable')


def evaluate(tree, data, paths, scratch, config_path, report, *, scan_ready=True):
    public = data['destination'] / 'public'
    original = sha256_file(paths.kernel) if paths.kernel.is_file() else None
    cache = paths.kernel_dir / 'cache/inputs.json'
    records = {}
    for label, path in (('local', paths.kernel), ('published', public / 'active/kernel-manifest.json')):
        try:
            record = records[label] = manifest_at(path)
        except GenerationConflict as error:
            report['blockers'].append(str(error))
            continue
        if record:
            report[label] = {key: record[key] for key in FIELDS if key in record}
            report['comparisons'][label] = dict(history_details=(
                'verified' if cached_inputs(cache, record) is not None else 'unavailable'))
    if report['blockers']:
        return
    local, active = records['local'], records['published']
    if local and not any(str(p) in report['missing_inputs'] for p in (paths.apk, paths.keys / 'public-key.pem')):
        try:
            verify_assets(tree, paths.kernel, paths.keys / 'public-key.pem', paths.apk)
            if not local.get('kernel_inputs_sha256') or not local.get('asset_dir'):
                raise ValueError('Development groups cannot be release candidates')
            report['assets_verified'] = True
        except ERRORS as error:
            report['blockers'].append(f'Local kernel verification failed: {error}')
    if not scan_ready:
        return
    raw = paths.config.read_text()
    matches = SEQUENCE.findall(raw)
    if len(matches) != 1:
        raise GenerationConflict('Native rolling builds require one CONFIG_OPENWRT_KERNEL_SEQUENCE')
    floor = int(matches[0])
    report['sequence_floor'] = floor
    if local and (local.get('schema_version') == 3) != profile.amd64_enabled(paths.config):
        raise GenerationConflict('Local kernel layout conflicts with CONFIG_NATIVE_AMD64_KERNEL in the input')
    config = config_path or normalize(tree, paths, scratch, local)
    profile.validate_config(config)
    modern = profile.amd64_enabled(config)
    report.update(schema_version=3 if modern else 2, config_sha256=sha256_file(config),
                  requested_tools=tools.requested_tools(config))
    if modern != profile.amd64_enabled(paths.config):
        raise GenerationConflict('Kernel layout differs from the selected input configuration')
    phase = scratch / 'phase.config'
    selection = normalize_phase(tree, config, paths.work / 'tmp/.packageinfo', phase)
    if not {'grub2', 'grub2-efi'} <= selection.keys():
        raise GenerationConflict('Missing GRUB PC or EFI selection')
    report['selected_packages'] = len(selection)
    if report['missing_inputs']:
        return
    evidence.verify_roots(tree, paths, config, scratch, report)
    record = evidence.verify_overlay(tree, paths, config, scratch)
    previous = cached_inputs(cache, local) if local else None
    package_input = partial(tools.package_input, paths, public)
    inputs = kernel_build_inputs(tree, phase, selection, record, previous=previous, package_input=package_input)
    fields = manifest_inputs(inputs)
    report.update(fields, tools_sha256=digest(record), tool_count=len(record['packages']))
    candidates = {}
    for label, item in records.items():
        if item:
            cached = cached_inputs(cache, item)
            view = original_inputs(inputs, item, record, package_input, cached)
            candidates[label] = manifest_inputs(view)
            comparison = report['comparisons'][label] = compare(item, cached, view)
            if modern and comparison['inputs_match']:
                old = item.get('kbuild_tools', {}).get('packages', {})
                comparison['equivalent_tool_packages'] = sorted(
                    name for name in old.keys() & record['packages'].keys() if old[name] != record['packages'][name])
    report['inputs_reusable'] = any(
        item and item['sequence'] >= floor and report['comparisons'][label]['inputs_match']
        for label, item in records.items())
    if report['blockers']:
        return
    series = input_series(inputs)
    history = published_history(public, active, series=series)
    reserved = reserved_sequences(paths.work, paths.kernel, series=series)
    if series:
        report['kernel_series'] = inputs['linux']['series']
    if manifest_series(active) > series:
        raise GenerationConflict('Kernel series is older than the active release')
    if manifest_series(active) != series:
        active = {}
    if manifest_series(local) != series:
        local = {}
    schema = inputs['schema']
    try:
        sequence, reason = choose_sequence(floor, schema, candidates.get('local', fields), active, history, local,
                                           reserved, active_fields=candidates.get('published', fields))
    except ValueError as error:
        raise GenerationConflict(str(error)) from error
    report.update(planned_sequence=sequence, reason=reason,
                  published_sequences=sorted(history), reserved_sequences=sorted(reserved))
    if sequence in history and (not local or local['sequence'] != sequence):
        report['blockers'].append('Restore the signed originals for the selected generation or raise the floor')
        return
    if local and sequence == local['sequence']:
        fields = candidates['local']
        report.update(fields)
    action = reuse_action(local, sequence, schema, fields)
    if (original != (sha256_file(paths.kernel) if paths.kernel.is_file() else None)
            or manifest_at(public / 'active/kernel-manifest.json') != records['published']
            or paths.kernel.with_name(paths.kernel.name + '.pending').exists()
            or raw != paths.config.read_text()):
        raise GenerationConflict('Configuration or kernel manifest changed during planning')
    report.update(decision=action, inputs_reusable=action != 'build', direct_reuse=action == 'reuse')
    # Keep all original kmod selections for Make's second Kconfig pass. A projected
    # config would lose firmware dependencies and the headers request on that pass.
    result = scratch / 'native-release.config'
    result.write_text(SEQUENCE.sub(f'CONFIG_OPENWRT_KERNEL_SEQUENCE={sequence}', raw))
    plan = dict(sequence=sequence, schema_version=schema, inputs=fields, tools_sha256=digest(record),
                action=action, original=original, public=str(public))
    (scratch / 'kernel-plan.json').write_text(json.dumps(plan, sort_keys=True))
    return result


def report_for(paths):
    return dict(local=None, published=None, planned_sequence=None, decision='unknown',
                assets_verified=False, inputs_reusable=None, direct_reuse=False, comparisons={}, actions=[], blockers=[],
                missing_inputs=[str(p) for p in evidence.prerequisites(paths) if not p.is_file()])


def plan_kernel(tree, data, paths, temporary, *, config_path=None):
    report = report_for(paths)
    result = evaluate(tree, data, paths, temporary, config_path, report)
    if not result:
        raise RuntimeError(', '.join(report['blockers'] + report['missing_inputs']))
    return result


def explain(tree, data, paths):
    report = report_for(paths)
    scan = paths.work / 'tmp'
    required = [paths.config, tree / 'scripts/config/conf', tree / 'Config.in',
                *(scan / name for name in ('.packageinfo', '.config-package.in',
                                           '.config-target.in', '.config-feeds.in'))]
    missing = [str(path) for path in required if not path.is_file()]
    report['missing_inputs'].extend(missing)
    try:
        with tempfile.TemporaryDirectory(prefix='native-kernel-plan-') as tmp:
            evaluate(tree, data, paths, Path(tmp), None, report, scan_ready=not missing)
    except GenerationConflict as error:
        report['blockers'].append(str(error))
    except ERRORS as error:
        report['missing_inputs'].append(str(error))
    if report['blockers']:
        report.update(decision='blocked', direct_reuse=False)
        report.setdefault('reason', report['blockers'][0])
        report['actions'].append('Resolve the reported conflict or restore the verified originals before building')
    if report['missing_inputs']:
        report['direct_reuse'] = False
        report.setdefault('reason', 'Current input evidence is incomplete')
        report['actions'].append('Run make kernel-tools with the selected paths and configuration, then repeat preflight')
    if not report['blockers'] and not report['missing_inputs']:
        report['actions'].append('python3 scripts/build-and-publish.py build-only native-kernel')
    return report
