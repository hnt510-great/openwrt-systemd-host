"""Terminal and log progress shared with the historical build workflow."""
import shutil
import sys
import time


class Progress:
    """Show workflow progress on stderr, keeping stdout available for JSON."""
    def __init__(self, enabled=True, stream=None):
        self.stream = stream if stream is not None else sys.stderr
        self.enabled = enabled
        self.terminal = self.stream.isatty()
        self.started = time.monotonic()
        self.updated = 0
        self.percent = 0
        self.phase = None

    def __enter__(self):
        return self

    def __exit__(self, *error):
        if self.enabled and self.terminal and self.phase is not None:
            print(file=self.stream, flush=True)

    def __call__(self, percent, phase, detail=''):
        if not self.enabled:
            return
        now = time.monotonic()
        changed = phase != self.phase
        self.percent = max(self.percent, min(100, int(percent)))
        if not changed and (not self.terminal or now - self.updated < 0.1):
            return
        self.phase = phase
        self.updated = now
        label = phase + (': ' + detail if detail else '')
        elapsed = f'{now - self.started:.1f}s'
        if self.terminal:
            filled = self.percent // 5
            bar = '#' * filled + '-' * (20 - filled)
            width = max(1, shutil.get_terminal_size().columns - 1)
            prefix, suffix = f'[{bar}] {self.percent:3d}% ', f' ({elapsed})'
            available = max(0, width - len(prefix) - len(suffix))
            if len(label) > available:
                label = label[:max(0, available - 3)] + '...'[:available]
            line = prefix + label + suffix
            print('\r\033[2K' + line[:width], end='', file=self.stream, flush=True)
        else:
            print(f'[{self.percent:3d}%] {label} ({elapsed})', file=self.stream, flush=True)
