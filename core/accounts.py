import hashlib
import re
import secrets
from string import ascii_lowercase, digits


USERNAME = re.compile(r'[a-z0-9][a-z0-9._-]{2,39}')
EMAIL_LOCAL_CHARACTERS = frozenset(ascii_lowercase + digits + "!#$%&'*+/=?^_`{|}~.-")
EMAIL_DOMAIN_CHARACTERS = frozenset(ascii_lowercase + digits + '-')


def normalize_email(value):
    return value.strip().lower()


def valid_email(email):
    if len(email) > 254:
        return False
    local, separator, domain = email.partition('@')
    if (not separator or not 1 <= len(local) <= 64 or local.startswith('.')
            or local.endswith('.') or '..' in local or not EMAIL_LOCAL_CHARACTERS.issuperset(local)):
        return False
    labels = domain.split('.')
    return len(labels) >= 2 and all(
        label and not label.startswith('-') and not label.endswith('-')
        and EMAIL_DOMAIN_CHARACTERS.issuperset(label)
        for label in labels
    )


def valid_password(password):
    return 12 <= len(password) <= 128 and bool(password.strip())


def recovery_code_digest(code):
    return hashlib.sha256(code.strip().encode()).hexdigest()


def new_recovery_code():
    code = secrets.token_urlsafe(24)
    return code, recovery_code_digest(code)
