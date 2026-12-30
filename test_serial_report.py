import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import xen_boot
from serial_report import timeline


class SerialTests(unittest.TestCase):
    def test_wrap_and_replay(self):
        line = 'initcall fscrypt_init+0x0 [fscrypto] returned'
        lines = ['(d1) ' + line.rjust(80), '(d1)  0 after 5 usecs',
                 '(d1) Kernel panic', '(d1) Kernel panic', 'Linux version 4.4.36']
        self.assertEqual(list(timeline(lines)), ['L1  IVI  fscrypt_init 初始化返回 0',
                         'L3  IVI  内核崩溃', 'L5  Dom0/未标记  Linux 4.4.36'])

    def test_warning_is_not_failure(self):
        self.assertEqual(list(timeline(['(d1) fscrypto: module verification failed'])),
                         ['L1  IVI  fscrypto 模块签名警告'])

    def test_raw_log_opt_in(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            log = root / 'source.log'
            log.write_bytes(b'x' * (2**20 + 1) + b'\xff')
            with patch.object(xen_boot, '__file__', str(root / 'xen_boot.py')), patch.dict(os.environ, MIB3_SERIAL_LOG='0'):
                xen_boot.archive_serial(log)
                self.assertFalse((root / '.local').exists())
                os.environ['MIB3_SERIAL_LOG'] = '1'
                xen_boot.archive_serial(log)
                xen_boot.archive_serial(log)
                copies = list((root / '.local').glob('serial-*.log'))
                self.assertEqual(len(copies), 2)
                for copy in copies:
                    self.assertEqual(log.read_bytes(), copy.read_bytes())

    def test_exception_before_later_failure(self):
        lines = ['(d1) init[1]: undefined instruction', '(d1) [wahrheit] failed: -3 (do_verity_setup)', '(d1) Kernel panic']
        self.assertEqual(list(timeline(lines)), ['L1  IVI  未定义指令异常', 'L2  IVI  错误 -3，阶段 do_verity_setup', 'L3  IVI  内核崩溃'])

    def test_xen_error(self):
        self.assertEqual(list(timeline(['(XEN) Panic on CPU 0'])), ['L1  Xen  虚拟化层启动异常'])

    def test_init_status_split(self):
        lines = ['(d1) Kernel panic - not syncing: Attempted to kill init',
                 '(d1) ! exitcode=0x0000fd00', '(d1) :: <0> Kernel panic']
        self.assertEqual(list(timeline(lines)), ['L1  IVI  内核崩溃', 'L2  IVI  PID 1 退出码 253（0x0000fd00）'])

    def test_signal_and_domain_isolation(self):
        events = list(timeline(['(d1) Kernel panic - Attempted to kill init!', 'exitcode=0x0000fd00', '(d1) ! exitcode=0x0000000b']))
        self.assertEqual(events[-1], 'L3  IVI  PID 1 终止信号 11（0x0000000b）')

    def test_partial_panic(self):
        self.assertEqual(list(timeline(['(d1) Kernel panic - Attempted to kill init!'])), ['L1  IVI  内核崩溃'])
