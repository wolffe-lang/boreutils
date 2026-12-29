#!/usr/bin/env python3
"""An oracle child stopped by dyld must not become a parity verdict."""
import os
from pathlib import Path
import runpy
import subprocess
import sys
import tempfile
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[2]
LOADER = b"dyld[123]: terminating because inserted dylib '/stage/libstdbuf.so' could not be loaded: (mach-o file, but is an incompatible architecture (have 'arm64', need 'arm64e'))\n"


def child(root):
    app = runpy.run_path(str(ROOT / 'tools/difftest'))['main']
    g = app.__globals__
    g['gnu_oracle'] = lambda *args: ('', '9.11', (9, 11), False)
    g['platform'] = SimpleNamespace(system=lambda: 'Darwin')
    check = g['oracle_unavailable']
    fixture = dict(exit=134, stderr=LOADER)
    assert check('Darwin', 'stdbuf', None, fixture)
    assert not check('Darwin', 'other', None, fixture)
    assert not check('Linux', 'stdbuf', None, fixture)
    assert not check('Darwin', 'stdbuf', '/separate', fixture)
    assert not check('Darwin', 'stdbuf', None, dict(fixture, exit=1))
    return app(['--bin', str(root/'bore'), '--cases', str(root/'cases'), 'stdbuf'])


def take():
    with tempfile.TemporaryDirectory(prefix='difftest-loader-') as d:
        root = Path(d).resolve()
        for name in ('bore', 'gnu', 'cases', 'scratch'):
            (root/name).mkdir()
        (root/'cases/stdbuf.toml').write_text(''.join(
            f'[[case]]\nname = "{name}"\nargs = ["{name}"]\n' for name in ('control', 'loader', 'other')))
        (root/'bore/stdbuf').write_text('#!/bin/sh\nprintf "%s\\n" control\n')
        (root/'gnu/stdbuf').write_text('''#!/bin/sh
case "$1" in
    loader) printf '%s\\n' "''' + LOADER.decode().strip() + '''" >&2; exit 134;;
    other) printf '%s\\n' 'a different abort' >&2; exit 134;;
    *) printf '%s\\n' control;;
esac
''')
        for name in ('bore/stdbuf', 'gnu/stdbuf'):
            (root/name).chmod(0o755)
        p = subprocess.run([sys.executable, '-I', __file__, str(root)], capture_output=True, text=True, timeout=15,
                           env=dict(PATH=str(root/'gnu')+':/usr/bin:/bin', HOME=str(root), SHELL='/bin/sh',
                                    BORE_SCRATCH_ROOT=str(root/'scratch')))
        report = p.stdout.splitlines()
        assert (p.returncode == 2 and 'ok   stdbuf: control' in report
                and any(s.startswith('ORACLE UNAVAILABLE stdbuf: loader: oracle cannot run here') for s in report)
                and any(s.startswith('FAIL stdbuf: other ') for s in report)
                and 'difftest: 1 passed, 1 failed, 0 skipped' in report
                and 'difftest: 1 oracle unavailable; incomplete comparison' in report), (p.returncode, p.stdout, p.stderr)
        print('PASS oracle-unavailable: loader refusal is separate, an unrelated abort is still red')


if __name__ == '__main__':
    if len(sys.argv) == 2:
        sys.exit(child(Path(sys.argv[1])))
    take()
