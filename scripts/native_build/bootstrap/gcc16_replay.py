"""Exercise both source preparation paths in clean directories without building GCC."""

import json
from pathlib import Path
import socket
import subprocess

from native_build.bootstrap import gcc16, seed
from native_build.bootstrap.gcc import Bootstrap
from native_build.hashing import sha256_file
from native_build.m2 import recipes


def replay(repo: Path, config: Path, out: Path):
    if {name for _, name in socket.if_nameindex()} - {'lo'}:
        raise RuntimeError('Run replay in a network namespace with unshare -Urn')
    spec = recipes.m2_1_spec()
    inputs = recipes.effective_build_inputs(repo, config)
    gcc = inputs['packages'][spec.target]
    if gcc['version'] != gcc16.VERSION:
        raise RuntimeError('Replay requires a GCC 16 fixture')
    out.mkdir(parents=True)
    (out / 'inputs.json').write_text(json.dumps(inputs, indent=2) + '\n')
    results = []
    for name in ('first', 'second'):
        work = out / name
        m1 = work / 'm1'
        builder = Bootstrap(repo, config, m1, 1)
        builder.unpack(spec)
        receipt = m1 / 'gcc16-source.json'
        if seed.check_gcc16_receipt(m1, config, builder.sources):
            raise RuntimeError('M1 receipt mismatch')
        stage = recipes.M2_FINAL_STAGE
        cmd = recipes.build_make_cmd(repo, m1, work, stage, spec, 1, config=config)
        subprocess.run([*cmd[:-2], 'prepare', 'V=s'], cwd=repo, check=True, env=seed._clean_make_env())
        directory = work / 'stages' / stage / 'build_dir'
        m2 = directory / f"gcc-{gcc['version']}.source.json"
        first = json.loads(receipt.read_text())
        second = json.loads(m2.read_text())
        applied = [(f"{p['file']} -p{p['strip']}", p['sha256']) for p in second['patches']]
        if (second['sources'] != gcc['sources'] or applied != gcc['patches']
                or first['tree_sha256'] != second['common_sha256']):
            raise RuntimeError('GCC preparation disagrees with the input query')
        results.append(dict(m1=sha256_file(receipt), m2=sha256_file(m2),
                            common_sha256=first['tree_sha256'], m2_sha256=second['tree_sha256']))
        print(name, results[-1], flush=True)
    if results[0] != results[1] or inputs != recipes.effective_build_inputs(repo, config):
        raise RuntimeError('GCC inputs or source trees changed during replay')
    summary = dict(config_sha256=sha256_file(config), inputs_sha256=inputs['sha256'], rounds=results)
    (out / 'replay.json').write_text(json.dumps(summary, indent=2) + '\n')
