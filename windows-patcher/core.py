"""Kick the Boss patcher core - Windows offline build from an owned APK.

No copyrighted game files are included with this source release.
"""
from __future__ import annotations

import copy
import hashlib
import json
import os
import re
import secrets
import shutil
import subprocess
import sys
import tempfile
import zipfile
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Callable

import bsdiff4
from ktb_zip_opt import write_optimized_game

EXPECTED_ORIGINAL_SHA256 = '36f55cda0cb37e6d6f4f36b177bd0f17c72878eecb64fd23ad62a4593e236b6d'
EXPECTED_FINAL_COUNT = 1353
STAGES = ('01_compatibility.delta.zip', '02_localization.delta.zip', '03_offline_store.delta.zip')
Progress = Callable[[str], None]


class PatcherError(RuntimeError):
    """Recoverable build error shown to the user."""


def bundle_path(*parts: str) -> Path:
    base = Path(getattr(sys, '_MEIPASS', Path(__file__).resolve().parent))
    return base.joinpath(*parts)


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def run(cmd: list[str], report: Progress, *, label: str) -> None:
    report(label)
    options: dict = {}
    if sys.platform == 'win32':
        options['creationflags'] = getattr(subprocess, 'CREATE_NO_WINDOW', 0)
    proc = subprocess.run(
        [str(x) for x in cmd], stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT, text=True, encoding='utf-8',
        errors='replace', **options
    )
    if proc.returncode:
        raise PatcherError(f'{label}: exit code {proc.returncode}\n{proc.stdout[-4500:]}')
    last = proc.stdout.strip().splitlines()
    if last:
        report(last[-1][-300:])


def validate_original(source: Path) -> None:
    if not source.is_file():
        raise PatcherError(f'Original APK not found: {source}')
    h = hashlib.sha256()
    with source.open('rb') as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b''):
            h.update(chunk)
    actual = h.hexdigest()
    if actual != EXPECTED_ORIGINAL_SHA256:
        raise PatcherError(
            'Unsupported original APK. The verified build of '
            'Kick the Boss 2.64 is required.\n'
            f'Expected SHA-256: {EXPECTED_ORIGINAL_SHA256}\n'
            f'Actual SHA-256:   {actual}'
        )


def load_zip(source: Path) -> dict[str, bytes]:
    with zipfile.ZipFile(source) as z:
        if z.testzip() is not None:
            raise PatcherError(f'Corrupt ZIP/APK: {source.name}')
        names = z.namelist()
        if len(names) != len(set(names)):
            raise PatcherError(f'Duplicate ZIP entries: {source.name}')
        return {name: z.read(name) for name in names}


def make_game(original: Path, delta_dir: Path, output: Path, report: Progress) -> None:
    validate_original(original)
    files = load_zip(original)
    report('Original APK: SHA-256 verified.')

    for number, filename in enumerate(STAGES, 1):
        delta = delta_dir / filename
        if not delta.is_file():
            raise PatcherError(f'Missing patch: {delta}')
        with zipfile.ZipFile(delta) as z:
            if z.testzip() is not None:
                raise PatcherError(f'Corrupt patch: {filename}')
            manifest = json.loads(z.read('manifest.json'))
            if manifest.get('format') != 'ktb-delta-v1':
                raise PatcherError(f'Unknown patch format: {filename}')
            if number == 1 and manifest.get('source_sha256') != EXPECTED_ORIGINAL_SHA256:
                raise PatcherError('The compatibility patch is intended for a different APK')
            for name in manifest['removed']:
                if name not in files:
                    raise PatcherError(f'File to remove not found: {name}')
                del files[name]
            for op in manifest['operations']:
                name, operation = op['name'], op['type']
                payload = z.read(op['file'])
                if operation == 'patch':
                    if name not in files or digest(files[name]) != op['source_sha256']:
                        raise PatcherError(f'Source file checksum mismatch: {name}')
                    result = bsdiff4.patch(files[name], payload)
                elif operation == 'add':
                    if name in files:
                        raise PatcherError(f'File already exists in APK: {name}')
                    result = payload
                else:
                    raise PatcherError(f'Unknown operation: {operation}')
                if digest(result) != op['target_sha256']:
                    raise PatcherError(f'Patched file verification failed: {name}')
                files[name] = result
        report(f'Patch {number}/{len(STAGES)} applied: {len(files)} files.')

    if len(files) != EXPECTED_FINAL_COUNT:
        raise PatcherError(f'Unexpected file count: {len(files)} instead of {EXPECTED_FINAL_COUNT}')

    write_optimized_game(original, files, output, report)
    with zipfile.ZipFile(output) as z:
        if z.testzip() is not None:
            raise PatcherError('Generated game.apk is corrupt')
    report('Game files rebuilt and verified.')


V1_SIGNATURE = re.compile(r'^META-INF/(MANIFEST\.MF|[^/]+\.(SF|RSA|DSA|EC))$', re.I)


def make_shell(template: Path, game: Path, output: Path, report: Progress) -> None:
    game_bytes = game.read_bytes()
    replacements = {
        'assets/bundled/game.apk': game_bytes,
        'assets/bundled/game.version': (digest(game_bytes) + '\n').encode('ascii'),
    }
    with zipfile.ZipFile(template) as src:
        if src.testzip() is not None:
            raise PatcherError('ZettaBridge template is corrupt')
        archive_names = src.namelist()
        names = set(archive_names)
        if len(archive_names) != len(names):
            raise PatcherError('ZettaBridge template contains duplicate entries')
        if not replacements.keys() <= names:
            raise PatcherError('Template is missing assets/bundled/game.apk or game.version')
        if len(src.read('assets/bundled/game.apk')) > 1000:
            raise PatcherError('Template is not empty: it already contains a game')
        with zipfile.ZipFile(output, 'w', allowZip64=True) as dst:
            for info in src.infolist():
                if V1_SIGNATURE.fullmatch(info.filename):
                    continue
                content = replacements.get(info.filename)
                if content is None:
                    content = src.read(info.filename)
                new_info = copy.copy(info)
                new_info.extra = b''
                if info.filename == 'assets/bundled/game.apk':
                    new_info.compress_type = zipfile.ZIP_STORED
                dst.writestr(new_info, content)
    with zipfile.ZipFile(output) as z:
        if z.testzip() is not None:
            raise PatcherError('Generated ZettaBridge APK is corrupt')
        if z.read('assets/bundled/game.version') != replacements['assets/bundled/game.version']:
            raise PatcherError('Bundled game SHA-256 mismatch')
    report('Game APK embedded in the ZettaBridge wrapper.')


def appdata_dir() -> Path:
    base = os.environ.get('LOCALAPPDATA')
    return (Path(base) if base else Path.home() / '.local' / 'share') / 'KTBPatcher'


def get_or_create_signer(report: Progress) -> tuple[Path, Path]:
    """Maintain a separate personal signing identity across future builds."""
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import rsa
    from cryptography.hazmat.primitives.serialization import pkcs12
    from cryptography.x509.oid import NameOID

    directory = appdata_dir()
    directory.mkdir(parents=True, exist_ok=True)
    keystore = directory / 'signing.p12'
    passwd = directory / 'signing-password.txt'

    if keystore.exists() != passwd.exists():
        raise PatcherError(
            'Part of the signing credentials is missing. A new key cannot be created automatically: '
            'updates to the existing game would no longer install. '
            'Restore signing.p12 and signing-password.txt from your backup.'
        )
    if not keystore.exists():
        report('Creating your personal signing key (first run)…')
        password = secrets.token_urlsafe(36)
        key = rsa.generate_private_key(public_exponent=65537, key_size=3072)
        name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, 'KTB Personal Signer')])
        now = datetime.now(timezone.utc)
        cert = (
            x509.CertificateBuilder()
            .subject_name(name).issuer_name(name)
            .public_key(key.public_key())
            .serial_number(x509.random_serial_number())
            .not_valid_before(now - timedelta(days=1))
            .not_valid_after(now + timedelta(days=365 * 25))
            .sign(key, hashes.SHA256())
        )
        keystore_bytes = pkcs12.serialize_key_and_certificates(
            b'ktb', key, cert, None,
            serialization.BestAvailableEncryption(password.encode('ascii'))
        )
        # Keep the password, since apksigner reads it from a file. Do not distribute either file.
        keystore.write_bytes(keystore_bytes)
        passwd.write_text(password + '\n', encoding='ascii')
        report('Signing key created. Back up the KTBPatcher folder.')
    return keystore, passwd


def build(original: Path, output: Path, report: Progress = print, *,
          payload: Path | None = None, tools: Path | None = None) -> None:
    payload = payload or bundle_path('payload')
    tools = tools or bundle_path('tools')
    template = payload / 'template.apk'
    if not template.is_file():
        raise PatcherError(f'Missing wrapper template.apk: {template}')
    java = tools / 'jre' / 'bin' / ('java.exe' if os.name == 'nt' else 'java')
    align = tools / ('zipalign.exe' if os.name == 'nt' else 'zipalign')
    signer = tools / 'apksigner.jar'
    for path in (java, align, signer):
        if not path.is_file():
            raise PatcherError(f'Missing tool: {path}')

    validate_original(original)
    if output.resolve() == original.resolve():
        raise PatcherError('Cannot overwrite the original APK')
    output.parent.mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory(prefix='ktb-patcher-') as workspace:
        temp = Path(workspace)
        game = temp / 'game.apk'
        unsigned = temp / 'unsigned.apk'
        aligned = temp / 'aligned.apk'
        signed = temp / 'signed.apk'

        report('Step 1/4 - applying compatibility and localization patches')
        make_game(original, payload, game, report)
        report('Step 2/4 - building the ZettaBridge wrapper')
        make_shell(template, game, unsigned, report)
        report('Step 3/4 - aligning the APK')
        run([str(align), '-P', '16', '-f', '4', str(unsigned), str(aligned)],
            report, label='zipalign')
        report('Step 4/4 - signing the APK')
        keystore, passwd = get_or_create_signer(report)
        cmd = [
            str(java), '-jar', str(signer), 'sign',
            '--ks', str(keystore), '--ks-type', 'PKCS12', '--ks-key-alias', 'ktb',
            '--ks-pass', 'file:' + str(passwd),
            '--key-pass', 'file:' + str(passwd),
            '--out', str(signed), str(aligned),
        ]
        run(cmd, report, label='apksigner sign')
        run([str(java), '-jar', str(signer), 'verify', '--verbose', str(signed)],
            report, label='apksigner verify')
        run([str(align), '-c', '-P', '16', '4', str(signed)],
            report, label='zipalign verify')
        # Atomic publication: never leave a truncated APK at the destination if copying fails.
        # The staging file must be on the same volume as the destination for os.replace().
        staged_output: Path | None = None
        try:
            with tempfile.NamedTemporaryFile(
                prefix='.ktb-patcher-', suffix='.apk', dir=output.parent,
                delete=False
            ) as staging_file:
                staged_output = Path(staging_file.name)
                with signed.open('rb') as source_file:
                    shutil.copyfileobj(source_file, staging_file, length=1024 * 1024)
                staging_file.flush()
                os.fsync(staging_file.fileno())
            os.replace(staged_output, output)
            staged_output = None
        finally:
            if staged_output is not None:
                staged_output.unlink(missing_ok=True)

    report('DONE: ' + str(output))
