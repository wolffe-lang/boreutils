#!/usr/bin/env python3
"""Exercise uptime's PAX branch with fixed clock, utmp and proc fixtures.

Only OS observations are substituted in a copy; the control flow and output
remain the committed utility's. This is not a native PAX boot verdict.
"""
import argparse
import json
import os
from pathlib import Path
import re
import shutil
import struct
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]
NOW = 1700000000
LINE = ' 22:13:20  up   1:00,  1 user'


def utmp(path):
    boot = bytearray(384)
    struct.pack_into('<h', boot, 0, 2)
    struct.pack_into('<i', boot, 340, NOW - 3600)
    user = bytearray(384)
    struct.pack_into('<h', user, 0, 7)
    user[44:49] = b'alice'
    path.write_bytes(boot + user)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--wolf', type=lambda s: Path(s).resolve(strict=True), required=True)
    p.add_argument('--std', type=lambda s: Path(s).resolve(strict=True), required=True)
    p.add_argument('--host', choices=('pax', 'linux', 'macos'), default='pax')
    a = p.parse_args()
    with tempfile.TemporaryDirectory(prefix='uptime-pax.') as tmp:
        work = Path(tmp)
        for directory in ('home', 'tmp', 'proc'):
            (work / directory).mkdir()
        env = {**os.environ, 'HOME': str(work / 'home'), 'TMPDIR': str(work / 'tmp'),
               'SHELL': '/bin/sh', 'TZ': 'UTC0', 'LC_ALL': 'C'}
        shutil.copytree(ROOT / 'src', work / 'src')
        module = work / 'src/cmd/uptime/uptime.lu'
        source = module.read_text()
        source = source.replace('os_name()', json.dumps(a.host)).replace('os_arch()', '"x86_64"')
        source = source.replace('time_unix_ms()', str(NOW * 1000))
        source = re.sub(r'"/proc/([a-z0-9/]+)"', lambda m: json.dumps(str(work / 'proc' / m[1])), source)
        login = work / 'utmp'
        source = source.replace('bore.login_path()', json.dumps(str(login)))
        module.write_text(source)
        binary = work / 'uptime'
        compiled = subprocess.run([str(a.wolf), 'build', '--no-cache', '--std-root', str(a.std),
                                   str(work / 'src/uptime.lu'), '-o', str(binary)],
                                  cwd=work, env=env, timeout=180)
        if compiled.returncode:
            sys.exit('FAIL uptime-fixture-build')
        utmp(login)
        failed = False

        def take(name, expected, *args):
            nonlocal failed
            result = subprocess.run([str(binary), *args], cwd=work, env=env, capture_output=True,
                                    text=True, timeout=10)
            got = (result.returncode, result.stdout, result.stderr)
            if got != expected:
                failed = True
                print(f'FAIL {name}\n  expected={expected!r}\n  received={got!r}')
            else:
                print(f'PASS {name}')

        if a.host == 'macos':
            take('uptime-macos-unavailable',
                 (1, '', 'uptime: procfs uptime/load and utmp layout unsupported on this host\n'))
            return int(failed)
        host = a.host
        (work / 'proc/uptime').write_text('86399.00 0.00\n')
        take(f'uptime-{host}-without-loadavg', (0, LINE + '\n', ''), str(login))
        (work / 'proc/loadavg').write_bytes(b'')
        take(f'uptime-{host}-empty-loadavg', (0, LINE + '\n', ''))
        (work / 'proc/uptime').unlink()
        take(f'uptime-{host}-utmp-without-proc-uptime', (0, LINE + '\n', ''))
        (work / 'proc/uptime').write_text('86399.00 0.00\n')
        (work / 'proc/loadavg').write_text('0.12 1.23 4.56 1/2 3\n')
        suffix = ',  load average: 0.12, 1.23, 4.56'
        take(f'uptime-{host}-with-loadavg', (0, LINE + suffix + '\n', ''))
        (work / 'proc/uptime').unlink()
        (work / 'proc/loadavg').unlink()
        login.unlink()
        take(f'uptime-{host}-without-boot-time', (
            1, ' 22:13:20  up ???? days ??:??,  0 users\n',
            "uptime: couldn't get boot time: No such file or directory\n"))
        return int(failed)


if __name__ == '__main__':
    sys.exit(main())
