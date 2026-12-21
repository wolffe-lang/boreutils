#!/usr/bin/env python3
"""Check the shared gate wiring and exercise the real release checker."""
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
WORKFLOWS = ROOT / '.github/workflows'
STEP = '      - name: check archived utility versions\n'


def fail(detail):
    sys.exit(f'FAIL release-version-gate: {detail}')


def main(checker):
    release = (WORKFLOWS / 'release.yml').read_text()
    (pin,) = re.findall(r'infrastructure-revision: ([0-9a-f]{40})', release)
    for name in ('ci.yml', 'release-gate.yml'):
        text = (WORKFLOWS / name).read_text()
        build = '      - name: build (release)\n        run: tools/build\n'
        if text.count(STEP) != 1 or text.index(build) >= text.index(STEP):
            fail(f'{name} must check release versions after build (release)')
        before, check = text.split(STEP)
        if (f'          ref: {pin}\n          path: release-infrastructure\n' not in before
                or 'run: python3 -I tools/check-release-versions release-infrastructure/tools/tool-release\n' not in check):
            fail(f'{name} must run the checker from the release infrastructure pin')

    config = json.loads((ROOT / '.github/release.json').read_text())
    names = ('false', 'true')
    config['binaries'] = {name: config['binaries'][name] for name in names}
    config['version_exemptions'] = {name: why for name, why in config.get('version_exemptions', {}).items()
                                    if name in names}
    with tempfile.TemporaryDirectory(prefix='release-version-test.') as tmp:
        root = Path(tmp)
        for folder in ('target/release', '.github', 'src'):
            (root / folder).mkdir(parents=True)
        (root / '.github/release.json').write_text(json.dumps(config))
        (root / 'src/wolf.pkg').write_text('pkg { version: "0.1.2" }\n')

        def write(name, script):
            out = root / config['binaries'][name]
            out.write_text('#!/bin/sh\n' + script + '\n')
            out.chmod(0o755)

        def take():
            return subprocess.run([sys.executable, '-I', str(ROOT / 'tools/check-release-versions'),
                                   checker, '--root', str(root)], capture_output=True, text=True, timeout=10)

        write('false', 'exit 1')
        write('true', "printf '%s\\n' 'true (boreutils) 0.1.2'")
        good = take()
        if good.returncode or 'PASS release-version observed-cli=0.1.2 binaries=1' not in good.stdout:
            print(good.stdout + good.stderr, end='', file=sys.stderr)
            fail('exempt false must pass')
        write('true', "printf '%s\\n' 'true (boreutils) 9.9.9'")
        bad = take()
        expected = "FAIL release-version: true --version disagrees with v0.1.2: 'true (boreutils) 9.9.9'\n"
        if bad.returncode != 1 or bad.stderr != expected:
            fail(f'wrong version was not refused: exit={bad.returncode} stderr={bad.stderr!r}')
        print('PASS release-version-gate: exempt false passes and invalid true version fails')


if __name__ == '__main__':
    main(str(Path(sys.argv[1]).resolve(strict=True)))
