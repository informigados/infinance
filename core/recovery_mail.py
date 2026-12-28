import configparser
import ipaddress
import os
import re
import smtplib
import ssl
from dataclasses import dataclass, field
from email.message import EmailMessage
from pathlib import Path
from tempfile import NamedTemporaryFile

from core.accounts import normalize_email, valid_email


TOKEN_TTL = 15 * 60
RESEND_DELAY = 60


@dataclass(frozen=True)
class MailSettings:
    host: str
    port: int
    security: str
    sender: str
    username: str
    password: str = field(repr=False)
    recovery_enabled: bool = True


def make_settings(host, port, security, sender, username, password, recovery_enabled):
    host = host.strip()
    try:
        ipaddress.ip_address(host)
        valid_host = '%' not in host
    except ValueError:
        valid_host = 0 < len(host) <= 253 and all(
            re.fullmatch(r'[a-zA-Z0-9](?:[a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?', part)
            for part in host.split('.')
        )
    if not valid_host:
        raise ValueError('Informe o endereço do servidor SMTP sem protocolo ou caminho.')
    if not 1 <= port <= 65535 or security not in {'ssl', 'starttls'}:
        raise ValueError('Informe uma porta válida e o tipo de criptografia.')
    sender = normalize_email(sender)
    if not valid_email(sender):
        raise ValueError('Informe um e-mail remetente válido.')
    username = username.strip()
    if bool(username) != bool(password) or len(username) > 254 or len(password) > 1024:
        raise ValueError('Preencha o usuário e a senha SMTP juntos, ou deixe ambos vazios.')
    if any(character in username or character in password for character in ('\r', '\n', '\0')):
        raise ValueError('As credenciais SMTP devem caber em uma linha.')
    if password != password.strip():
        raise ValueError('Remova os espaços no início ou no fim da senha SMTP.')
    return MailSettings(host, port, security, sender, username, password, recovery_enabled)


def load_settings(path: Path) -> MailSettings | None:
    config = configparser.ConfigParser(interpolation=None)
    try:
        if not config.read(path, encoding='utf-8'):
            return None
        settings = config['smtp']
        security = settings.get('security', 'starttls').lower()
        return make_settings(
            settings['host'], settings.getint('port', 465 if security == 'ssl' else 587),
            security, settings['sender'], settings.get('username', ''), settings.get('password', ''),
            settings.getboolean('recovery_enabled', True),
        )
    except (configparser.Error, KeyError, OSError, ValueError):
        return None


def save_settings(path: Path, settings: MailSettings) -> None:
    config = configparser.ConfigParser(interpolation=None)
    config['smtp'] = {
        'host': settings.host, 'port': str(settings.port), 'security': settings.security,
        'sender': settings.sender, 'username': settings.username, 'password': settings.password,
        'recovery_enabled': str(settings.recovery_enabled).lower(),
    }
    temporary = None
    try:
        with NamedTemporaryFile('w', encoding='utf-8', dir=path.parent, delete=False) as output:
            temporary = Path(output.name)
            config.write(output)
        os.replace(temporary, path)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def send_code(settings: MailSettings, recipient: str, code: str) -> None:
    send_message(
        settings, recipient, 'Redefinição de senha do INFinance',
        'Use este código na opção Por e-mail da tela Esqueci minha senha do INFinance.\n\n'
        f'{code}\n\n'
        f'O código expira em {TOKEN_TTL // 60} minutos e pode ser usado uma vez. '
        'Se você não solicitou a redefinição, basta ignorar a mensagem.',
    )


def send_message(settings: MailSettings, recipient: str, subject: str, content: str) -> None:
    message = EmailMessage()
    message['Subject'] = subject
    message['From'] = settings.sender
    message['To'] = recipient
    message.set_content(content)
    context = ssl.create_default_context()
    if settings.security == 'ssl':
        connection = smtplib.SMTP_SSL(settings.host, settings.port, timeout=5, context=context)
    else:
        connection = smtplib.SMTP(settings.host, settings.port, timeout=5)
    with connection as smtp:
        if settings.security == 'starttls':
            smtp.starttls(context=context)
        if settings.username:
            smtp.login(settings.username, settings.password)
        smtp.send_message(message)
