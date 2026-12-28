import io
import json
import unittest
from unittest.mock import patch
from urllib.error import HTTPError

from core.updates import LATEST_RELEASE_API, check_for_update


class ReleaseCheckTest(unittest.TestCase):
    @patch('core.updates.urlopen')
    def test_stable_release_versions_compare_numerically(self, fetch):
        for tag, state in [('v1.10.0', 'available'), ('1.2.0', 'up_to_date'), ('v1.1.0', 'ahead')]:
            with self.subTest(tag=tag):
                fetch.return_value = io.BytesIO(json.dumps({
                    'tag_name': tag,
                    'html_url': 'https://example.invalid/ignored',
                }).encode())
                result = check_for_update('1.2.0')
                self.assertEqual(result.state, state)
                self.assertEqual(result.latest_version, tag.lstrip('v'))
                if state == 'available':
                    self.assertEqual(result.release_url, 'https://github.com/informigados/infinance/releases/tag/v1.10.0')
                else:
                    self.assertIsNone(result.release_url)
        self.assertEqual(fetch.call_args.args[0].full_url, LATEST_RELEASE_API)
        self.assertEqual(fetch.call_args.kwargs['timeout'], 4)

    @patch('core.updates.fetch_latest_page_tag', side_effect=TimeoutError)
    @patch('core.updates.urlopen')
    def test_absent_unsuitable_and_unavailable_releases(self, fetch, fallback):
        for code, state in [(404, 'no_release'), (403, 'unavailable'), (503, 'unavailable')]:
            with self.subTest(code=code):
                fetch.side_effect = HTTPError(LATEST_RELEASE_API, code, '', {}, None)
                self.assertEqual(check_for_update('1.2.0').state, state)
        fetch.side_effect = TimeoutError
        self.assertEqual(check_for_update('1.2.0').state, 'unavailable')
        fetch.side_effect = None
        for payload, state in [
            (b'{"tag_name":"v1.3.0-rc.1","prerelease":true}', 'no_release'),
            (b'{"tag_name":"v1.3.0","draft":true}', 'no_release'),
            (b'{"tag_name":"v1.3.0/invalid"}', 'unavailable'),
            (b'{}', 'unavailable'),
            (b'not JSON', 'unavailable'),
        ]:
            with self.subTest(payload=payload):
                fetch.return_value = io.BytesIO(payload)
                self.assertEqual(check_for_update('1.2.0').state, state)

    @patch('core.updates.urlopen')
    def test_api_rate_limit_uses_official_release_page(self, fetch):
        from unittest.mock import MagicMock

        page = MagicMock()
        page.__enter__.return_value.geturl.return_value = (
            'https://github.com/informigados/infinance/releases/tag/v1.4.0'
        )
        fetch.side_effect = [HTTPError(LATEST_RELEASE_API, 429, '', {}, None), page]
        update = check_for_update('1.3.0')
        self.assertEqual((update.state, update.latest_version), ('available', '1.4.0'))
        self.assertEqual(fetch.call_args.args[0].full_url, 'https://github.com/informigados/infinance/releases/latest')
