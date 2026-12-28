import logging
import sqlite3
import time
from datetime import date

from werkzeug.exceptions import HTTPException

from core import alerts, recurrences, recovery_mail, workspaces
from core.accounts import valid_email


RETRY_SECONDS = 30 * 60
logger = logging.getLogger(__name__)


def send_due(primary, open_workspace, settings, can_access_shared, *, today=None, stopped=lambda: False):
    today = today or date.today()
    day = today.isoformat()
    due = {}
    users = primary.execute(
        '''SELECT id, email, shared_access, role
           FROM users WHERE is_approved = 1 AND email_reminders = 1 AND email IS NOT NULL
             AND COALESCE(email_reminder_sent, '') != ? AND COALESCE(email_reminder_retry_at, 0) <= ?''',
        (day, int(time.time())),
    ).fetchall()

    def check_workspace(scope):
        if scope not in due:
            try:
                if scope is None:
                    recurrences.advance(primary, today)
                    due[scope] = alerts.has_due_commitments(primary, today)
                else:
                    with open_workspace(scope) as db:
                        recurrences.advance(db, today)
                        due[scope] = alerts.has_due_commitments(db, today)
            except (sqlite3.Error, HTTPException) as error:
                logger.warning('Falha ao consultar vencimentos para e-mail (%s).', type(error).__name__)
                due[scope] = False
        return due[scope]

    sent = 0
    for user in users:
        if stopped():
            break
        email = user['email']
        if not valid_email(email):
            continue
        scopes = [None] if can_access_shared(user) else []
        scopes.extend(space['id'] for space in workspaces.accessible_workspaces(primary, user['id']))
        if not any(check_workspace(scope) for scope in scopes):
            continue
        now = int(time.time())
        # Reserve the delivery before releasing the database lock and contacting SMTP.
        with primary:
            reserved = primary.execute(
                '''UPDATE users SET email_reminder_retry_at = ?
                   WHERE id = ? AND email = ? AND is_approved = 1 AND email_reminders = 1
                     AND COALESCE(email_reminder_sent, '') != ?
                     AND COALESCE(email_reminder_retry_at, 0) <= ?''',
                (now + RETRY_SECONDS, user['id'], email, day, now),
            ).rowcount
        if not reserved:
            continue
        try:
            recovery_mail.send_message(
                settings, email, 'INFinance · Lembrete de vencimento',
                'Você tem compromissos pendentes vencidos ou com vencimento até amanhã.\n'
                'Abra o INFinance e consulte Alertas e agenda para ver os detalhes.\n\n'
                'Você pode desativar estes e-mails em Configurações → Notificações.',
            )
        except (OSError, ValueError) as error:
            logger.warning('Falha ao enviar lembrete de vencimento (%s).', type(error).__name__)
            continue
        with primary:
            primary.execute(
                'UPDATE users SET email_reminder_sent = ? WHERE id = ? AND email = ?',
                (day, user['id'], email),
            )
        sent += 1
    return sent
