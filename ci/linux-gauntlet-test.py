#!/usr/bin/env python3
"""Verify artifact handoff and all required Linux jobs without a compiler."""
import json
import os
from pathlib import Path
import re
import runpy
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
ART = runpy.run_path(str(ROOT / 'ci/linux-gauntlet-artifact.py'))
LINUX = ('linux-build-a', 'linux-build-b', 'linux-text-files', 'linux-containers', 'linux-diff-multicall')
COMMIT, TREE = '1'*40, '2'*40


class Artifact(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix='bore-ci-bundle-')
        self.addCleanup(temp.cleanup)
        self.top = Path(temp.name).resolve()
        self.producer = self.top/'producer'
        self.consumer = self.top/'consumer'
        self.names = ('bore', 'sort', 'a', 'b', 'c', 'a_test')
        for owner in (self.producer, self.consumer):
            (owner/'src').mkdir(parents=True)
            for n in self.names:
                (owner/'src'/f'{n}.lu').touch()
        self.parts = {}
        for part in ('a','b'):
            for name in ART['fixed_files'](self.producer,part):
                self.write_product(name)
        for n in ('true','kill','timeout','df','sort'):
            self.write_product(f'.gnu-bin/bin/{n}')
        for part in ('a','b'):
            archive = self.top/f'{part}.tgz'
            expected = ART['pack'](self.producer,part,archive,COMMIT,TREE)
            self.parts[part] = (archive, expected)

    def write_product(self, name):
        p = self.producer/name
        p.parent.mkdir(parents=True,exist_ok=True)
        p.write_text(name)
        p.chmod(0o755)

    def test_disjoint_release_files_unpack_with_modes(self):
        a,b = [set(ART['release_names'](self.producer,part)) for part in ('a','b')]
        self.assertEqual(a & b, set())
        self.assertEqual(a | b, set(self.names)-{'a_test'})
        for part,(archive,expected) in self.parts.items():
            ART['unpack'](self.consumer,part,archive,expected,COMMIT,TREE)
        self.assertTrue(os.access(self.consumer/'target/release/sort',os.X_OK))
        self.assertEqual((self.consumer/'target/ci-static/release/df').read_text(),'target/ci-static/release/df')
        self.assertTrue((self.consumer/'.gnu-bin/bin/kill').is_file())

    def test_wrong_digest_writes_nothing(self):
        archive, _ = self.parts['a']
        with self.assertRaisesRegex(ValueError,'SHA-256 does not match'):
            ART['unpack'](self.consumer,'a',archive,'0'*64,COMMIT,TREE)
        self.assertFalse((self.consumer/'target').exists())

    def test_wrong_tree_writes_nothing(self):
        archive, expected = self.parts['a']
        with self.assertRaisesRegex(ValueError,'tested tree does not match'):
            ART['unpack'](self.consumer,'a',archive,expected,COMMIT,'3'*40)
        self.assertFalse((self.consumer/'target').exists())


class Verdict(unittest.TestCase):
    def run_of(self, mac=True):
        linux = {'os':'ubuntu-24.04','gnu_prefix':''}
        macos = {'os':'macos-latest','gnu_prefix':'g'}
        link_matrix = [linux, macos] if mac else [linux]
        picked = ['gauntlet', *LINUX, 'links', 'field'] if mac else [*LINUX, 'field']
        return {
            'plan': {'result':'success', 'outputs': {'tier':'full' if mac else 'pr', 'jobs':json.dumps(picked),
                     'matrix_gauntlet':json.dumps([macos] if mac else []), 'matrix_links':json.dumps(link_matrix)}},
            'field': {'result':'success'}, 'gauntlet': {'result':'success' if mac else 'skipped'},
            'links': {'result':'success' if mac else 'skipped'},
            **{n:{'result':'success'} for n in LINUX},
            **{n:{'result':'skipped'} for n in ('ttyprobe','macos-suite','inout','kill','timeout')},
        }

    def verify(self, needs):
        env = dict(os.environ, NEEDS=json.dumps(needs))
        return subprocess.run([sys.executable,'-I',str(ROOT/'ci/tiers.py'),'verdict'],
                              env=env,capture_output=True,text=True,timeout=15)

    def test_green_linux_and_mac_and_linux_only(self):
        for mac in (True,False):
            with self.subTest(mac=mac):
                p=self.verify(self.run_of(mac))
                self.assertEqual(p.returncode,0,p.stdout+p.stderr)

    def test_each_missing_linux_job_is_red(self):
        for name in LINUX:
            with self.subTest(name=name):
                needs=self.run_of(); del needs[name]
                p=self.verify(needs)
                self.assertEqual(p.returncode,1,p.stdout+p.stderr)
                self.assertIn(f'linux gauntlet: {name} missing',p.stdout)

    def test_each_skipped_linux_job_is_red(self):
        for name in LINUX:
            with self.subTest(name=name):
                needs=self.run_of(False); needs[name]['result']='skipped'
                p=self.verify(needs)
                self.assertEqual(p.returncode,1,p.stdout+p.stderr)
                self.assertIn(f'linux gauntlet: {name} skipped; expected success',p.stdout)

    def test_pr_cannot_omit_a_consumer_from_its_plan(self):
        needs = self.run_of(False)
        names = needs['plan']['outputs']
        job = 'linux-text-files'
        names['jobs'] = json.dumps([n for n in json.loads(names['jobs']) if n != job])
        needs[job]['result'] = 'skipped'
        p = self.verify(needs)
        self.assertEqual(p.returncode, 1, p.stdout+p.stderr)
        self.assertIn(f'linux gauntlet: {job} omitted from the plan', p.stdout)


class Workflow(unittest.TestCase):
    def test_each_consumer_verifies_both_producer_artifacts_before_testing(self):
        for workflow in ('ci.yml', 'release-gate.yml'):
            text = (ROOT / '.github/workflows' / workflow).read_text().split('\njobs:\n', 1)[1]
            jobs = dict(re.findall(r'^  ([-\w]+):\n(.*?)(?=^  [-\w]+:\n|\Z)', text, re.M | re.S))
            for name in LINUX[2:]:
                with self.subTest(workflow=workflow, job=name):
                    body = jobs[name]
                    self.assertIn('    needs: [plan, linux-build-a, linux-build-b]\n', body)
                    self.assertEqual(body.count('actions/download-artifact@v4'), 2)
                    pre, checks = body.split('          echo "BORE_GNU_PREFIX=" >> "$GITHUB_ENV"', 1)
                    self.assertEqual(pre.count('run: |'), 1)
                    for part in ('a', 'b'):
                        key = part.upper()
                        self.assertIn(f'artifact-ids: ${{{{ needs.linux-build-{part}.outputs.artifact-id }}}}', pre)
                        self.assertIn(f'DIGEST_{key}: ${{{{ needs.linux-build-{part}.outputs.digest }}}}', pre)
                        self.assertIn(f'ci/linux-gauntlet-artifact.py unpack {part}', pre)
                        self.assertIn(f'--digest "$DIGEST_{key}" --commit "$GITHUB_SHA" --tree "$PLANNED_TREE"', pre)
                    if name == 'linux-text-files':
                        self.assertIn('run: tools/checksumtest Checksums\n', checks)
                    self.assertNotRegex(checks, r'(?m)^[^\n]*(?:tools/build|tools/check-test|tools/checksumtest(?! Checksums$)|tools/fetch-oracle|wolf build)')


if __name__ == '__main__':
    unittest.main(verbosity=2)
