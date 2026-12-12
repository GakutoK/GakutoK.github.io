"""Exercise cleanup and actual Git hooks with synthetic metadata in temporary repos."""
import base64
import hashlib
import os
from pathlib import Path
import shutil
import struct
import subprocess
import tempfile
import unittest
import zlib

ROOT = Path(__file__).resolve().parents[1]


def segment(marker, payload):
    return bytes((255, marker)) + struct.pack('>H', len(payload) + 2) + payload


def jpeg(dirty=False, pixels=b'\x10\x20\xff\x00\x30'):
    orientation = b'Exif\0\0II\x2a\0\x08\0\0\0\x01\0' + struct.pack('<HHIHHI', 274, 3, 1, 8, 0, 0)
    if dirty:
        # Orientation and a GPS IFD; the only GPS field is a synthetic version tag.
        exif = b'Exif\0\0II\x2a\0\x08\0\0\0\x02\0'
        exif += struct.pack('<HHIHH', 274, 3, 1, 8, 0)
        exif += struct.pack('<HHII', 34853, 4, 1, 38) + struct.pack('<I', 0)
        exif += b'\x01\0' + struct.pack('<HHI', 0, 1, 4) + b'\x02\x03\0\0' + struct.pack('<I', 0)
    else:
        exif = orientation
    content = b'\xff\xd8' + segment(0xE1, exif)
    content += segment(0xE2, b'ICC_PROFILE\0\x01\x01SYNTHETIC_COLOR_PROFILE')
    if dirty:
        content += segment(0xE1, b'http://ns.adobe.com/xap/1.0/\0SYNTHETIC_PRIVATE_METADATA')
        content += segment(0xED, b'Photoshop 3.0\0SYNTHETIC_IPTC')
    return content + b'\xff\xda\x00\x02' + pixels + b'\xff\xd9'


def png_chunk(kind, payload):
    return struct.pack('>I', len(payload)) + kind + payload + struct.pack('>I', zlib.crc32(kind + payload))


def png(dirty=False):
    image = base64.b64decode('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+aJO8AAAAASUVORK5CYII=')
    if dirty:
        image = image[:-12] + png_chunk(b'tEXt', b'Comment\0SYNTHETIC_PRIVATE_METADATA') + image[-12:]
    return image


class PublicAssetsTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix='portfolio-metadata-tests-')
        self.root = Path(self.temporary.name)
        for name in ('scripts', '.githooks'):
            shutil.copytree(ROOT / name, self.root / name, ignore=shutil.ignore_patterns('__pycache__'))
        shutil.copy2(ROOT / '.gitignore', self.root / '.gitignore')
        (self.root / 'public/photo').mkdir(parents=True)
        for hook in (self.root / '.githooks').iterdir():
            hook.chmod(0o755)
        self.git('init', '-b', 'main')
        self.git('config', 'user.name', 'Metadata Test')
        self.git('config', 'user.email', 'metadata@example.invalid')
        self.git('config', 'core.hooksPath', '.githooks')

    def tearDown(self):
        self.temporary.cleanup()

    def run_command(self, args, data=None, check=True, env=None):
        result = subprocess.run(args, cwd=self.root, input=data, capture_output=True, env=env)
        if check and result.returncode:
            self.fail(result.stdout.decode(errors='replace') + result.stderr.decode(errors='replace'))
        return result

    def git(self, *args, **kwargs):
        return self.run_command(['git', *args], **kwargs)

    def cleanup(self, *args, **kwargs):
        return self.run_command(['python3', 'scripts/check-public-assets.py', *args], **kwargs)

    def test_removes_metadata_preserves_compressed_content_orientation_and_originals(self):
        for name, original, clean in [('photo.jpg', jpeg(True), jpeg()), ('photo.png', png(True), png())]:
            path = self.root / 'public/photo' / name
            path.write_bytes(original)
            self.assertNotEqual(self.cleanup(check=False).returncode, 0)
            self.cleanup('--sanitize')
            self.assertEqual(path.read_bytes(), clean)
            backup = self.root / '.local-artifacts/image-originals' / hashlib.sha256(original).hexdigest() / name
            self.assertEqual(backup.read_bytes(), original)
            self.cleanup('--sanitize')
            self.assertEqual(path.read_bytes(), clean)

    def test_real_commit_cleans_index_without_staging_separate_working_image(self):
        path = self.root / 'public/photo/partial.jpg'
        path.write_bytes(jpeg(True, b'STAGED_PIXELS'))
        self.git('add', '.')
        path.write_bytes(jpeg(True, b'UNSTAGED_PIXELS'))
        self.git('commit', '-m', 'Commit a staged photo')
        committed = self.git('show', 'HEAD:public/photo/partial.jpg').stdout
        self.assertEqual(committed, jpeg(False, b'STAGED_PIXELS'))
        self.assertEqual(path.read_bytes(), jpeg(False, b'UNSTAGED_PIXELS'))
        files = self.git('ls-tree', '-r', '--name-only', 'HEAD').stdout.decode()
        self.assertNotIn('.local-artifacts/', files)

    def test_pre_push_catches_metadata_hidden_in_earlier_outgoing_commit(self):
        path = self.root / 'public/photo/history.jpg'
        path.write_bytes(jpeg(True))
        self.git('add', '.')
        self.git('-c', 'core.hooksPath=/dev/null', 'commit', '-m', 'Unsafe synthetic history')
        path.write_bytes(jpeg())
        self.git('add', 'public/photo/history.jpg')
        self.git('commit', '-m', 'Later cleanup')
        sha = self.git('rev-parse', 'HEAD').stdout.decode().strip()
        update = f'refs/heads/main {sha} refs/heads/main {"0" * 40}\n'.encode()
        result = self.run_command(['.githooks/pre-push'], data=update, check=False)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn(b'outgoing commit', result.stdout)
        self.assertNotIn(b'SYNTHETIC_PRIVATE_METADATA', result.stdout)

    def test_clean_history_pushes_and_ref_deletion_is_allowed(self):
        (self.root / 'public/photo/clean.jpg').write_bytes(jpeg())
        self.git('add', '.')
        self.git('commit', '-m', 'Clean history')
        sha = self.git('rev-parse', 'HEAD').stdout.decode().strip()
        update = f'refs/heads/main {sha} refs/heads/main {"0" * 40}\n'.encode()
        self.run_command(['.githooks/pre-push'], data=update)
        deletion = f'(delete) {"0" * 40} refs/heads/old {sha}\n'.encode()
        self.run_command(['.githooks/pre-push'], data=deletion)

    def test_unsupported_photo_and_accidentally_staged_original_are_blocked(self):
        path = self.root / 'public/photo/unsupported.heic'
        path.write_bytes(b'SYNTHETIC_UNSUPPORTED_IMAGE')
        self.assertNotEqual(self.cleanup('--sanitize', check=False).returncode, 0)
        path.unlink()
        private = self.root / '.local-artifacts/private.txt'
        private.parent.mkdir()
        private.write_text('SYNTHETIC_LOCAL_ORIGINAL')
        self.git('add', '-f', '.local-artifacts/private.txt')
        result = self.git('commit', '-m', 'Must fail', check=False)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn(b'backups must not be committed', result.stdout + result.stderr)

    def test_finder_metadata_is_moved_outside_public(self):
        path = self.root / 'public/.DS_Store'
        path.write_bytes(b'SYNTHETIC_FINDER_METADATA')
        self.cleanup('--sanitize')
        self.assertFalse(path.exists())
        self.assertEqual(len(list((self.root / '.local-artifacts/image-originals').glob('*/.DS_Store'))), 1)

    def test_git_push_is_stopped_before_unsafe_objects_reach_the_remote(self):
        remote = self.root / '.local-artifacts/remote.git'
        remote.parent.mkdir()
        self.git('init', '--bare', str(remote))
        (self.root / 'public/photo/history.jpg').write_bytes(jpeg(True))
        self.git('add', '.')
        self.git('-c', 'core.hooksPath=/dev/null', 'commit', '-m', 'Unsafe synthetic history')
        result = self.git('push', str(remote), 'main', check=False)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn(b'outgoing commit', result.stdout + result.stderr)
        result = self.git('--git-dir', str(remote), 'rev-parse', '--verify', 'refs/heads/main', check=False)
        self.assertNotEqual(result.returncode, 0)

    def test_installer_preserves_a_custom_hooks_path(self):
        self.git('config', 'core.hooksPath', 'my-existing-hooks')
        result = self.run_command(['node', 'scripts/install-git-hooks.mjs'], check=False, env={**os.environ, 'CI': ''})
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(self.git('config', '--get', 'core.hooksPath').stdout.strip(), b'my-existing-hooks')


if __name__ == '__main__':
    unittest.main()
