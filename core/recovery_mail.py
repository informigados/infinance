import configparser
import smtplib
import ssl
from dataclasses import dataclass, field
from email.message import EmailMessage
from pathlib import Path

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


def load_settings(path: Path) -> MailSettings | None:
    config = configparser.ConfigParser(interpolation=None)
    try:
        if not config.read(path, encoding='utf-8'):
            return None
        settings = config['smtp']
        host = settings['host'].strip()
        sender = normalize_email(settings['sender'])
        security = settings.get('security', 'starttls').lower()
        port = settings.getint('port', 465 if security == 'ssl' else 587)
        username = settings.get('username', '')
        password = settings.get('password', '')
    except (configparser.Error, KeyError, OSError, ValueError):
        return None
    if (not host or not valid_email(sender) or security not in {'ssl', 'starttls'}
            or not 1 <= port <= 65535 or bool(username) != bool(password)):
        return None
    return MailSettings(host, port, security, sender, username, password)


def send_code(settings: MailSettings, recipient: str, code: str) -> None:
    message = EmailMessage()
    message['Subject'] = 'Redefinição de senha do INFinance'
    message['From'] = settings.sender
    message['To'] = recipient
    message.set_content(
        'Use este código na opção Por e-mail da tela Esqueci minha senha do INFinance.\n\n'
        f'{code}\n\n'
        f'O código expira em {TOKEN_TTL // 60} minutos e pode ser usado uma vez. '
        'Se você não solicitou a redefinição, basta ignorar a mensagem.'
    )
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
