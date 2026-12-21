#!/usr/bin/env python3
"""Compare uptime in a chroot with a written proc/utmp fixture; Linux only.

Run as root inside a disposable container. Supply static native binaries:
GNU coreutils 9.11 uptime, then one or more boreutils uptime executables.
The chroot is a new directory beneath TMPDIR, never the host's procfs.
"""
import argparse
import hashlib
import os
from pathlib import Path
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import time


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--gnu', type=Path, required=True)
    p.add_argument('--bore', type=Path, action='append', required=True)
    a = p.parse_args()
    if sys.platform != 'linux' or os.geteuid() != 0 or not os.environ.get('TMPDIR'):
        p.error('needs a disposable root Linux container and a scratch TMPDIR')
    version = subprocess.run([str(a.gnu.resolve(strict=True)), '--version'], check=True,
                             capture_output=True, timeout=10).stdout.splitlines()[0]
    if version != b'uptime (GNU coreutils) 9.11':
        p.error(f'wrong oracle: {version!r}')
    with a.gnu.open('rb') as binary:
        print('GNU binary SHA-256:', hashlib.file_digest(binary, 'sha256').hexdigest())
    failed = False
    with tempfile.TemporaryDirectory(prefix='uptime-oracle.') as tmp:
        root = Path(tmp)
        (root / 'proc').mkdir()
        boot = bytearray(384)
        struct.pack_into('<h', boot, 0, 2)
        struct.pack_into('<i', boot, 340, int(time.time()) - 3675)
        user = bytearray(384)
        struct.pack_into('<h', user, 0, 7)
        user[44:49] = b'alice'
        (root / 'utmp').write_bytes(boot + user)
        env = {'LC_ALL': 'C', 'TZ': 'UTC0', '_POSIX2_VERSION': '200112',
               'HOME': '/', 'TMPDIR': '/', 'SHELL': '/bin/sh'}

        def enter():
            os.chroot(root)
            os.chdir('/')

        binaries = [a.gnu, *a.bore]
        for i, binary in enumerate(binaries):
            shutil.copy2(binary, root / f'uptime-{i}')
        load = root / 'proc/loadavg'
        for kind, value in [('absent', None), ('empty', b''), ('present', b'0.12 1.23 4.56 1/2 3\n')]:
            if value is not None:
                load.write_bytes(value)
            outputs = []
            for i in range(len(binaries)):
                run = subprocess.run([f'/uptime-{i}', '/utmp'], capture_output=True,
                                     env=env, preexec_fn=enter, timeout=10)
                print(f'uptime[{i}] {kind}: exit={run.returncode} stdout={run.stdout!r} stderr={run.stderr!r}')
                outputs.append((run.returncode, re.sub(rb'^ [0-9]{2}:[0-9]{2}:[0-9]{2}', b' HH:MM:SS',
                                                       run.stdout), run.stderr))
            suffix = b',  load average: 0.12, 1.23, 4.56' if kind == 'present' else b''
            expected = (0, b' HH:MM:SS  up   1:01,  1 user' + suffix + b'\n', b'')
            passed = all(result == expected for result in outputs)
            print(f'{"PASS" if passed else "FAIL"} uptime-gnu-loadavg-{kind}')
            failed |= not passed
    return int(failed)


if __name__ == '__main__':
    sys.exit(main())
