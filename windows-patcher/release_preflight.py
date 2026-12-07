#!/usr/bin/env python3
"""Read-only validation of the locally assembled KTB Windows patcher payload.

Usage: python release_preflight.py --payload path/to/payload [--original boss_v2.64.apk]
Does not read or print game contents. Does not build, sign or modify APKs.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
import zipfile
from pathlib import Path

ORIGINAL_SHA256 = '36f55cda0cb37e6d6f4f36b177bd0f17c72878eecb64fd23ad62a4593e236b6d'
STAGES = ('01_compatibility.delta.zip', '02_localization.delta.zip', '03_offline_store.delta.zip')


def validate_zip(path: Path) -> zipfile.ZipFile:
    if not path.is_file():
        raise RuntimeError(f'Missing: {path}')
    z = zipfile.ZipFile(path)
    names = z.namelist()
    if len(names) != len(set(names)):
        z.close()
        raise RuntimeError(f'Duplicate entries: {path}')
    broken = z.testzip()
    if broken is not None:
        z.close()
        raise RuntimeError(f'Corrupt archive {path.name}: {broken}')
    return z


def preflight(payload: Path, original: Path | None) -> None:
    template = payload / 'template.apk'
    with validate_zip(template) as z:
        names = set(z.namelist())
        required = {'assets/bundled/game.apk', 'assets/bundled/game.version'}
        if not required <= names:
            raise RuntimeError('Template is missing game.apk or game.version')
        if len(z.read('assets/bundled/game.apk')) > 1000:
            raise RuntimeError('Template contains a game but must be empty')
        print(f'PASS template: {len(names)} entries; bundled game is empty')

    for index, stage in enumerate(STAGES):
        with validate_zip(payload / stage) as z:
            manifest = json.loads(z.read('manifest.json'))
            if manifest.get('format') != 'ktb-delta-v1':
                raise RuntimeError(f'Invalid format: {stage}')
            if index == 0 and manifest.get('source_sha256') != ORIGINAL_SHA256:
                raise RuntimeError(f'Patch {stage} does not match the expected original APK')
            ops = manifest.get('operations')
            removed = manifest.get('removed')
            if not isinstance(ops, list) or not isinstance(removed, list):
                raise RuntimeError(f'Invalid manifest.json structure: {stage}')
            names = set(z.namelist())
            for op in ops:
                if op.get('type') not in ('patch', 'add') or op.get('file') not in names:
                    raise RuntimeError(f'Invalid operation in {stage}: {op}')
                if not op.get('name') or len(op.get('target_sha256', '')) != 64:
                    raise RuntimeError(f'Missing SHA-256 or filename in {stage}')
            print(f'PASS {stage}: {len(ops)} operations; {len(removed)} deletions')

    if original:
        if not original.is_file():
            raise RuntimeError(f'Original APK not found: {original}')
        h = hashlib.sha256()
        with original.open('rb') as stream:
            for chunk in iter(lambda: stream.read(1024 * 1024), b''):
                h.update(chunk)
        if h.hexdigest() != ORIGINAL_SHA256:
            raise RuntimeError(f'Original APK has an unexpected SHA-256: {h.hexdigest()}')
        print('PASS original APK SHA-256')

    print('PASS preflight. The generated APK has not yet been built and tested on Android.')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--payload', type=Path, required=True)
    parser.add_argument('--original', type=Path)
    args = parser.parse_args()
    try:
        preflight(args.payload, args.original)
    except (RuntimeError, OSError, ValueError, KeyError, zipfile.BadZipFile) as exc:
        print(f'FAIL: {exc}', file=sys.stderr)
        sys.exit(1)
