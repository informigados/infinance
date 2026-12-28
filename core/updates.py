import json
import logging
import re
from dataclasses import dataclass
from http.client import HTTPException
from urllib.error import HTTPError
from urllib.request import Request, urlopen


RELEASES_URL = 'https://github.com/informigados/infinance/releases'
LATEST_RELEASE_API = 'https://api.github.com/repos/informigados/infinance/releases/latest'
VERSION_TAG = re.compile(r'v?((?:0|[1-9][0-9]{0,5})\.(?:0|[1-9][0-9]{0,5})\.(?:0|[1-9][0-9]{0,5}))')
MAX_RESPONSE_BYTES = 512 * 1024
LATEST_RELEASE_PAGE = f'{RELEASES_URL}/latest'


@dataclass(frozen=True)
class UpdateCheck:
    state: str
    latest_version: str | None = None
    release_url: str | None = None


def fetch_latest_tag() -> str | None:
    query = Request(LATEST_RELEASE_API, headers={
        'Accept': 'application/vnd.github+json',
        'User-Agent': 'INFinance',
    })
    with urlopen(query, timeout=4) as response:
        payload = response.read(MAX_RESPONSE_BYTES + 1)
    if len(payload) > MAX_RESPONSE_BYTES:
        raise ValueError('Resposta da API excedeu o limite.')
    release = json.loads(payload)
    if not isinstance(release, dict):
        raise ValueError('Resposta da API inválida.')
    if release.get('draft') or release.get('prerelease'):
        return None
    tag = release.get('tag_name')
    if not isinstance(tag, str) or not VERSION_TAG.fullmatch(tag):
        raise ValueError('A API não informou uma tag estável válida.')
    return tag


def fetch_latest_page_tag() -> str | None:
    query = Request(LATEST_RELEASE_PAGE, headers={'User-Agent': 'INFinance'})
    with urlopen(query, timeout=4) as response:
        page = response.geturl()
    if page == RELEASES_URL:
        return None
    prefix = f'{RELEASES_URL}/tag/'
    if not page.startswith(prefix) or not VERSION_TAG.fullmatch(tag := page[len(prefix):]):
        raise ValueError('O GitHub não retornou uma página de release estável.')
    return tag


def check_for_update(installed_version: str) -> UpdateCheck:
    installed = VERSION_TAG.fullmatch(installed_version)
    if not installed:
        return UpdateCheck('unavailable')
    api_missing = False
    try:
        tag = fetch_latest_tag()
    except (OSError, HTTPException, ValueError) as api_error:
        if isinstance(api_error, HTTPError):
            api_missing = api_error.code == 404
            api_error.close()
        try:
            tag = fetch_latest_page_tag()
        except (OSError, HTTPException, ValueError) as page_error:
            if isinstance(page_error, HTTPError):
                page_error.close()
            if api_missing:
                return UpdateCheck('no_release')
            logging.getLogger(__name__).warning(
                'Consulta de atualização falhou (API: %s, releases: %s).',
                type(api_error).__name__, type(page_error).__name__,
            )
            return UpdateCheck('unavailable')
    if tag is None:
        return UpdateCheck('no_release')

    latest_version = tag.removeprefix('v')
    latest_parts = tuple(map(int, latest_version.split('.')))
    installed_parts = tuple(map(int, installed[1].split('.')))
    if latest_parts > installed_parts:
        return UpdateCheck('available', latest_version, f'{RELEASES_URL}/tag/{tag}')
    return UpdateCheck('ahead' if installed_parts > latest_parts else 'up_to_date', latest_version)
