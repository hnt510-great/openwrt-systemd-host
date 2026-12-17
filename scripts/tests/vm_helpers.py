"""Host-only helpers shared by disposable VM drivers."""
import functools
import gzip
import http.server
import json
from pathlib import Path
import re
import shlex
import socket
import threading


def free_port():
    with socket.socket() as sock:
        sock.bind(('127.0.0.1', 0))
        return sock.getsockname()[1]


def start_http_server(docroot, port):
    handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(docroot))
    server = http.server.ThreadingHTTPServer(('127.0.0.1', port), handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server


def extract_base(image: Path, base: Path):
    opener = gzip.open if image.suffix == '.gz' else open
    with opener(image, 'rb') as source, base.open('wb') as target:
        zero = bytes(1024 * 1024)
        while chunk := source.read(1024 * 1024):
            if chunk == zero[:len(chunk)]:
                target.seek(len(chunk), 1)
            else:
                target.write(chunk)
        target.truncate()
    base.chmod(0o400)


def gql(router, query, variables=None, token=None):
    body = json.dumps({'query': query, 'variables': variables or {}})
    headers = '-H "Content-Type: application/json"'
    if token:
        headers += ' -H ' + shlex.quote('Authorization: Bearer ' + token)
    output = router.run('curl --noproxy "*" -fsS --max-time 30 ' + headers + ' --data ' +
                        shlex.quote(body) + ' http://127.0.0.1:2023/graphql', timeout=60)
    value = json.loads(output)
    if value.get('errors'):
        raise RuntimeError('GraphQL error: ' + output)
    return value['data']


def alternate_kernel(running, packages):
    """Choose a second release from the same kernel family as the running VM."""
    family = running.rsplit('-', 1)[-1]
    for package in packages.splitlines():
        match = re.fullmatch(r'linux-image-(\d+\.\d+\.\d+-\d+-(amd64|openwrt))', package.strip())
        if match and match[2] == family and match[1] != running:
            return match[1]
    raise ValueError(f'Upgrade fixture needs a second kernel generation for {running}')
