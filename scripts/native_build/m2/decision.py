"""Compare a saved M2 manifest with the effective Make recipes."""

import json
import re

from native_build.inputs import differences, digest


def make_sections(text):
    # Only top-level variables delimit sections. Preserve recipe indentation.
    sections = {}
    name = 'header'
    for line in text.split('\n'):
        if re.match(r'^(?:[A-Z][A-Z_0-9]*|Build/\w+|Download/\w+)=', line):
            name, line = line.split('=', 1)
        sections.setdefault(name, []).append(line)
    return {key: '\n'.join(lines) for key, lines in sections.items()}


def details(inputs):
    result = json.loads(json.dumps(inputs['packages']))
    for fields in result.values():
        fields['make'] = make_sections(fields['make'])
        fields['rules'] = dict(fields['rules'])
    if 'bootstrap' in inputs:
        result['bootstrap'] = json.loads(json.dumps(inputs['bootstrap']))
    return result


def decide(path, current, verify=None):
    result = dict(decision='rebuild', previous=None, current=current['sha256'],
                  changes=[], verification=['build_inputs'])

    def report(reason):
        return dict(result, reason=reason)

    if not path.exists():
        return report('missing manifest' if path.parent.exists() and any(path.parent.iterdir())
                      else 'first build')
    try:
        manifest = json.loads(path.read_text())
        if not isinstance(manifest, dict):
            return report('invalid manifest')
        old = manifest.get('build_inputs')
        if not isinstance(old, dict):
            return report('missing build inputs')
        result['previous'] = old.get('sha256')
        schema = 2 if old.get('bootstrap', {}).get('frozen_packages') == 'root' else 1
        if manifest.get('schema_version') != schema or old.get('schema') != current.get('schema'):
            return report('input format changed')
        if not result['previous']:
            return report('missing input digest')
        if digest({k: old[k] for k in ('schema', 'packages', 'bootstrap')}
                  if 'schema' in old else old['packages']) != result['previous']:
            return report('invalid input digest')
        if result['previous'] != result['current']:
            result['changes'] = list(differences(details(old), details(current)))
            return report('build inputs changed')
    except (ValueError, TypeError, KeyError, AttributeError):
        return report('invalid manifest')
    if verify:
        result['verification'].append('M2 root and APK signatures')
        errors = verify()
        if errors:
            result['errors'] = errors
            return report('M2 verification failed')
    result['decision'] = 'reuse' if verify else 'inputs match'
    return report('unchanged inputs')


def explain(result):
    print(f"M2: {result['decision']} ({result['reason']}, "
          f"{str(result['previous'] or 'missing')[:16]} -> {result['current'][:16]})", flush=True)
    for change in result['changes']:
        print(f"  {change['change']} {' / '.join(change['path'])}", flush=True)
    for error in result.get('errors', []):
        print(f'  {error}', flush=True)
