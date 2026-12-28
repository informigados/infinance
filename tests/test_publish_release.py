import hashlib
import json
import unittest
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from subprocess import CompletedProcess
from tempfile import TemporaryDirectory
from unittest.mock import patch

from scripts import publish_release


class PublishReleaseTest(unittest.TestCase):
    def setUp(self):
        self.folder = Path(self.enterContext(TemporaryDirectory()))
        self.assets = self.folder / 'assets'
        self.assets.mkdir()
        self.notes = self.folder / 'notes.md'
        self.notes.write_text('Notas da versão', encoding='utf-8')
        self.expected = {}
        for name in ('setup.exe', 'linux.deb', 'mac-arm.dmg', 'mac-intel.dmg', 'SHA256SUMS.txt'):
            contents = name.encode()
            (self.assets / name).write_bytes(contents)
            self.expected[name] = f'sha256:{hashlib.sha256(contents).hexdigest()}'

    def release(self, draft=True, omit=()):
        return {
            'id': 123, 'tag_name': 'v1.5.0', 'draft': draft, 'prerelease': False,
            'assets': [
                {'name': name, 'state': 'uploaded', 'digest': digest}
                for name, digest in self.expected.items() if name not in omit
            ],
        }

    def test_draft_reuses_matching_assets_and_retries_interrupted_upload(self):
        draft = self.release(omit=('mac-intel.dmg',))
        draft['assets'].append({'name': 'mac-intel.dmg', 'state': 'starter', 'digest': None})
        with (
            redirect_stdout(StringIO()),
            patch.object(publish_release, 'find_release', return_value=draft),
            patch.object(publish_release, 'latest_flag', return_value='--latest=false'),
            patch.object(publish_release, 'gh', side_effect=['', json.dumps(self.release()), '']) as gh,
        ):
            publish_release.publish('owner/repo', 'v1.5.0', self.assets, self.notes)
        self.assertEqual(gh.call_args_list[0].args, (
            'release', 'upload', 'v1.5.0', '--repo', 'owner/repo', '--clobber', str(self.assets / 'mac-intel.dmg'),
        ))
        self.assertEqual(gh.call_args.args[-2:], ('--draft=false', '--latest=false'))

    def test_published_release_is_idempotent_and_rejects_conflicting_files(self):
        published = self.release(draft=False)
        with (
            redirect_stdout(StringIO()),
            patch.object(publish_release, 'find_release', return_value=published),
            patch.object(publish_release, 'gh') as gh,
        ):
            publish_release.publish('owner/repo', 'v1.5.0', self.assets, self.notes)
            published['assets'][0]['digest'] = 'sha256:invalido'
            with self.assertRaisesRegex(ValueError, 'diverge'):
                publish_release.publish('owner/repo', 'v1.5.0', self.assets, self.notes)
        gh.assert_not_called()

    @patch('scripts.publish_release.subprocess.run')
    def test_latest_compares_versions_and_stops_on_api_failure(self, run):
        for tag, expected in [('v1.4.1', '--latest'), ('v1.19.0', '--latest=false')]:
            with self.subTest(tag=tag):
                run.return_value = CompletedProcess([], 0, json.dumps({'tag_name': tag}), '')
                self.assertEqual(publish_release.latest_flag('owner/repo', (1, 5, 0)), expected)
        run.return_value = CompletedProcess([], 1, '', 'gh: Not Found (HTTP 404)')
        self.assertEqual(publish_release.latest_flag('owner/repo', (1, 5, 0)), '--latest')
        run.return_value = CompletedProcess([], 1, '', 'gh: Too Many Requests (HTTP 429)')
        with self.assertRaises(RuntimeError):
            publish_release.latest_flag('owner/repo', (1, 5, 0))
