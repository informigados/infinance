import os
import secrets
from tempfile import TemporaryDirectory


def configure_test_data():
    os.environ['INFINANCE_DATA_DIR'] = TEST_DATA.name
    os.environ['INFINANCE_ADMIN_USER'] = 'admin'
    os.environ['INFINANCE_ADMIN_PASSWORD'] = TEST_PASSWORD
    os.environ['INFINANCE_ADMIN_EMAIL'] = ''


TEST_DATA = TemporaryDirectory(prefix='infinance-tests-')
TEST_PASSWORD = secrets.token_urlsafe(24)
