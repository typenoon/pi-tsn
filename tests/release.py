"""Offline release planning and packaging checks."""
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

spec = importlib.util.spec_from_file_location('release', Path(__file__).resolve().parents[1] / 'scripts/release.py')
release = importlib.util.module_from_spec(spec)
spec.loader.exec_module(release)


def published(tag, *, draft=False, prerelease=False):
    return {'tag_name': tag, 'draft': draft, 'prerelease': prerelease}


class ReleaseTest(unittest.TestCase):
    def test_versions(self):
        for bad in ['1', '01.2.3', 'v1.2.3', '1.2.3-rc.2', '1.2.3\nx=1', '../1.2.3', None]:
            with self.assertRaises(ValueError):
                release.version(bad)

    def test_first_run_and_existing_releases(self):
        self.assertTrue(release.needs_release('1.10.0', []))
        self.assertTrue(release.needs_release('1.10.0', [
            published('v1.9.9'), published('v2.0.0-rc', prerelease=True), published('v1.10.0', draft=True)]))
        self.assertFalse(release.needs_release('1.10.0', [published('v1.10.0')]))
        self.assertFalse(release.needs_release('1.10.0', [published('v1.11.0')]))

    def test_pagination(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / 'out'
            pages = [[published('v1.0.1')], [published('v1.0.2')]]
            with patch.dict(os.environ, GITHUB_OUTPUT=str(path)), \
                    patch.object(release, 'upstream', return_value='1.0.2'), \
                    patch.object(release.subprocess, 'check_output', return_value=json.dumps(pages)):
                release.plan()
            self.assertEqual('pi=1.0.2\nbuild=false\n', path.read_text())

    def test_compiler_checksum(self):
        with tempfile.TemporaryDirectory() as temp:
            dest = Path(temp) / 'tsn'
            def download(args, **kwargs):
                Path(args[-1]).write_bytes(b'invalid')
            with patch.object(release.subprocess, 'run', side_effect=download), self.assertRaises(ValueError):
                release.compiler('linux-x64', dest)
            self.assertFalse(dest.exists())

    def test_all_assets_required(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            expected = []
            for platform in sorted(release.TOOLS['assets']):
                with self.assertRaises(ValueError):
                    release.checksums('1.0.0', root)
                name = f'pi-tsn-1.0.0-{platform}.tar.gz'
                data = platform.encode()
                (root / name).write_bytes(data)
                expected.append(f'{hashlib.sha256(data).hexdigest()}  {name}\n')
            extra = root / 'unexpected'
            extra.touch()
            with self.assertRaises(ValueError):
                release.checksums('1.0.0', root)
            extra.unlink()
            release.checksums('1.0.0', root)
            self.assertEqual(''.join(expected), (root / 'SHA256SUMS').read_text())


if __name__ == '__main__':
    unittest.main()
