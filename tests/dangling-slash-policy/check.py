#!/usr/bin/env python3
"""Each reviewed legacy refusal or mutation has exact before/after trees."""
from pathlib import Path
import runpy

ROOT = Path(__file__).resolve().parents[2]
check = runpy.run_path(str(ROOT / 'tools/difftest'))['reviewed_dangling_result']
case = {'reviewed_dangling': {
    'kind': 'words',
    'bore': "PROG: cannot create PROG 'l/' to 's': No such file or directory",
    'gnu': "PROG: cannot create PROG 'l/' to 's': Not a directory",
}}
first = dict(files=[('l', 'link', b'missing'), ('s', 'file', b'original\n')], tree=['original inode list'], times=['original times'])
bore, gnu = [dict(first, stdout=b'', stderr=case['reviewed_dangling'][side].encode()+b'\n', exit=1)
             for side in ('bore', 'gnu')]
assert check(case, bore, gnu, first, 'Darwin', '15.5')
assert not check(case, bore, gnu, first, 'Darwin', '26.4.1')
assert not check(case, bore, gnu, first, 'Linux', '15.5')
assert not check(case, dict(bore, exit=0), gnu, first, 'Darwin', '15.5')
assert not check(case, bore, dict(gnu, stdout=b'unexpected'), first, 'Darwin', '15.5')
assert not check(case, dict(bore, stderr=gnu['stderr']), gnu, first, 'Darwin', '15.5')
assert not check(case, dict(bore, files=[*first['files'], ('missing', 'file', b'original\n')]), gnu, first, 'Darwin', '15.5')
assert not check(case, bore, dict(gnu, tree=['changed link count']), first, 'Darwin', '15.5')
assert not check(case, bore, dict(gnu, times=['changed mtime']), first, 'Darwin', '15.5')
cp_case = {'reviewed_dangling': dict(case['reviewed_dangling'], kind='cp-created')}
cp_first = dict(files=first['files'], tree=[('s', 'file', 420, 1, 9, 100)], times=[('s', 100, 100)])
cp_bore = dict(bore, **cp_first)
cp_gnu = dict(gnu, **{key: sorted([*entries, ('missing', *next(r for r in entries if r[0] == 's')[1:])])
                     for key, entries in cp_first.items()})
assert check(cp_case, cp_bore, cp_gnu, cp_first, 'Darwin', '15.5')
assert not check(cp_case, cp_bore, gnu, cp_first, 'Darwin', '15.5')
assert not check(cp_case, cp_bore, dict(cp_gnu, times=[('missing', 'now', 'now'), ('s', 100, 100)]),
                 cp_first, 'Darwin', '15.5')
assert not check(cp_case, dict(cp_bore, files=cp_gnu['files']), cp_gnu, cp_first, 'Darwin', '15.5')
quiet_case = {'reviewed_dangling': dict(case['reviewed_dangling'], kind='quiet-no-create', bore='')}
assert check(quiet_case, dict(bore, exit=0, stderr=b''), gnu, first, 'Darwin', '15.5')
assert not check(quiet_case, dict(bore, stderr=b''), gnu, first, 'Darwin', '15.5')
assert not check(quiet_case, dict(bore, exit=0, stderr=b''), dict(gnu, exit=0), first, 'Darwin', '15.5')
print('PASS dangling slash policy: exact diagnostics, statuses, and both full trees')
