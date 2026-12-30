# SPDX-License-Identifier: GPL-2.0-only
"""Initialize the packaged SearXNG settings before dropping privileges."""

import fcntl
import grp
import os
from pathlib import Path
import re
import secrets
import stat
import tempfile


SETTINGS = Path("/etc/searxng/settings.yml")
DEFAULT_KEY = re.compile(
    rb'(?m)^([ \t]+secret_key:[ \t]*)"ultrasecretkey"([ \t]*(?:#.*)?\r?)$'
)


def initialize():
    group = grp.getgrnam("searxng").gr_gid
    # Serialize first starts across the atomic replacement of the conffile.
    directory = os.open(SETTINGS.parent, os.O_RDONLY | os.O_DIRECTORY)
    try:
        fcntl.flock(directory, fcntl.LOCK_EX)
        fd = os.open(SETTINGS, os.O_RDONLY | os.O_NOFOLLOW)
        with os.fdopen(fd, "rb") as current:
            info = os.fstat(fd)
            if not stat.S_ISREG(info.st_mode):
                raise ValueError("Expected a regular SearXNG settings file")
            data = current.read()
            key = DEFAULT_KEY.search(data)
            if key is None:
                # Preserve user-supplied settings and previously generated keys.
                if (info.st_uid, info.st_gid) != (0, group):
                    os.fchown(fd, 0, group)
                if stat.S_IMODE(info.st_mode) != 0o640:
                    os.fchmod(fd, 0o640)
                return

        with tempfile.NamedTemporaryFile(dir=SETTINGS.parent, delete=False) as output:
            temporary = Path(output.name)
            try:
                output.write(data[:key.end(1)])
                output.write(b'"' + secrets.token_hex(32).encode("ascii") + b'"')
                output.write(data[key.start(2):])
                output.flush()
                os.fchown(output.fileno(), 0, group)
                os.fchmod(output.fileno(), 0o640)
                os.fsync(output.fileno())
                os.replace(temporary, SETTINGS)
                os.fsync(directory)
            finally:
                temporary.unlink(missing_ok=True)
    finally:
        os.close(directory)


if __name__ == "__main__":
    initialize()
