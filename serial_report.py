"""Read-only timeline for a single Xen serial capture (UTF-8)."""
import argparse
from pathlib import Path
import re

EVENTS = [
    (r'undefined instruction', '未定义指令异常'),
    (r'Panic on CPU|Unexpected Trap|Could not set up DOM0', '虚拟化层启动异常'),
    (r'Linux version (\S+)', 'Linux {}'),
    (r'\[wahrheit\] Version: ([\d.]+)', 'wahrheit {}'),
    (r'initcall (dm_verity_init|fscrypt_init|init_tffs)\+.*?returned (-?\d+)', '{} 初始化返回 {}'),
    (r'(\w+): module verification failed', '{} 模块签名警告'),
    (r'tffs info: .*?tffs volume', '已识别 TFFS 卷'),
    (r'\[wahrheit\] failed: (-?\d+) \(([^)]+)\)', '错误 {}，阶段 {}'),
    (r'Kernel panic[^\n]*', '内核崩溃'),
    (r'VFS: Mounted root', '内核报告已挂载根文件系统'),
]


def records(lines):
    pending = None
    wrapped = False
    for number, raw in enumerate(lines, 1):
        line = raw.rstrip('\r\n')
        guest = line.startswith('(d1) ')
        msg = line[5:] if guest else line
        if pending:
            if guest and msg and not msg.startswith(('[', '(')) and wrapped:
                wrapped = len(msg) == 80
                pending[2] += msg
                continue
            yield pending
            pending = None
        if guest:
            wrapped = len(msg) == 80
            pending = [number, 'IVI', msg]
        elif line.startswith('(XEN)'):
            yield number, 'Xen', msg
        elif not line.startswith('(d'):
            yield number, 'Dom0/未标记', msg
    if pending:
        yield pending


def timeline(lines):
    crashed = set()
    pending_exit = set()
    for number, domain, message in records(lines):
        if re.search(r'::\s*<\d+>', message):
            continue
        if 'Attempted to kill init' in message and domain not in crashed:
            pending_exit.add(domain)
        if domain in pending_exit:
            code = re.search(r'exitcode=(0x[0-9a-fA-F]+)', message)
            if code:
                raw = int(code[1], 16)
                signal = raw & 127
                reason = f'终止信号 {signal}' if signal else f'退出码 {(raw >> 8) & 255}'
                yield f'L{number}  {domain}  PID 1 {reason}（{code[1]}）'
                pending_exit.remove(domain)
            elif domain in crashed and message.strip() and not message.startswith('!'):
                pending_exit.remove(domain)
        if domain in crashed:
            continue
        for pattern, template in EVENTS:
            match = re.search(pattern, message)
            if match:
                if 'Kernel panic' in message:
                    crashed.add(domain)
                yield f'L{number}  {domain}  {template.format(*match.groups())}'
                break


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('logs', type=Path, nargs='+')
    for path in parser.parse_args().logs:
        print(f'--- {path.name} ---')
        with path.open(encoding='utf-8-sig', errors='replace') as stream:
            print('\n'.join(timeline(stream)) or '未找到可识别事件')
