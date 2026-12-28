import csv
import io
import os
import re
import sqlite3
import unittest
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from tests.support import configure_test_data

configure_test_data()

import app as finance
from core.database_backup import backup_database
from openpyxl import load_workbook
from werkzeug.security import check_password_hash, generate_password_hash


class UpdateRegressions(unittest.TestCase):
    def setUp(self):
        directory = self.enterContext(TemporaryDirectory(prefix='infinance-regression-'))
        self.database = Path(directory) / 'infinance.db'
        self.setup_file = Path(directory) / '.infinance-setup'
        self.enterContext(patch.dict(
            finance.app.config, DATABASE=str(self.database), TESTING=True, ALLOW_LOCAL_SETUP=True,
        ))
        self.enterContext(patch.object(finance, 'SETUP_PASSWORD_FILE', self.setup_file))
        self.enterContext(patch.dict(os.environ, INFINANCE_ADMIN_PASSWORD='', INFINANCE_DEMO='0'))
        self.enterContext(patch.object(finance, '_LOGIN_ATTEMPTS', finance.OrderedDict()))
        self.initialize()
        self.client = finance.app.test_client()

    def initialize(self):
        with finance.app.app_context():
            with finance.get_db():
                finance.init_db()

    def csrf(self, route):
        self.client.get(route)
        with self.client.session_transaction() as session:
            return session['_csrf_token']

    def login(self, password, username='admin'):
        return self.client.post('/login', data={
            '_csrf_token': self.csrf('/login'), 'username': username, 'password': password,
        })

    def register(self, username='admin', email='admin@example.test', password='Senha-ficticia-123'):
        return self.client.post('/register', data={
            '_csrf_token': self.csrf('/register'), 'username': username, 'email': email,
            'password': password, 'password_confirmation': password,
        })

    def code_from(self, response):
        match = re.search(r'<code id="recovery-code"[^>]*>([A-Za-z0-9_-]{32})</code>', response.get_data(as_text=True))
        self.assertIsNotNone(match)
        return match[1]

    def test_first_account_uses_own_password_and_recovery_revokes_sessions(self):
        password = 'Senha-ficticia-123'
        registration = self.register(password=password)
        self.assertEqual(registration.status_code, 201)
        self.assertEqual(registration.headers['Cache-Control'], 'no-store')
        self.assertFalse(self.setup_file.exists())
        code = self.code_from(registration)
        with finance.app.app_context():
            user = finance.get_user_by_username('admin')
            self.assertEqual((user['role'], user['is_approved']), ('admin', 1))
            self.assertEqual(user['recovery_code_hash'], finance.recovery_code_digest(code))
        self.assertEqual(self.login(password).location, '/')
        signed_in = self.client
        self.client = finance.app.test_client()
        data = {
            '_csrf_token': self.csrf('/recover'), 'email': 'ADMIN@example.test', 'recovery_code': code,
            'password': 'Ficticia-Atualizada-123', 'password_confirmation': 'Ficticia-Atualizada-123',
        }
        response = self.client.post('/recover', data=data)
        self.assertNotEqual(self.code_from(response), code)
        self.assertEqual(signed_in.get('/export/monthly.csv').location, '/login')
        data['_csrf_token'] = self.csrf('/recover')
        reused = self.client.post('/recover', data=data)
        self.assertIn('código de recuperação inválido', reused.get_data(as_text=True))
        self.assertEqual(self.login(password).location, '/login')
        self.assertEqual(self.login(data['password']).location, '/')

    def test_first_account_cannot_be_created_from_non_local_request(self):
        self.assertEqual(self.client.get('/register', environ_overrides={'REMOTE_ADDR': '192.0.2.10'}).status_code, 403)
        with patch.dict(finance.app.config, ALLOW_LOCAL_SETUP=False):
            self.assertEqual(self.client.get('/register').status_code, 403)
        with finance.app.app_context():
            self.assertEqual(finance.count_users(), 0)

    def test_multiple_accounts_require_approval_and_unique_email(self):
        self.assertEqual(self.register().status_code, 201)
        self.assertEqual(self.login('Senha-ficticia-123').location, '/')
        admin = self.client
        self.client = finance.app.test_client()
        self.assertEqual(self.register('colaborador', 'team@example.test').status_code, 201)
        duplicate = self.register('outro', 'TEAM@example.test')
        self.assertIn('Não foi possível cadastrar', duplicate.get_data(as_text=True))
        self.assertEqual(self.login('Senha-ficticia-123', 'colaborador').location, '/login')
        self.assertEqual(self.client.get('/export/monthly.csv').location, '/login')
        with finance.app.app_context():
            member = finance.get_user_by_username('colaborador')
        approval = f"/users/{member['id']}/approve"
        with admin.session_transaction() as session:
            self.assertIn('user_id', session)
        self.assertEqual(admin.post(approval, data={}).location, '/')
        admin.get('/users')
        with admin.session_transaction() as session:
            self.assertIn('_csrf_token', session)
            token = session['_csrf_token']
        self.assertEqual(admin.post(approval, data={'_csrf_token': token, 'shared_access': '1'}).location, '/users')
        self.assertEqual(self.login('Senha-ficticia-123', 'colaborador').location, '/')
        self.assertEqual(self.client.get('/').status_code, 200)
        self.assertEqual(self.client.get('/users').location, '/')
        response = self.client.post('/account', data={
            '_csrf_token': self.csrf('/account'), 'email': 'new@example.test', 'current_password': 'Senha-ficticia-123',
        })
        self.code_from(response)

    def test_shared_area_access_is_separate_from_private_spaces(self):
        self.assertEqual(self.register().status_code, 201)
        self.assertEqual(self.login('Senha-ficticia-123').location, '/')
        admin = self.client
        self.client = finance.app.test_client()
        self.assertEqual(self.register('particular', 'privado@example.test').status_code, 201)
        with finance.app.app_context():
            member = finance.get_user_by_username('particular')
            member_id = member['id']
        self.client, admin = admin, self.client
        token = self.csrf('/users')
        self.client.post(f'/users/{member_id}/approve', data={'_csrf_token': token, 'shared_access': '0'})
        self.client.post('/users/1/shared-access', data={'_csrf_token': token, 'shared_access': '0'})
        self.assertEqual(self.client.get('/').status_code, 200)
        self.client, admin = admin, self.client
        self.assertEqual(self.login('Senha-ficticia-123', 'PRIVADO@example.test').location, '/')
        self.assertEqual(self.client.get('/').location, '/espacos')
        self.assertEqual(self.client.get('/export/monthly.csv').status_code, 403)
        self.assertEqual(self.client.get('/transactions').status_code, 403)
        created = self.client.post('/espacos', data={
            '_csrf_token': self.csrf('/espacos'), 'name': 'Particular', 'kind': 'PF',
        })
        self.assertTrue(created.location.startswith('/w/'))
        self.assertEqual(self.client.get(created.location).status_code, 200)
        self.assertEqual(self.client.get(created.location.rstrip('/') + '/transactions').status_code, 200)
        self.assertEqual(admin.get(created.location).status_code, 404)
        with admin.session_transaction() as session:
            token = session['_csrf_token']
        admin.post(f'/users/{member_id}/shared-access', data={'_csrf_token': token, 'shared_access': '1'})
        self.assertEqual(self.client.get('/').status_code, 200)

    def test_registration_availability_is_case_insensitive_and_requires_csrf(self):
        self.assertEqual(self.register().status_code, 201)
        url = '/register/availability'
        self.assertEqual(self.client.post(url, data={'field': 'email', 'value': 'ADMIN@example.test'}).status_code, 400)
        token = self.csrf('/register')
        for field, value, expected in [
            ('email', 'ADMIN@example.test', 'in_use'),
            ('username', ' ADMIN ', 'in_use'),
            ('email', 'novo@example.test', 'available'),
            ('username', 'x', 'invalid'),
        ]:
            response = self.client.post(url, data={'_csrf_token': token, 'field': field, 'value': value})
            self.assertEqual(response.json, {'status': expected})

    def test_email_reset_is_expiring_one_time_and_rotates_saved_code(self):
        old_code = self.code_from(self.register())
        settings = self.database.with_name('smtp.ini')
        settings.write_text('[smtp]\nhost = smtp.example.test\nsender = sender@example.test\n', encoding='utf-8')
        url = '/recover?method=email'
        token = self.csrf(url)
        send_form = {'_csrf_token': token, 'action': 'send', 'request_email': 'admin@example.test'}
        with patch('core.recovery_mail.send_code') as send:
            self.client.post(url, data=send_form)
            self.client.post(url, data=send_form)
            send.assert_called_once()
            _, recipient, code = send.call_args.args
            self.assertEqual(recipient, 'admin@example.test')
        data = {
            '_csrf_token': token, 'email': recipient, 'recovery_code': code,
            'password': 'Nova-Senha-Email-123', 'password_confirmation': 'Nova-Senha-Email-123',
        }
        with finance.app.app_context():
            user = finance.get_user_by_email(recipient)
            self.assertEqual(user['email_reset_hash'], finance.recovery_code_digest(code))
            finance.execute('UPDATE users SET email_reset_expires = 0 WHERE id = ?', (user['id'],))
        expired = self.client.post(url, data=data)
        self.assertIn('código de recuperação inválido', expired.get_data(as_text=True))
        with finance.app.app_context():
            finance.execute('UPDATE users SET email_reset_expires = ? WHERE id = ?', (user['email_reset_expires'], user['id']))
        self.assertNotEqual(self.code_from(self.client.post(url, data=data)), old_code)
        data['_csrf_token'] = self.csrf(url)
        self.assertIn('código de recuperação inválido', self.client.post(url, data=data).get_data(as_text=True))
        self.assertEqual(self.login(data['password'], recipient).location, '/')

    def test_visual_smtp_settings_test_save_and_disable_recovery(self):
        password = 'Senha-ficticia-123'
        self.assertEqual(self.register(password=password).status_code, 201)
        self.assertEqual(self.login(password).status_code, 302)
        url = '/settings/email'
        self.assertIn('Servidor SMTP', self.client.get(url).get_data(as_text=True))
        data = {
            '_csrf_token': self.csrf(url), 'host': 'smtp.example.test', 'port': '587',
            'security': 'starttls', 'sender': 'sender@example.test', 'username': 'conta-smtp',
            'smtp_password': 'Credencial-ficticia-%', 'current_password': password,
            'recovery_enabled': '1',
        }
        path = self.database.with_name('smtp.ini')
        with patch('core.recovery_mail.send_message') as send:
            response = self.client.post(url, data={**data, 'action': 'test'})
            self.assertIn('entregue ao servidor SMTP', response.get_data(as_text=True))
            self.assertEqual(send.call_args.args[1], 'admin@example.test')
            self.assertFalse(path.exists())
        self.assertEqual(self.client.post(url, data={**data, 'action': 'save'}).status_code, 303)
        self.assertNotIn(data['smtp_password'], self.client.get(url).get_data(as_text=True))
        self.assertTrue(finance.recovery_mail.load_settings(path).recovery_enabled)
        with patch('core.recovery_mail.send_message') as send:
            changed_host = self.client.post(url, data={
                **data, 'action': 'test', 'host': 'outro.example.test', 'smtp_password': '',
            })
            self.assertIn('Preencha o usuário e a senha SMTP juntos', changed_host.get_data(as_text=True))
            send.assert_not_called()

        self.assertEqual(self.client.post(
            url, data={**data, 'action': 'save', 'recovery_enabled': '0', 'smtp_password': ''},
        ).status_code, 303)
        settings = finance.recovery_mail.load_settings(path)
        self.assertFalse(settings.recovery_enabled)
        self.assertEqual(settings.password, data['smtp_password'])
        guest = finance.app.test_client()
        recover = '/recover?method=email'
        self.assertIn('está desativada', guest.get(recover).get_data(as_text=True))
        with guest.session_transaction() as session:
            token = session['_csrf_token']
        self.assertEqual(guest.post(recover, data={
            '_csrf_token': token, 'action': 'send', 'request_email': 'admin@example.test',
        }).status_code, 400)
        self.assertEqual(guest.get(url).location, '/login')

    def test_legacy_database_gets_a_verified_pre_migration_backup(self):
        self.assertEqual(self.register().status_code, 201)
        with finance.app.app_context():
            with finance.get_db() as db:
                db.execute("UPDATE users SET password_hash = ? WHERE id = 1", (generate_password_hash('Admin@123'),))
                db.execute("INSERT INTO expenses (description, amount, date_incurred, created_at) VALUES ('QA', 42, '2026-11-01', '2026-11-01')")
                db.execute('ALTER TABLE transactions DROP COLUMN invoice_number')
                db.execute('PRAGMA user_version = 0')
        self.initialize()
        self.assertEqual(self.login('Admin@123').location, '/login')
        reset = finance.app.test_cli_runner().invoke(
            args=['reset-local-password', 'admin'], input='Nova-Senha-Local-123\nNova-Senha-Local-123\n',
        )
        self.assertEqual(reset.exit_code, 0, reset.output)
        self.assertEqual(self.login('Nova-Senha-Local-123').location, '/')
        backup, = self.database.parent.glob(f'infinance-pre-v{finance.SCHEMA_VERSION}-*.db')
        restored = backup_database(backup, self.database.with_name('restored.db'))
        with closing(sqlite3.connect(restored)) as db:
            self.assertEqual(db.execute('PRAGMA user_version').fetchone()[0], 0)
            self.assertEqual(db.execute("SELECT amount FROM expenses WHERE description = 'QA'").fetchone()[0], 42)
            self.assertTrue(check_password_hash(db.execute('SELECT password_hash FROM users WHERE id=1').fetchone()[0], 'Admin@123'))
        with finance.app.app_context():
            self.assertEqual(finance.get_db().execute('PRAGMA user_version').fetchone()[0], finance.SCHEMA_VERSION)
            self.assertEqual(finance.fetch_one("SELECT amount FROM expenses WHERE description = 'QA'")[0], 42)
            finance.get_db().execute('SELECT invoice_number FROM transactions')

    def test_version_one_accounts_keep_their_access_and_can_add_email(self):
        original_password = 'Ficticia-Legada-123'
        with finance.app.app_context():
            with finance.get_db() as db:
                db.execute('DROP INDEX idx_users_email')
                for column in ('email', 'recovery_code_hash', 'is_approved'):
                    db.execute(f'ALTER TABLE users DROP COLUMN {column}')
                db.execute(
                    "INSERT INTO users (username, password_hash, role, created_at) VALUES ('admin', ?, 'admin', '2026-11-01')",
                    (generate_password_hash(original_password),),
                )
                db.execute('PRAGMA user_version = 1')
        self.initialize()
        self.assertEqual(self.login(original_password).location, '/')
        response = self.client.post('/account', data={
            '_csrf_token': self.csrf('/account'), 'email': 'legacy@example.test', 'current_password': original_password,
        })
        self.code_from(response)
        backup, = self.database.parent.glob(f'infinance-pre-v{finance.SCHEMA_VERSION}-*.db')
        with closing(sqlite3.connect(backup)) as db:
            self.assertEqual(db.execute('PRAGMA user_version').fetchone()[0], 1)
            self.assertNotIn('email', [column[1] for column in db.execute('PRAGMA table_info(users)')])

    def test_received_totals_exclude_pending_and_partial_rows(self):
        with finance.app.app_context():
            with finance.get_db() as db:
                db.execute("INSERT INTO clients (name, person_type, created_at) VALUES ('QA', 'PJ', '2026-11-01')")
                db.execute("INSERT INTO services (name, service_type, tax_rate, created_at) VALUES ('QA', 'operacional', 0.125, '2026-11-01')")
                db.executemany(
                    """INSERT INTO transactions (client_id, service_id, amount, channel, invoice_issued,
                        status, date_received, created_at) VALUES (1, 1, ?, 'PJ', 1, ?, '2026-11-01', '2026-11-01')""",
                    [(1, 'recebido'), (1, 'recebido'), (30, 'a_receber'), (50, 'parcial')],
                )
            report = finance.build_monthly_report_data('2026-11')
            self.assertEqual(len(finance.get_transactions_filtered('2026-11')), 4)
            self.assertEqual(report['income_totals']['gross_total'], 2)
            self.assertEqual(report['income_totals']['net_total'], sum(row['calc']['net'] for row in report['transactions']))

    def test_spreadsheet_exports_store_text_as_text(self):
        with finance.app.test_request_context():
            rows = [['=1+1', -5]]
            csv_data = finance.csv_response('example.csv', rows).get_data().decode('utf-8-sig')
            self.assertEqual(next(csv.reader(io.StringIO(csv_data))), ["'=1+1", '-5'])
            response = finance.xlsx_response('example.xlsx', [('Exemplo', [*rows, [], ['=2+2', -6]])])
            with response:
                response.direct_passthrough = False
                workbook = load_workbook(io.BytesIO(response.get_data()))
                self.assertEqual(workbook.active['A1'].data_type, 's')
                self.assertEqual(workbook.active['B1'].value, -5)
                self.assertEqual(workbook.active['A3'].data_type, 's')
                workbook.close()

    def test_planning_examples(self):
        self.assertEqual(self.register().status_code, 201)
        self.assertEqual(self.login('Senha-ficticia-123').location, '/')
        csrf = self.csrf('/planning')
        deficit = self.client.post('/planning', data={
            '_csrf_token': csrf, 'calculator': 'recovery', 'recurring': '2000', 'additional': '900',
            'essentials': '2100,30', 'installments': '750', 'taxes': '150,70',
        })
        self.assertIn('R$ -101,00', deficit.get_data(as_text=True))
        self.assertIn('R$ 649,00', deficit.get_data(as_text=True))
        pricing_data = {
            '_csrf_token': csrf, 'calculator': 'pricing', 'hours': '10', 'hourly_cost': '50',
            'extra_costs': '100', 'tax_percent': '10', 'margin_percent': '30',
        }
        self.assertIn('R$ 1.000,00', self.client.post('/planning', data=pricing_data).get_data(as_text=True))
        pricing_data['margin_percent'] = '90'
        self.assertIn('inferior a 100%', self.client.post('/planning', data=pricing_data).get_data(as_text=True))
