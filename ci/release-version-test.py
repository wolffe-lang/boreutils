#!/usr/bin/env python3
"""Prove the version checker runs on the same releases that the jobs test."""
import argparse
import json
from pathlib import Path
import re
import runpy
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
WORKFLOWS = ROOT / '.github/workflows'
CHECK = 'name: check archived utility versions'
VERIFY = 'name: verify release shards before using any program'
COMMAND = 'python3 -I tools/check-release-versions release-infrastructure/tools/tool-release'
CONSUMERS = ('linux-text-files', 'linux-containers', 'linux-diff-multicall')
ART = runpy.run_path(str(ROOT / 'ci/linux-gauntlet-artifact.py'))


def require(condition, detail):
    if not condition:
        raise ValueError(detail)


def jobs_and_steps(text):
    jobs = dict(re.findall(r'^  ([-\w]+):\n(.*?)(?=^  [-\w]+:\n|\Z)',
                           text.split('\njobs:\n', 1)[1], re.M | re.S))
    return jobs, {name: re.split(r'^      - ', body.split('    steps:\n', 1)[1], flags=re.M)[1:]
                  for name, body in jobs.items() if '    steps:\n' in body}


def step_index(steps, title):
    found = [i for i, step in enumerate(steps) if step.splitlines()[0] == title]
    require(len(found) == 1, f'expected exactly one {title}')
    return found[0]


def wiring(text, pin):
    jobs, steps = jobs_and_steps(text)

    def pinned_check(leg):
        body = steps[leg]
        i = step_index(body, CHECK)
        require(body[i].splitlines()[:2] == [CHECK, f'        run: {COMMAND}']
                and not any(line.strip() and not line.lstrip().startswith('#') for line in body[i].splitlines()[2:]),
                f'{leg} must run the version checker on checkout target/release')
        require(i > 0 and body[i - 1].splitlines()[:6] == [
            'uses: actions/checkout@v4', '        with:', '          repository: wolffe-lang/homebrew-wolf',
            f'          ref: {pin}', '          path: release-infrastructure', '          persist-credentials: false',
        ], f'{leg} must use the release infrastructure pin')
        return i

    mac = steps['gauntlet']
    i = pinned_check('gauntlet')
    b = step_index(mac, 'name: build (release)')
    require(b < i - 1 and mac[b].splitlines()[1] == '        run: tools/build',
            'macOS must check release versions after tools/build')

    for part in ('a', 'b'):
        name = f'linux-build-{part}'
        body = steps[name]
        commands = [i for i, step in enumerate(body) if f'        run: bash ci/linux-gauntlet-build.sh {part}\n' in step]
        seal = step_index(body, f'name: seal release shard {part}')
        upload = step_index(body, 'uses: actions/upload-artifact@v4')
        require(len(commands) == 1 and commands[0] < seal < upload,
                f'{name} must build before sealing and uploading')
        require(all(s in jobs[name] for s in (
            'digest: ${{ steps.bundle.outputs.digest }}', 'artifact-id: ${{ steps.upload.outputs.artifact-id }}',
        )) and all(s in body[seal] for s in (
            'id: bundle', f'ci/linux-gauntlet-artifact.py pack {part}',
            f'--archive "$RUNNER_TEMP/gauntlet-{part}.tgz" --commit "$GITHUB_SHA" --tree "$PLANNED_TREE"',
            'echo "digest=$digest" >> "$GITHUB_OUTPUT"',
        )) and all(s in body[upload] for s in (
            'id: upload', 'path: ${{ runner.temp }}/gauntlet-' + part + '.tgz',
        )), f'{name} must publish its sealed archive identity and digest')

    for name in CONSUMERS:
        body = steps[name]
        require('    needs: [plan, linux-build-a, linux-build-b]\n' in jobs[name],
                f'{name} must wait for both producers')
        j = step_index(body, VERIFY)
        if name == 'linux-text-files':
            check = pinned_check(name)
            require(j < check - 1,
                    f'{name} must check release versions after both shards are verified and installed')
            require(check == j + 2, f'{name} must check release versions before running the suites')
        require(j == 3 and body[0].strip() == 'uses: actions/checkout@v4',
                f'{name} must install verified shards before running any programs')
        verify = body[j]
        require(all(s in verify for s in (
            'PLANNED_TREE: ${{ needs.plan.outputs.tested_tree || \'\' }}',
            'test "$(git rev-parse HEAD)" = "$GITHUB_SHA"',
            'test "$(git rev-parse \'HEAD^{tree}\')" = "$PLANNED_TREE"',
        )), f'{name} must verify the planned checkout')
        for index, part in enumerate(('a', 'b'), start=1):
            key = part.upper()
            download = body[index]
            require(all(s in download for s in (
                'uses: actions/download-artifact@v4',
                f'artifact-ids: ${{{{ needs.linux-build-{part}.outputs.artifact-id }}}}',
                'path: ${{ runner.temp }}/gauntlet-' + part + '\n',
            )) and all(s in verify for s in (
                f'DIGEST_{key}: ${{{{ needs.linux-build-{part}.outputs.digest }}}}',
                f'ci/linux-gauntlet-artifact.py unpack {part} --archive "$RUNNER_TEMP/gauntlet-{part}/gauntlet-{part}.tgz" \\\n'
                f'            --digest "$DIGEST_{key}" --commit "$GITHUB_SHA" --tree "$PLANNED_TREE"',
            )), f'{name} must verify the archive produced by shard {part}')


def wiring_and_plants(text, pin):
    wiring(text, pin)
    start = text.index('  linux-text-files:\n')
    check = text.index('      - ' + CHECK, start)
    run = '      - ' + CHECK + '\n        run: ' + COMMAND + '\n'
    require(text[check:].startswith(run), 'the checker step cannot be planted')
    verify = text.index('      - ' + VERIFY, start)
    infra = text.rindex('      - uses: actions/checkout@v4\n', verify, check)
    producer = text.index('  linux-build-a:\n')
    build = text.index('      - name: build release shard a ', producer)
    seal = text.index('      - name: seal release shard a\n', build)
    upload = text.index('      - uses: actions/upload-artifact@v4\n', seal)
    plants = (
        (text[:build] + text[seal:upload] + text[build:seal] + text[upload:],
         'linux-build-a must build before sealing and uploading'),
        (text[:verify] + text[infra:check] + run + text[verify:infra] + text[check + len(run):],
         'must check release versions after both shards are verified and installed'),
        (text[:check] + run.replace(COMMAND, COMMAND + ' --root /elsewhere') + text[check + len(run):],
         'must run the version checker on checkout target/release'),
        (text[:verify] + text[verify:check].replace('--digest "$DIGEST_B"', '--digest "$DIGEST_A"') + text[check:],
         'must verify the archive produced by shard b'),
    )
    for planted, reason in plants:
        try:
            wiring(planted, pin)
        except ValueError as e:
            require(reason in str(e), f'wiring plant failed for the wrong reason: {e}')
        else:
            raise ValueError(f'wiring plant passed: {reason}')


def archive_version(checker):
    config = json.loads((ROOT / '.github/release.json').read_text())
    exemptions = config.get('version_exemptions', {})
    products = [next(n for n in ART['release_names'](ROOT, p) if n in config['binaries'] and n not in exemptions)
                for p in ('a', 'b')]
    names = ('false', *products)
    config['binaries'] = {name: config['binaries'][name] for name in names}
    config['version_exemptions'] = {name: why for name, why in exemptions.items() if name in names}
    commit, tree = '1' * 40, '2' * 40
    with tempfile.TemporaryDirectory(prefix='release-version-test.') as tmp:
        top = Path(tmp).resolve()
        for broken in (None, *products):
            producer, consumer = top / (broken or 'green') / 'producer', top / (broken or 'green') / 'consumer'
            for root in (producer, consumer):
                (root / 'src').mkdir(parents=True)
                for p in 'ab':
                    for name in ART['release_names'](ROOT, p):
                        (root / 'src' / f'{name}.lu').touch()
            (consumer / '.github').mkdir()
            (consumer / '.github/release.json').write_text(json.dumps(config))
            (consumer / 'src/wolf.pkg').write_text('pkg { version: "0.1.2" }\n')

            def executable(path, script):
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text('#!/bin/sh\n' + script + '\n')
                path.chmod(0o755)

            for part in ('a', 'b'):
                for rel in ART['fixed_files'](producer, part):
                    name = Path(rel).name
                    version = '9.9.9' if name == broken else '0.1.2'
                    script = "printf '%s\\n' " + repr(f'{name} (boreutils) {version}')
                    executable(producer / rel, 'exit 1' if name == 'false' else script)
                if part == 'b':
                    for name in ('true', 'kill', 'timeout', 'df', 'sort'):
                        executable(producer / '.gnu-bin/bin' / name, 'exit 1')
                archive = producer / f'{part}.tgz'
                digest = ART['pack'](producer, part, archive, commit, tree)
                ART['unpack'](consumer, part, archive, digest, commit, tree)

            p = subprocess.run([sys.executable, '-I', str(ROOT / 'tools/check-release-versions'),
                                checker, '--root', str(consumer)], capture_output=True, text=True, timeout=10)
            if broken:
                expected = f"FAIL release-version: {broken} --version disagrees with v0.1.2: '{broken} (boreutils) 9.9.9'\n"
                require(p.returncode == 1 and p.stderr == expected,
                        f'wrong archived version was not refused: exit={p.returncode} stderr={p.stderr!r}')
                print(f'PASS release-version-gate: rejects wrong {broken!r} version from verified shard {"ab"[products.index(broken)]}')
            else:
                require(not p.returncode and 'PASS release-version observed-cli=0.1.2 binaries=2' in p.stdout,
                        f'correct archived versions and exempt false must pass: {p.stdout}{p.stderr}')
                print('PASS release-version-gate: two verified shards and exempt false pass')


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('checker', nargs='?', type=Path)
    cli.add_argument('--wiring-only', action='store_true')
    args = cli.parse_args()
    if not args.wiring_only and args.checker is None:
        cli.error('the pinned checker path is required')
    release = (WORKFLOWS / 'release.yml').read_text()
    (pin,) = re.findall(r'infrastructure-revision: ([0-9a-f]{40})', release)
    for name in ('ci.yml', 'release-gate.yml'):
        try:
            wiring_and_plants((WORKFLOWS / name).read_text(), pin)
        except (ValueError, IndexError, KeyError) as e:
            sys.exit(f'FAIL release-version-gate: {name}: {e}')
        print(f'PASS release-version-gate: {name} pins the checker after macOS build or verified Linux artifacts; wiring plants refused')
    if not args.wiring_only:
        try:
            archive_version(str(args.checker.resolve(strict=True)))
        except (ValueError, OSError) as e:
            sys.exit(f'FAIL release-version-gate: {e}')


if __name__ == '__main__':
    main()
