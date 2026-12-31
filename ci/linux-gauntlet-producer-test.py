#!/usr/bin/env python3
"""Audit each producer step against the products available when it runs.

System tools and deliberate scratch builds (the Wolf test probes and the
checksum work probe) are not release products. Any new producer step needs
an explicit entry here: it must not accidentally depend on the other shard.
"""
from pathlib import Path
import ast
import re
import runpy
import unittest

ROOT = Path(__file__).resolve().parents[1]
ART = runpy.run_path(str(ROOT / 'ci/linux-gauntlet-artifact.py'))
SUM = runpy.run_path(str(ROOT / 'tools/checksumtest'))
SUM_PROGRAMS = {f'target/release/{name}' for name in (*SUM['ALGORITHMS'], 'cksum', 'sum', 'bore')}


def jobs_in(workflow):
    text = (ROOT / '.github/workflows' / workflow).read_text().split('\njobs:\n', 1)[1]
    return dict(re.findall(r'^  ([-\w]+):\n(.*?)(?=^  [-\w]+:\n|\Z)', text, re.M | re.S))


class Producer(unittest.TestCase):
    def test_every_step_uses_its_own_shard(self):
        for workflow in ('ci.yml', 'release-gate.yml'):
            jobs = jobs_in(workflow)
            for part in ('a', 'b'):
                with self.subTest(workflow=workflow, part=part):
                    self.audit(part, jobs[f'linux-build-{part}'])

    def test_checksum_probe_and_release_checks_run_on_opposite_sides_of_handoff(self):
        loader = unittest.defaultTestLoader
        # Each probe builds its own scratch program from instrumented sources
        # with the pinned compiler, and reads no release product and no oracle.
        probes = ['test_crc_block_work', 'test_sha256_full_block_direct']
        self.assertEqual(loader.getTestCaseNames(SUM['WorkProbe']), probes)
        for probe in probes:
            self.assertNotIn(probe, loader.getTestCaseNames(SUM['Checksums']))
        self.assertIn('test_memory_is_bounded', loader.getTestCaseNames(SUM['Checksums']))
        source = ast.parse((ROOT / 'tools/checksumtest').read_text())
        checker = next(n for n in source.body if isinstance(n, ast.ClassDef) and n.name == 'Checksums')
        self.assertTrue(any(isinstance(n, ast.Name) and n.id == 'BIN' for n in ast.walk(checker)))
        self.assertFalse(any(isinstance(n, ast.Constant) and isinstance(n.value, str)
                             and ('lib-toolchain.sh' in n.value or '"$WOLF"' in n.value)
                             for n in ast.walk(checker)))
        for workflow in ('ci.yml', 'release-gate.yml'):
            jobs = jobs_in(workflow)
            with self.subTest(workflow=workflow):
                self.assertEqual(jobs['linux-build-b'].count('run: tools/checksumtest WorkProbe\n'), 1)
                self.assertEqual(jobs['linux-text-files'].count('run: tools/checksumtest Checksums\n'), 1)
                self.assertEqual(jobs['gauntlet'].count('run: tools/checksumtest\n'), 1)

    def audit(self, part, job):
        own = ART['fixed_files'](ROOT, part)
        available = set()
        steps = re.split(r'^      - ', job.split('    steps:\n', 1)[1], flags=re.M)[1:]
        for step in steps:
            action = re.search(r'^(?:        )?uses: (\S+)$', step, re.M)
            shell = re.search(r'^        run: (.+)$', step, re.M)
            require = set()
            give = set()
            if action:
                key = action[1]
                if key == 'actions/checkout@v4':
                    give = {'checkout'}
                elif key == 'actions/cache@v4':
                    require = {'checkout'}
                    self.assertIn('path: .gnu-bin', step)
                elif key == 'actions/upload-artifact@v4':
                    require = {'sealed'}
                else:
                    self.fail(f'producer {part}: audit the inputs of {key}')
            else:
                self.assertIsNotNone(shell, step)
                key = shell[1]
                require = {'checkout'}
                if key == '|':
                    if 'tools/fetch-oracle)' in step:
                        give = {'oracle'}
                    elif f'ci/linux-gauntlet-artifact.py pack {part} ' in step:
                        require |= own | ({'oracle'} if part == 'b' else set())
                        give = {'sealed'}
                    else:
                        self.fail(f'producer {part}: audit shell step {step.splitlines()[0]}')
                elif key == 'tools/fetch-toolchain':
                    give = {'toolchain'}
                elif key in ('tools/check-fmt', 'tools/check-test'):
                    # check-test stages its binaries in $scratch and passes
                    # them explicitly to the probe, prefix and memory rows.
                    require.add('toolchain')
                elif key == f'bash ci/linux-gauntlet-build.sh {part}':
                    require.add('toolchain')
                    give = own
                elif key == 'tools/checksumtest WorkProbe':
                    require.add('toolchain')
                elif key in ('tools/checksumtest', 'tools/checksumtest Checksums'):
                    require |= SUM_PROGRAMS | {'oracle'}
                    if key == 'tools/checksumtest':
                        require.add('toolchain')
                else:
                    self.fail(f'producer {part}: audit the inputs of {key}')
                # Any direct reference is a real input too, not just the
                # indirect ones of a harness listed above.
                require.update(re.findall(r'target/(?:release|dev)/[\w.\[\]-]+', step))
            self.assertFalse(require - available,
                             f'producer {part}: {key} lacks {", ".join(sorted(require - available))}')
            available.update(give)
        self.assertIn('sealed', available)


if __name__ == '__main__':
    unittest.main(verbosity=2)
