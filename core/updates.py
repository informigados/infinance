import json
import re
from dataclasses import dataclass
from http.client import HTTPException
from urllib.error import HTTPError
from urllib.request import Request, urlopen


RELEASES_URL = 'https://github.com/informigados/infinance/releases'
LATEST_RELEASE_API = 'https://api.github.com/repos/informigados/infinance/releases/latest'
VERSION_TAG = re.compile(r'v?((?:0|[1-9][0-9]{0,5})\.(?:0|[1-9][0-9]{0,5})\.(?:0|[1-9][0-9]{0,5}))')
MAX_RESPONSE_BYTES = 512 * 1024


@dataclass(frozen=True)
class UpdateCheck:
    state: str
    latest_version: str | None = None
    release_url: str | None = None


def check_for_update(installed_version: str) -> UpdateCheck:
    query = Request(LATEST_RELEASE_API, headers={
        'Accept': 'application/vnd.github+json',
        'User-Agent': 'INFinance',
    })
    try:
        with urlopen(query, timeout=4) as response:
            payload = response.read(MAX_RESPONSE_BYTES + 1)
        if len(payload) > MAX_RESPONSE_BYTES:
            return UpdateCheck('unavailable')
        release = json.loads(payload)
    except HTTPError as error:
        error.close()
        return UpdateCheck('no_release' if error.code == 404 else 'unavailable')
    except (OSError, HTTPException, ValueError):
        return UpdateCheck('unavailable')

    if not isinstance(release, dict):
        return UpdateCheck('unavailable')
    if release.get('draft') or release.get('prerelease'):
        return UpdateCheck('no_release')
    tag = release.get('tag_name')
    latest = VERSION_TAG.fullmatch(tag) if isinstance(tag, str) else None
    installed = VERSION_TAG.fullmatch(installed_version)
    if not latest or not installed:
        return UpdateCheck('unavailable')

    latest_version = latest[1]
    latest_parts = tuple(map(int, latest_version.split('.')))
    installed_parts = tuple(map(int, installed[1].split('.')))
    if latest_parts > installed_parts:
        return UpdateCheck('available', latest_version, f'{RELEASES_URL}/tag/{tag}')
    return UpdateCheck('ahead' if installed_parts > latest_parts else 'up_to_date', latest_version)
