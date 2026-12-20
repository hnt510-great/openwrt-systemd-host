#!/usr/bin/env python3
"""Regress stale prompts and repeated askfirst activation after a guest reboot."""
import hashlib
import importlib.util
from pathlib import Path
import subprocess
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
        self.name = 'test'
        self.socket = Socket(chunks)

    def alive(self):
        pass


class ConsoleTest(unittest.TestCase):
    def test_failed_init_handoff_is_terminal_after_new_kernel(self):
        fatal = b'init: systemd handoff failed; reboot and select OpenWrt failsafe'
        guest = Guest([fatal, b'Linux version 7.3.10', fatal[:14], fatal[14:]])
        with self.assertRaisesRegex(RuntimeError, 'systemd handoff failed'):
            VM.NET.Guest._wait_prompt(guest, float('inf'), reboot=True)
        self.assertEqual(guest.socket.reads, 4)
        self.assertEqual(guest.socket.sent, [])

    def test_management_failure_is_distinct_from_console_failure(self):
        guest = Guest([b'root@OpenWrt:~# '])
        guest.prepare_console = Mock()
        guest.run = Mock(side_effect=['', RuntimeError('command failed')])
        with self.assertRaises(VM.NET.UbusUnavailable):
            VM.NET.Guest._wait_prompt(guest, float('inf'))
        self.assertIn('ubus call system board', guest.run.call_args.args[0])

    def test_login_shell_can_discard_all_input_after_the_exec_line(self):
        guest = Guest([b'echoed READY_%s a\r\n', b'\r\nREA', b'DY_a\r\n'])
        sent = []
        guest.send_wire = sent.append
        with patch.object(VM.NET.secrets, 'token_hex', return_value='a'):
            VM.NET.Guest.prepare_console(guest)
        self.assertEqual(guest.socket.reads, 3)
        self.assertEqual(len(sent), 1)
        self.assertNotIn('READY_a', sent[0])
        # Simulate the login shell handing only its first line to the new sh.
        command = 'stty() { :; }; dmesg() { :; }; ' + sent[0].splitlines()[0]
        result = subprocess.check_output(['/bin/sh', '-c', command], input=b'echo next\n', timeout=5)
        self.assertEqual(result, b'\nREADY_a\nnext\n')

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
        guest.send_wire = Mock()
        with tempfile.TemporaryDirectory() as tmp, patch.object(VM.NET.secrets, 'token_hex', return_value='a'):
            guest.work = Path(tmp)
            self.assertEqual(VM.NET.Guest.run(guest, 'exit 127', check=False), (127, ''))
        self.assertEqual(guest.socket.reads, 3)

    def test_corrupt_frame_rereads_output_without_reexecuting_command(self):
        digest = hashlib.sha256(b'ok').hexdigest().encode()
        frame = b'\nDATA_a:b2s=\nHASH_a:' + digest + b'\n\nEND_a:7\n'
        guest = Guest([frame.replace(b'b2s=', b'b2s=[   1.0] interleaved'), frame])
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
