"""Tests for source-only mechanics. Real APK payload, signatures and Android require an integration test."""
import hashlib
import importlib
import json
import sys
import tempfile
import types
import unittest
import zipfile
from pathlib import Path

BASE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BASE))
# A bsdiff stub is sufficient to exercise add-only manifests and packaging tests.
# No production build is run with this stub.
try:
    import bsdiff4
except ImportError:
    sys.modules['bsdiff4'] = types.SimpleNamespace(patch=lambda source, patch: patch)

core = importlib.import_module('core')


def sha(data):
    return hashlib.sha256(data).hexdigest()


class SourceOnlyTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)

    def archive(self, path, files):
        with zipfile.ZipFile(path, 'w') as z:
            for name, data in files.items():
                z.writestr(name, data)

    def test_shell_embeds_correct_game_marker_removes_old_v1_signature(self):
        template = self.root / 'template.apk'
        self.archive(template, {
            'assets/bundled/game.apk': b'placeholder',
            'assets/bundled/game.version': b'placeholder-version',
            'classes.dex': b'prebuilt host',
            'META-INF/MANIFEST.MF': b'old signature manifest',
            'META-INF/CERT.RSA': b'old certificate',
        })
        guest = self.root / 'game.apk'
        guest.write_bytes(b'simulated guest APK bytes')
        out = self.root / 'unsigned.apk'
        core.make_shell(template, guest, out, lambda msg: None)
        with zipfile.ZipFile(out) as z:
            self.assertEqual(z.read('assets/bundled/game.apk'), guest.read_bytes())
            self.assertEqual(z.read('assets/bundled/game.version'), (sha(guest.read_bytes()) + '\n').encode())
            self.assertEqual(z.read('classes.dex'), b'prebuilt host')
            self.assertNotIn('META-INF/MANIFEST.MF', z.namelist())
            self.assertNotIn('META-INF/CERT.RSA', z.namelist())

    def test_shell_rejects_template_with_game_already_embedded(self):
        template = self.root / 'template.apk'
        self.archive(template, {
            'assets/bundled/game.apk': b'X' * 1001,
            'assets/bundled/game.version': b'Y',
        })
        guest = self.root / 'guest.apk'
        guest.write_bytes(b'guest')
        with self.assertRaises(core.PatcherError):
            core.make_shell(template, guest, self.root / 'out.apk', lambda msg: None)

    def test_add_only_delta_pipeline(self):
        source = self.root / 'original.apk'
        self.archive(source, {'a.txt': b'original'})
        stage1 = {
            'format': 'ktb-delta-v1',
            'source_sha256': sha(source.read_bytes()),
            'removed': ['a.txt'],
            'operations': [{'name': 'b.txt', 'type': 'add', 'file': 'payload/b.bin',
                            'target_sha256': sha(b'updated')}],
        }
        stage2 = {'format': 'ktb-delta-v1', 'removed': [], 'operations': []}
        payload = self.root / 'payload'
        payload.mkdir()
        self.archive(payload / core.STAGES[0], {
            'manifest.json': json.dumps(stage1).encode(), 'payload/b.bin': b'updated',
        })
        self.archive(payload / core.STAGES[1], {
            'manifest.json': json.dumps(stage2).encode(),
        })
        self.archive(payload / core.STAGES[2], {'manifest.json': json.dumps(stage2).encode()})
        old_hash, old_count = core.EXPECTED_ORIGINAL_SHA256, core.EXPECTED_FINAL_COUNT
        self.addCleanup(lambda: setattr(core, 'EXPECTED_ORIGINAL_SHA256', old_hash))
        self.addCleanup(lambda: setattr(core, 'EXPECTED_FINAL_COUNT', old_count))
        core.EXPECTED_ORIGINAL_SHA256 = sha(source.read_bytes())
        core.EXPECTED_FINAL_COUNT = 1
        output = self.root / 'game.apk'
        core.make_game(source, payload, output, lambda msg: None)
        with zipfile.ZipFile(output) as z:
            self.assertEqual(z.namelist(), ['b.txt'])
            self.assertEqual(z.read('b.txt'), b'updated')


if __name__ == '__main__':
    unittest.main()
