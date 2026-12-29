#!/usr/bin/env python3
"""A reviewed move is a measured tree difference, not ignored output."""
from pathlib import Path
import runpy

ROOT = Path(__file__).resolve().parents[2]
h = runpy.run_path(str(ROOT / 'tools/difftest'))
check = h['reviewed_mv_result']
rows = [x for x in h['load'](ROOT / 'tests/cases/mv.toml', 'mv') if 'reviewed_mv' in x]
assert len(rows) == 2
before = dict(files=[('d', 'dir', b''), ('l', 'link', b'd')], tree=['old inode tree'], times=['unchanged'])
renamed = dict(files=[('l', 'link', b'd'), ('out', 'dir', b'')], tree=['moved inode tree'], times=['carried'])
for row in rows:
    source = 'l' if '--strip-trailing-slashes' in row['args'] else 'l/'
    bore = dict(before, exit=1, stdout=b'', stderr=f"PROG: cannot move '{source}' to 'out': Not a directory\n".encode())
    gnu = dict(renamed, exit=0, stdout=b'', stderr=b'')
    assert check(row, bore, gnu, before, renamed, 'Darwin', '26.4.1') == (True, True)
    assert check(row, bore, gnu, before, renamed, 'Darwin', '15.5') == (True, False)
    assert check(row, bore, gnu, before, renamed, 'Linux', '26.0') == (True, False)
    assert check(row, dict(bore, files=gnu['files']), gnu, before, renamed, 'Darwin', '26.4.1') == (False, False)
    assert check(row, dict(bore, exit=0), gnu, before, renamed, 'Darwin', '26.4.1') == (False, False)
    assert check(row, bore, dict(gnu, times=['different']), before, renamed, 'Darwin', '26.4.1') == (True, False)
    assert check(row, bore, gnu, before, None, 'Darwin', '26.4.1') == (True, False)
print('PASS mv slash-symlink policy: refusal tree, native tree, and version are all required')
