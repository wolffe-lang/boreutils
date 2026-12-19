#!/usr/bin/env python3
"""Exercise source-build qualification without needing native Darwin binaries."""
import hashlib
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import tomllib

ROOT = Path(__file__).resolve().parents[2]
ROW = 'difftest-external-source-oracle'
KNOWN = r'\u for a NUL and DEL'


def script(path, text):
    path.write_text('#!/bin/sh\n' + text)
    path.chmod(0o755)


def main():
    with tempfile.TemporaryDirectory(prefix='printf-oracle.') as tmp:
        top = Path(tmp)
        for directory in ('ext', 'bin', 'cases', 'home', 'scratch', '.gnu-bin/bin'):
            (top / directory).mkdir(parents=True, exist_ok=True)
        pin = ROOT / 'gnu-oracle.toml'
        shutil.copyfile(pin, top / pin.name)
        source = tomllib.loads(pin.read_text())['oracle']['sha256']
        script(top / 'ext/true', "printf 'true (GNU coreutils) 9.11\\n'\n")
        script(top / 'ext/uniq', 'exit 1\n')
        script(top / 'ext/printf',
               "case $1 in control) printf '%s' ordinary;; *) printf '%s' '\\u0000'; printf '\\177|';; esac\n")
        script(top / 'bin/printf',
               "case $1 in control) printf '%s' ordinary;; *) printf '\\000\\177|';; esac\n")
        shutil.copy2(top / 'ext/printf', top / '.gnu-bin/bin/printf')
        cases = top / 'cases/printf.toml'
        cases.write_text(r'''
[[case]]
name = "\\u for a NUL and DEL"
args = ["\\u0000\\u007f|"]
oracle_build_differs = { Darwin = "known source build" }

[[case]]
name = "ordinary control"
args = ["control"]
''')
        executable = hashlib.sha256((top / 'ext/printf').read_bytes()).hexdigest()
        manifest = top / 'build.toml'
        env = {'HOME': str(top / 'home'), 'TMPDIR': str(top / 'scratch'),
               'SHELL': '/bin/sh', 'PATH': '/usr/bin:/bin',
               'BORE_GNU_PREFIX': str(top / 'ext') + '/', 'BORE_SCRATCH_ROOT': str(top / 'scratch')}
        shim = (
            'import platform, runpy, sys; '
            'platform.system = lambda: sys.argv[3]; '
            'main = runpy.run_path(sys.argv[1])["main"]; '
            'main.__globals__["ROOT"] = sys.argv[2]; '
            'sys.exit(main(sys.argv[4:]))'
        )

        def take(test, host='Darwin', metadata=None, canonical=False, against=False):
            runenv = env.copy()
            if metadata is not None:
                manifest.write_text(metadata)
                runenv['BORE_GNU_SOURCE_MANIFEST'] = str(manifest)
            if canonical:
                for name in ('true', 'uniq'):
                    shutil.copy2(top / 'ext' / name, top / '.gnu-bin/bin' / name)
                runenv['BORE_GNU_PREFIX'] = str(top / '.gnu-bin/bin') + '/'
            extra = ['--against', str(top / 'ext')] if against else []
            cmd = [sys.executable, '-I', '-B', '-c', shim, str(ROOT / 'tools/difftest'), str(top), host,
                   '--cases', str(top / 'cases'), '--bin', str(top / 'bin'), *extra, 'printf']
            result = subprocess.run(cmd, env=runenv, cwd=top, capture_output=True, text=True, timeout=20)
            return test, result.returncode, result.stdout.splitlines(), result.stderr

        good = f'source_sha256 = "{source}"\n[programs]\nprintf = "{executable}"\n'
        wrong_source = good.replace(source, '0' * 64)
        wrong_exe = good.replace(executable, '0' * 64)
        qualified = {'attested', 'canonical'}
        results = [take('attested', metadata=good), take('canonical', canonical=True),
                   take('undeclared'), take('stale', metadata=wrong_exe),
                   take('linux', host='Linux', metadata=good),
                   take('wrong-source', metadata=wrong_source),
                   take('against', against=True, metadata=good)]
        failed = []
        for name, rc, lines, err in results:
            diffs = [x for x in lines if x.startswith(('SKIP printf: ', 'FAIL printf: '))]
            if name == 'wrong-source':
                ok = rc == 2 and 'source digest' in err and not diffs and 'ok   printf: ordinary control' not in lines
            elif name in qualified:
                ok = rc == 0 and len(diffs) == 1 and diffs[0].startswith(f'SKIP printf: {KNOWN} (')
                ok &= 'ok   printf: ordinary control' in lines and 'difftest: 1 passed, 0 failed, 1 skipped' in lines
            else:
                ok = rc == 1 and len(diffs) == 1 and diffs[0].startswith(f'FAIL printf: {KNOWN}  args=')
                ok &= 'ok   printf: ordinary control' in lines and 'difftest: 1 passed, 1 failed, 0 skipped' in lines
            if not ok:
                failed.append(name)
                print(f'{name}: unexpected exit={rc} stderr={err!r} rows={diffs!r}')
        if failed:
            print(f'FAIL {ROW}: {", ".join(failed)}')
            return 1
        print(f'PASS {ROW}')
        return 0


if __name__ == '__main__':
    raise SystemExit(main())
