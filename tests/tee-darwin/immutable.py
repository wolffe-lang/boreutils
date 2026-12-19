#!/usr/bin/env python3
"""Compare an immutable scratch output on Darwin with pinned GNU tee."""
import argparse
import errno
import hashlib
import os
from pathlib import Path
import platform
import re
import stat
import subprocess
import sys
import tempfile

PAYLOAD = b'hello\nworld\n'
EXPECT = (1, PAYLOAD, b'tee: locked: Operation not permitted\n', b'kept\n', PAYLOAD)
ROW = 'tee-darwin-immutable-output'


def observe(binary, parent, env, *, skip_if_unavailable=False):
    with tempfile.TemporaryDirectory(dir=parent) as name:
        work = Path(name)
        locked = work / 'locked'
        locked.write_bytes(b'kept\n')
        locked.chmod(0o600)
        try:
            os.chflags(locked, stat.UF_IMMUTABLE)
        except OSError as e:
            unavailable = (errno.ENOTSUP, errno.EOPNOTSUPP, errno.ENOSYS, errno.EPERM, errno.EACCES)
            if not skip_if_unavailable or e.errno not in unavailable:
                raise
            print(f'SKIP {ROW} reason=chflags-UF_IMMUTABLE-{errno.errorcode[e.errno]}', flush=True)
            return None
        try:
            try:
                fd = os.open(locked, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
            except OSError as e:
                if e.errno != errno.EPERM:
                    raise ValueError(f'independent write-open expected EPERM, got {e!r}') from e
            else:
                os.close(fd)
                raise ValueError('immutable witness allowed truncation')
            p = subprocess.run(['tee', 'locked', 'copied'], executable=binary,
                               input=PAYLOAD, capture_output=True, cwd=work, env=env, timeout=10)
            copied = work / 'copied'
            return p.returncode, p.stdout, p.stderr, locked.read_bytes(), copied.read_bytes() if copied.is_file() else None
        finally:
            os.chflags(locked, 0)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('gnu', type=Path)
    parser.add_argument('candidate', type=Path)
    parser.add_argument('scratch', type=Path)
    parser.add_argument('--gnu-sha256', required=True)
    parser.add_argument('--skip-if-unavailable', action='store_true',
                        help='name a skip if the first fixture cannot set the immutable flag')
    args = parser.parse_args()
    if platform.system() != 'Darwin' or os.geteuid() == 0:
        raise ValueError('run on Darwin under an unprivileged user')
    gnu, candidate, scratch = (p.resolve(strict=True) for p in (args.gnu, args.candidate, args.scratch))
    if scratch in (Path('/'), Path.home()) or not scratch.is_dir():
        raise ValueError('use a private dedicated scratch directory')
    if not re.fullmatch('[0-9a-f]{64}', args.gnu_sha256):
        raise ValueError('expected a separately recorded GNU executable SHA-256')
    with gnu.open('rb') as f:
        digest = hashlib.file_digest(f, 'sha256').hexdigest()
    if digest != args.gnu_sha256:
        raise ValueError('GNU tee digest mismatch')
    with tempfile.TemporaryDirectory(dir=scratch) as home:
        env = {'HOME': home, 'TMPDIR': home, 'SHELL': '/bin/sh', 'PATH': '/usr/bin:/bin',
               'LC_ALL': 'C', '_POSIX2_VERSION': '200112'}
        ver = subprocess.run(['tee', '--version'], executable=gnu, capture_output=True,
                             cwd=home, env=env, timeout=10, check=True)
        if ver.stdout.splitlines()[:1] != [b'tee (GNU coreutils) 9.11']:
            raise ValueError('not the pinned GNU tee version')
        print(f'Oracle GNU tee 9.11 sha256 {digest}', flush=True)
        expected = observe(gnu, home, env, skip_if_unavailable=args.skip_if_unavailable)
        if expected is None:
            return 0
        if expected != EXPECT:
            raise ValueError(f'GNU expectation changed: {expected!r}')
        got = observe(candidate, home, env)
    if got != expected:
        print(f'FAIL {ROW}: observed {got!r}; want {expected!r}')
        return 1
    print(f'PASS {ROW}')
    return 0


if __name__ == '__main__':
    try:
        raise SystemExit(main())
    except (OSError, ValueError, subprocess.SubprocessError) as e:
        print(f'REFUSED {ROW}: {e}', file=sys.stderr)
        raise SystemExit(2) from e
