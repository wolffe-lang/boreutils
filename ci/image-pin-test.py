#!/usr/bin/env python3
"""The container images the Linux rows run in, held by one digest.

    ci/image-pin-test.py [--offline]

The identity, kill, timeout, root and cat rows run inside `ubuntu:24.04`, taken
by tag, so the util-linux, acl and libc they exercise would change whenever the
tag moves. Every reference now carries the digest in ci/images.pin. Each row
prints PASS or FAIL by name:

- images-pin-section: ci/images.pin names the ubuntu image with a tag and a digest.
- workflow-images-by-digest: every `ubuntu:24.04` in ci.yml and release-gate.yml
  is followed by the pinned digest; none is bare.
- tool-defaults-by-digest: the default image of killtest, idtest, inouttest,
  roottest and timeouttest is the pinned one.
- release-gate-same-images: release-gate.yml (generated from ci.yml) names the same
  image set as ci.yml.
- images-pin-real: the only row that sees the registry. The digest exists in Docker
  Hub's ubuntu repository. With no network it prints
  `SKIP images-pin-real reason=no-network`: not measured, never a pass; the
  summary says pin-measured=no and the exit is 3, unless --offline asked for
  the offline rows alone (exit 0, still pin-measured=no).

Ends with IMAGE-PIN-ROWS rows=N failed=M skipped=K pin-measured=yes|no.
Exit 0 all measured and green; 1 any FAIL; 3 a SKIP without --offline.
"""
import json
import re
import sys
import tempfile
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TOOLS = ('killtest', 'idtest', 'inouttest', 'roottest', 'timeouttest')
WORKFLOWS = ('ci.yml', 'release-gate.yml')


def pin():
    p = ROOT / 'ci' / 'images.pin'
    if not p.exists():
        return None
    for line in p.read_text().splitlines():
        w = line.split()
        if len(w) == 3 and w[0] == 'ubuntu':
            return {'tag': w[1], 'digest': w[2]}
    return None


def refs(text):
    """Every use of the image: the tag, and what follows it."""
    return re.findall(r'ubuntu:24\.04(@sha256:[0-9a-f]{64})?', text)


def row_section(work):
    p = pin()
    if p is None:
        return 'ci/images.pin has no ubuntu line'
    if p['tag'] != 'ubuntu:24.04' or not re.fullmatch(r'sha256:[0-9a-f]{64}', p['digest']):
        return 'malformed: %s %s' % (p['tag'], p['digest'])
    return ('', p['digest'][:19])


def row_workflows(work):
    p = pin()
    bad = []
    for name in WORKFLOWS:
        found = refs((ROOT / '.github' / 'workflows' / name).read_text())
        if not found:
            bad.append('%s names no image' % name)
        bare = sum(1 for f in found if not f)
        wrong = sum(1 for f in found if f and (p is None or f[1:] != p['digest']))
        if bare:
            bad.append('%s: %d bare ubuntu:24.04' % (name, bare))
        if wrong:
            bad.append('%s: %d other digests' % (name, wrong))
    if p is None:
        bad.append('no pin to compare with')
    return '; '.join(bad)


def row_tools(work):
    p = pin()
    bad = []
    for t in TOOLS:
        m = re.search(r'image = image or "(ubuntu:24\.04(?:@sha256:[0-9a-f]{64})?)"', (ROOT / 'tools' / t).read_text())
        if not m:
            bad.append('%s: no default image' % t)
        elif p is None or m[1] != p['tag'] + '@' + p['digest']:
            bad.append('%s: default %s' % (t, m[1]))
    return '; '.join(bad)


def row_same(work):
    a = refs((ROOT / '.github' / 'workflows' / 'ci.yml').read_text())
    b = refs((ROOT / '.github' / 'workflows' / 'release-gate.yml').read_text())
    return '' if set(a) == set(b) else 'ci.yml uses %s, release-gate.yml %s' % (sorted(set(a)), sorted(set(b)))


class Skip(Exception):
    pass


def row_real(work):
    p = pin()
    if p is None:
        return 'no pin to read'
    accept = ', '.join(['application/vnd.oci.image.index.v1+json', 'application/vnd.docker.distribution.manifest.list.v2+json',
                        'application/vnd.oci.image.manifest.v1+json', 'application/vnd.docker.distribution.manifest.v2+json'])
    try:
        tok = json.load(urllib.request.urlopen(
            'https://auth.docker.io/token?service=registry.docker.io&scope=repository:library/ubuntu:pull', timeout=30))['token']
        req = urllib.request.Request('https://registry-1.docker.io/v2/library/ubuntu/manifests/' + p['digest'], method='HEAD',
                                     headers={'Authorization': 'Bearer ' + tok, 'Accept': accept})
        try:
            urllib.request.urlopen(req, timeout=30)
        except urllib.error.HTTPError as e:
            return 'the digest %s is not in the registry (HTTP %d)' % (p['digest'], e.code)
    except urllib.error.HTTPError as e:
        return 'registry answered HTTP %d' % e.code
    except (urllib.error.URLError, OSError, TimeoutError):
        raise Skip('no-network')
    return ('', 'digest %s…' % p['digest'][7:19])


OFFLINE = [('images-pin-section', row_section), ('workflow-images-by-digest', row_workflows),
           ('tool-defaults-by-digest', row_tools), ('release-gate-same-images', row_same)]


def main():
    offline = '--offline' in sys.argv[1:]
    rows = OFFLINE + [('images-pin-real', row_real)]
    failed = skipped = 0
    measured = False
    for name, row in rows:
        if offline and name == 'images-pin-real':
            skipped += 1
            print('SKIP %s reason=offline-requested' % name, flush=True)
            continue
        with tempfile.TemporaryDirectory() as work:
            try:
                got = row(work)
            except Skip as e:
                skipped += 1
                print('SKIP %s reason=%s' % (name, e), flush=True)
                continue
            except Exception as e:
                got = '%s: %s' % (type(e).__name__, e)
        why, note = got if isinstance(got, tuple) else (got, '')
        if why:
            failed += 1
            print('FAIL %s %s' % (name, why), flush=True)
        else:
            if name == 'images-pin-real':
                measured = True
            print(('PASS %s %s' % (name, note)).rstrip(), flush=True)
    print('IMAGE-PIN-ROWS rows=%d failed=%d skipped=%d pin-measured=%s' % (len(rows), failed, skipped, 'yes' if measured else 'no'),
          flush=True)
    if failed:
        return 1
    return 0 if (measured or offline) else 3


if __name__ == '__main__':
    sys.exit(main())
