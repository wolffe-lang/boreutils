#!/usr/bin/env python3
"""Verify artifact handoff and all required Linux jobs without a compiler."""
import json
import os
from pathlib import Path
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
        matrix = [linux, macos] if mac else [linux]
        picked = ['gauntlet','links','field'] if mac else ['gauntlet','field']
        return {
            'plan': {'result':'success', 'outputs': {'tier':'full' if mac else 'pr', 'jobs':json.dumps(picked),
                     'matrix_gauntlet':json.dumps(matrix), 'matrix_links':json.dumps(matrix),
                     'macos_gauntlet':json.dumps([macos] if mac else [])}},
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
                needs=self.run_of(); needs[name]['result']='skipped'
                p=self.verify(needs)
                self.assertEqual(p.returncode,1,p.stdout+p.stderr)
                self.assertIn(f'linux gauntlet: {name} skipped; expected success',p.stdout)


if __name__ == '__main__':
    unittest.main(verbosity=2)
