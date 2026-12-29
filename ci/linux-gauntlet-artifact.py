#!/usr/bin/env python3
"""Pack the Linux gauntlet's two disjoint build sets, or install one verified set.

The workflow passes the digest from the producing job, not from inside the
artifact. Both the commit and tested tree must match the consumer's checkout.
Only ordinary files are transferred; a bundle cannot write outside the checkout
or overwrite a file put there by the other producer.
"""
import argparse
import hashlib
import io
import json
from pathlib import Path, PurePosixPath
import re
import shutil
import tarfile

STATIC = ('cat', 'chgrp', 'chown', 'cp', 'df', 'groups', 'hostid', 'id', 'kill',
          'logname', 'mv', 'rm', 'timeout', 'whoami')
SCHEMA = 'boreutils-linux-gauntlet/1'
MAX_FILE = 256 * 1024**2
MAX_BUNDLE = 2 * 1024**3


def release_names(root, part):
    """Keep the two longest observed builds on opposite sides."""
    names = sorted(p.stem for p in (root / 'src').glob('*.lu') if not p.stem.endswith('_test'))
    if 'bore' not in names or 'sort' not in names:
        raise ValueError('release set does not contain bore and sort')
    rest = [n for n in names if n not in ('bore', 'sort')]
    return sorted(['bore' if part == 'a' else 'sort'] + rest[int(part == 'b')::2])


def fixed_files(root, part):
    result = {f'target/release/{n}' for n in release_names(root, part)}
    if part == 'a':
        result |= {f'target/ci-static/{tier}/{n}' for tier in ('dev', 'release') for n in STATIC}
        result |= {'target/dev/kill', 'target/ci-support/symbols-plant'}
    return result


def digest(path):
    with path.open('rb') as f:
        return hashlib.file_digest(f, 'sha256').hexdigest()


def is_oracle(name):
    return name.startswith('.gnu-bin/') and len(PurePosixPath(name).parts) > 1


def check_names(root, part, names):
    names = set(names)
    for n in names:
        p = PurePosixPath(n)
        if p.is_absolute() or '..' in p.parts or str(p) != n or any(str(a) in names for a in p.parents):
            raise ValueError(f'unsafe bundle path: {n}')
    wanted = fixed_files(root, part)
    actual = {n for n in names if not is_oracle(n)}
    if wanted != actual:
        raise ValueError(f'wrong release set: missing {sorted(wanted - actual)}; extra {sorted(actual - wanted)}')
    oracle = set(names) - actual
    if part == 'a' and oracle:
        raise ValueError('unexpected oracle in producer a')
    if part == 'b' and not {f'.gnu-bin/bin/{n}' for n in ('true', 'kill', 'timeout', 'df', 'sort')} <= oracle:
        raise ValueError('missing the staged GNU oracle')


def pack(root, part, archive, commit, tree):
    names = fixed_files(root, part)
    if part == 'b':
        for p in (root / '.gnu-bin').rglob('*'):
            if p.is_dir() and not p.is_symlink():
                continue
            names.add(p.relative_to(root).as_posix())
    check_names(root, part, names)
    # The manifest is first. A GNU installation may have aliases; copy the
    # bytes of an alias inside that installation, without transporting a link.
    with tarfile.open(archive, 'w:gz', dereference=True, compresslevel=1) as tar:
        data = json.dumps(dict(schema=SCHEMA, part=part, commit=commit, tree=tree)).encode()
        manifest = tarfile.TarInfo('manifest.json')
        manifest.size = len(data)
        tar.addfile(manifest, io.BytesIO(data))
        for n in sorted(names):
            path = root / n
            source = path.resolve()
            if not path.is_file() or (source != path and not (
                    is_oracle(n) and source.is_relative_to(root / '.gnu-bin'))):
                raise ValueError(f'not a regular file inside its build stage: {n}')
            info = tar.gettarinfo(path, arcname=n)
            if not info.isfile() or (n.startswith('target/') and not info.mode & 0o111):
                raise ValueError(f'not a built executable: {n}')
            with path.open('rb') as binary:
                tar.addfile(info, binary)
    return digest(archive)


def unpack(root, part, archive, expected, commit, tree):
    if not re.fullmatch('[0-9a-f]{64}', expected) or digest(archive) != expected:
        raise ValueError(f'producer {part} SHA-256 does not match')
    with tarfile.open(archive, 'r:gz') as tar:
        members = tar.getmembers()
        if not members or members[0].name != 'manifest.json' or members[0].size > 4096 or not members[0].isfile():
            raise ValueError('missing or malformed bundle manifest')
        meta = json.load(tar.extractfile(members[0]))
        if meta != dict(schema=SCHEMA, part=part, commit=commit, tree=tree):
            raise ValueError('bundle part, commit or tested tree does not match')
        files = members[1:]
        names = [m.name for m in files]
        if len(names) != len(set(names)) or sum(m.size for m in files) > MAX_BUNDLE:
            raise ValueError('duplicate or oversized bundle members')
        check_names(root, part, names)
        for m in files:
            dest = root / m.name
            if (not m.isfile() or m.size > MAX_FILE or dest.resolve() != dest or dest.exists()
                    or (m.name.startswith('target/') and not m.mode & 0o111)):
                raise ValueError(f'unsafe or already installed product: {m.name}')
        for m in files:
            dest = root / m.name
            dest.parent.mkdir(parents=True, exist_ok=True)
            with dest.open('xb') as file, tar.extractfile(m) as source:
                shutil.copyfileobj(source, file)
            dest.chmod(0o755 if m.mode & 0o111 else 0o644)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('action', choices=('names', 'static-names', 'pack', 'unpack'))
    p.add_argument('part', choices=('a', 'b'))
    p.add_argument('--root', type=Path, default=Path.cwd())
    p.add_argument('--archive', type=Path)
    p.add_argument('--commit')
    p.add_argument('--tree')
    p.add_argument('--digest')
    a = p.parse_args()
    root = a.root.resolve()
    if a.action == 'names':
        print('\n'.join(release_names(root, a.part)))
        return
    if a.action == 'static-names':
        if a.part != 'a':
            p.error('only producer a builds the static tools')
        print('\n'.join(STATIC))
        return
    if not a.archive or not all(re.fullmatch('[0-9a-f]{40}|[0-9a-f]{64}', x or '') for x in (a.commit, a.tree)):
        p.error('pack and unpack require an archive, commit and tested tree')
    try:
        if a.action == 'pack':
            print(pack(root, a.part, a.archive, a.commit, a.tree))
        else:
            unpack(root, a.part, a.archive, a.digest or '', a.commit, a.tree)
            print(f'PASS artifact-{a.part} digest={a.digest} tree={a.tree}')
    except (ValueError, OSError, tarfile.TarError) as ex:
        p.exit(1, f'FAIL linux-gauntlet artifact-{a.part}: {ex}\n')


if __name__ == '__main__':
    main()
