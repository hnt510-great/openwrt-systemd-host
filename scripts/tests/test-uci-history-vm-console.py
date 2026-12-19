#!/usr/bin/env python3
"""Regress stale prompts and repeated askfirst activation after a guest reboot."""
import hashlib
import importlib.util
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

SOURCE = Path(__file__).with_name('test-uci-history-vm.py')
SPEC = importlib.util.spec_from_file_location('history_vm', SOURCE)
VM = importlib.util.module_from_spec(SPEC)
with patch.object(sys, 'dont_write_bytecode', True):
    SPEC.loader.exec_module(VM)


class Socket:
    def __init__(self, chunks):
        self.chunks = list(chunks)
        self.sent = []
        self.reads = 0

    def recv(self, size):
        self.reads += 1
        return self.chunks.pop(0)

    def sendall(self, data):
        self.sent.append(data)


class Guest:
    def __init__(self, chunks):
        self.socket = Socket(chunks)

    def alive(self):
        pass


class ConsoleTest(unittest.TestCase):
    def test_reset_ignores_old_shell_and_activates_new_console_once(self):
        guest = Guest([b'root@stale:~# Linux ver', b'sion 7.3.9', b'Please press Enter',
                       b'Please press Enter', b'root@OpenWrt-failsafe:/# '])
        guest.prepare_console = Mock()
        guest.run = Mock()
        VM.NET.Guest._wait_prompt(guest, float('inf'), wait_ubus=False, reboot=True)
        self.assertEqual(guest.socket.reads, 5)
        self.assertEqual(guest.socket.sent, [b'\n'])
        guest.prepare_console.assert_called_once_with()
        guest.run.assert_called_once()

    def test_split_exit_status_needs_no_prompt(self):
        digest = hashlib.sha256(b'').hexdigest().encode()
        guest = Guest([b'root@stale:~# \nEND_old:0\nHASH_a:' + digest + b'\r\n\nEND_a:1', b'27\r', b'\n'])
        guest.name = 'test'
        guest.send_wire = Mock()
        with tempfile.TemporaryDirectory() as tmp, patch.object(VM.NET.secrets, 'token_hex', return_value='a'):
            guest.work = Path(tmp)
            self.assertEqual(VM.NET.Guest.run(guest, 'exit 127', check=False), (127, ''))
        self.assertEqual(guest.socket.reads, 3)

    def test_corrupt_frame_rereads_output_without_reexecuting_command(self):
        digest = hashlib.sha256(b'ok').hexdigest().encode()
        frame = b'\nDATA_a:b2s=\nHASH_a:' + digest + b'\n\nEND_a:7\n'
        guest = Guest([frame.replace(b'b2s=', b'b2s=[   1.0] interleaved'), frame])
        guest.name = 'test'
        sent = []
        guest.send_wire = sent.append
        with tempfile.TemporaryDirectory() as tmp, patch.object(VM.NET.secrets, 'token_hex', return_value='a'):
            guest.work = Path(tmp)
            self.assertEqual(VM.NET.Guest.run(guest, 'false', check=False), (7, 'ok'))
        self.assertEqual(sum('/bin/sh -e' in chunk for chunk in sent), 1)
        self.assertEqual(sum('HASH_a:' in chunk for chunk in sent), 2)

    def test_old_prompt_cannot_complete_reboot(self):
        guest = Guest([b'root@old:~# ', b'boot log', b'Please press Enter',
                       b'initializing', b'root@new:~# '])
        VM.wait_reboot_console(guest)
        self.assertEqual(guest.socket.reads, 5)
        self.assertEqual(guest.socket.sent, [b'\n'])

    def test_only_one_activation_enter(self):
        guest = Guest([b'Please press Enter', b'Please press Enter',
                       b'systemd startup', b'root@new:~# '])
        VM.wait_reboot_console(guest)
        self.assertEqual(guest.socket.reads, 4)
        self.assertEqual(guest.socket.sent, [b'\n'])


if __name__ == '__main__':
    unittest.main()
