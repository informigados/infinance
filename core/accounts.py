import hashlib
import re
import secrets


USERNAME = re.compile(r'[a-z0-9][a-z0-9._-]{2,39}')
EMAIL = re.compile(r"[a-z0-9!#$%&'*+/=?^_`{|}~.-]+@[a-z0-9]+(?:[a-z0-9-]*[a-z0-9])?(?:\.[a-z0-9]+(?:[a-z0-9-]*[a-z0-9])?)+")


def normalize_email(value):
    return value.strip().lower()


def valid_email(email):
    local = email.partition('@')[0]
    return (
        len(email) <= 254 and 1 <= len(local) <= 64 and not local.startswith('.')
        and not local.endswith('.') and '..' not in local and EMAIL.fullmatch(email) is not None
    )


def valid_password(password):
    return 12 <= len(password) <= 128 and bool(password.strip())


def recovery_code_digest(code):
    return hashlib.sha256(code.strip().encode()).hexdigest()


def new_recovery_code():
    code = secrets.token_urlsafe(24)
    return code, recovery_code_digest(code)
