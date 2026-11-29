#!/usr/bin/env python3
"""Verify current wheel/zipapp byte identity, checksums and isolated startup."""
from __future__ import annotations

import hashlib
from pathlib import Path, PurePosixPath
import os
import subprocess
import sys
import tempfile
import tarfile
import tomllib
import venv
import zipfile

ROOT = Path(__file__).resolve().parents[1]
VERSION = tomllib.loads((ROOT / 'pyproject.toml').read_text(encoding='utf-8'))['project']['version']


def require(condition, message):
    if not condition:
        raise SystemExit(message)


def verify_manifest(names, read, manifest, exclude=()):
    expected = {}
    for line in manifest.decode('utf-8').splitlines():
        digest, name = line.split('  ', 1)
        require(name not in expected, f'Duplicate manifest entry: {name}')
        require(not PurePosixPath(name).is_absolute() and '..' not in PurePosixPath(name).parts,
                f'Unsafe manifest entry: {name}')
        expected[name] = digest
    require(set(expected) == set(names) - set(exclude), 'Manifest does not cover exactly the expected files')
    for name, digest in expected.items():
        require(hashlib.sha256(read(name)).hexdigest() == digest, f'Checksum mismatch: {name}')


def main():
    dist = ROOT / 'dist'
    wheels = list(dist.glob(f'leancontext-{VERSION}-*.whl'))
    require(len(wheels) == 1, 'Expected exactly one current-version wheel')
    wheel = wheels[0]
    pyz = dist / 'leancontext.pyz'
    bundle = dist / f'LeanContext-{VERSION}.zip'
    sdist = dist / f'leancontext-{VERSION}.tar.gz'
    files = [wheel, pyz, bundle] + ([sdist] if sdist.is_file() else [])
    verify_manifest([f.name for f in files], lambda name: (dist / name).read_bytes(),
                    (dist / 'SHA256SUMS-release.txt').read_bytes())
    source = {p.relative_to(ROOT).as_posix(): p.read_bytes()
              for p in (ROOT / 'leancontext').rglob('*.py') if '__pycache__' not in p.parts}
    for path in (wheel, pyz):
        with zipfile.ZipFile(path) as z:
            actual = {name for name in z.namelist() if name.startswith('leancontext/') and name.endswith('.py')}
            require(actual == set(source), f'Source module set differs in {path.name}')
            for name, content in source.items():
                require(z.read(name) == content, f'Package source differs in {path.name}: {name}')
    if sdist.is_file():
        prefix=f'leancontext-{VERSION}/'
        with tarfile.open(sdist,'r:gz') as tar:
            members=tar.getmembers()
            require(all(m.name==prefix.rstrip('/') or m.name.startswith(prefix) for m in members),'Unexpected sdist prefix')
            require(all(m.isfile() or m.isdir() for m in members),'Unexpected special sdist member')
            actual={m.name[len(prefix):]:m for m in members
                    if m.isfile() and m.name.startswith(prefix+'leancontext/') and m.name.endswith('.py')}
            require(set(actual)==set(source),'Source module set differs in sdist')
            for name,content in source.items():
                stream=tar.extractfile(actual[name])
                require(stream is not None and stream.read()==content,f'Source differs in sdist: {name}')
    with zipfile.ZipFile(bundle) as z:
        prefix = f'leancontext-{VERSION}/'
        require(all(name.startswith(prefix) for name in z.namelist()), 'Unexpected bundle prefix')
        names = [name[len(prefix):] for name in z.namelist() if not name.endswith('/')]
        verify_manifest(names, lambda name: z.read(prefix + name),
                        z.read(prefix + 'SHA256SUMS'), exclude=('SHA256SUMS',))
        require(z.read(prefix + 'leancontext.pyz') == pyz.read_bytes(), 'Bundled zipapp mismatch')
        require(z.read(prefix + 'wheels/' + wheel.name) == wheel.read_bytes(), 'Bundled wheel mismatch')
    with tempfile.TemporaryDirectory(prefix='leancontext-verify-') as tmp:
        root = Path(tmp)
        env = dict(os.environ)
        env.pop('PYTHONPATH', None)
        env['PYTHONUTF8'] = '1'
        venv.EnvBuilder(with_pip=True).create(root / 'venv')
        python = root / 'venv' / ('Scripts/python.exe' if os.name == 'nt' else 'bin/python')
        subprocess.run([str(python), '-m', 'pip', 'install', '--no-index', '--no-deps', str(wheel)],
                       check=True, cwd=root, env=env)
        for launcher in ([str(python), '-I', '-m', 'leancontext'], [str(python), '-I', str(pyz)]):
            version = subprocess.check_output(launcher + ['--version'], text=True, cwd=root, env=env)
            require(VERSION in version, 'Incorrect packaged version')
            subprocess.run(launcher + ['doctor', '--canary'], check=True, cwd=root, env=env)
    print(f'Verified wheel, zipapp, bundle, optional sdist, checksums and isolated startup for {VERSION}')


if __name__ == '__main__':
    main()
