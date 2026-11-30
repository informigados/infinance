import csv
import io
import os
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
        self.enterContext(patch.dict(finance.app.config, DATABASE=str(self.database), TESTING=True))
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

    def login(self, password):
        return self.client.post('/login', data={
            '_csrf_token': self.csrf('/login'), 'username': 'admin', 'password': password,
        })

    def setup_password(self):
        return self.setup_file.read_text(encoding='utf-8').splitlines()[-1].split(': ', 1)[1]

    def test_temporary_password_requires_change_and_revokes_other_sessions(self):
        temporary = self.setup_password()
        self.assertNotEqual(temporary, 'Admin@123')
        self.assertEqual(self.login(temporary).location, '/account/password')
        other_session = self.client
        self.client = finance.app.test_client()
        self.assertEqual(self.login(temporary).location, '/account/password')
        self.assertEqual(self.client.get('/export/monthly.csv').location, '/account/password')
        password = 'Ficticia-Atualizada-123'
        response = self.client.post('/account/password', data={
            '_csrf_token': self.csrf('/account/password'), 'current_password': temporary, 'password': password,
        })
        self.assertEqual(response.location, '/login')
        self.assertFalse(self.setup_file.exists())
        self.assertEqual(other_session.get('/').location, '/login')
        self.assertEqual(self.login(password).location, '/')

    def test_legacy_database_gets_a_verified_pre_migration_backup(self):
        with finance.app.app_context():
            with finance.get_db() as db:
                db.execute("UPDATE users SET password_hash = ? WHERE id = 1", (generate_password_hash('Admin@123'),))
                db.execute("INSERT INTO expenses (description, amount, date_incurred, created_at) VALUES ('QA', 42, '2026-11-01', '2026-11-01')")
                db.execute('ALTER TABLE transactions DROP COLUMN invoice_number')
                db.execute('PRAGMA user_version = 0')
        self.initialize()
        self.assertEqual(self.login(self.setup_password()).location, '/account/password')
        backup, = self.database.parent.glob('infinance-pre-v1-*.db')
        restored = backup_database(backup, self.database.with_name('restored.db'))
        with closing(sqlite3.connect(restored)) as db:
            self.assertEqual(db.execute('PRAGMA user_version').fetchone()[0], 0)
            self.assertEqual(db.execute("SELECT amount FROM expenses WHERE description = 'QA'").fetchone()[0], 42)
            self.assertTrue(check_password_hash(db.execute('SELECT password_hash FROM users WHERE id=1').fetchone()[0], 'Admin@123'))
        with finance.app.app_context():
            self.assertEqual(finance.get_db().execute('PRAGMA user_version').fetchone()[0], 1)
            self.assertEqual(finance.fetch_one("SELECT amount FROM expenses WHERE description = 'QA'")[0], 42)
            finance.get_db().execute('SELECT invoice_number FROM transactions')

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
        with self.client.session_transaction() as session, finance.app.app_context():
            user = finance.get_user_by_username('admin')
            finance.execute('UPDATE users SET must_change_password = 0 WHERE id = ?', (user['id'],))
            session.update(user_id=user['id'], credential_tag=finance.credential_tag(user['password_hash']))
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
