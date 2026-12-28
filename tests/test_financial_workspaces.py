import io
import sqlite3
import unittest
from contextlib import closing
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch
from uuid import uuid4

from tests.support import TEST_PASSWORD, configure_test_data

configure_test_data()

import app as finance
from core.commitments import plus_months
from core.cards import first_invoice_month
from core.database_backup import backup_installation
from core.encrypted_backup import create_encrypted_backup, restore_encrypted_backup
from core.planning import compare_debt_payment, compare_debt_strategies, project_investment
from core.statement_import import parse_ofx
from werkzeug.security import generate_password_hash


class FinancialWorkspaces(unittest.TestCase):
    def setUp(self):
        directory = self.enterContext(TemporaryDirectory(prefix='infinance-spaces-'))
        self.database = Path(directory) / 'infinance.db'
        self.enterContext(patch.dict(finance.app.config, DATABASE=str(self.database), TESTING=True))
        self.enterContext(patch.object(finance, '_LOGIN_ATTEMPTS', finance.OrderedDict()))
        with finance.app.app_context(), finance.get_primary_db() as db:
            finance.init_db()
            db.execute(
                "INSERT INTO users (username, password_hash, role, created_at) VALUES ('auditor', ?, 'viewer', '2026-01-01')",
                (generate_password_hash('Ficticia-Leitor-456'),),
            )
        self.admin = self.login('admin', TEST_PASSWORD)
        self.viewer = self.login('auditor', 'Ficticia-Leitor-456')
        self.today = date.today().isoformat()

    def post(self, client, path, /, **data):
        with client.session_transaction() as session:
            data['_csrf_token'] = session['_csrf_token']
        return client.post(path, data=data)

    def login(self, username, password):
        client = finance.app.test_client()
        client.get('/login')
        self.assertEqual(self.post(client, '/login', username=username, password=password).location, '/')
        client.get('/')
        return client

    def space(self, name, kind):
        response = self.post(self.admin, '/espacos', name=name, kind=kind)
        self.assertRegex(response.location, r'^/w/[0-9a-f]{32}/$')
        return response.location.rstrip('/')

    def open_space_database(self, root):
        return closing(finance.connect_db(self.database.parent / 'espacos' / f'{root.split("/")[-1]}.db', existing=True))

    def test_budget_average_uses_recorded_months_in_the_selected_workspace(self):
        personal = self.space('Orçamento pessoal', 'PF')
        business = self.space('Orçamento da empresa', 'PJ')
        current = date.today().replace(day=1)
        previous, third = (plus_months(current, offset).isoformat() for offset in (-1, -3))
        for root, day, amount in [
            (personal, previous, '12.34'),
            (personal, third, '12.35'),
            (personal, self.today, '100'),
            (business, previous, '999'),
        ]:
            self.post(self.admin, root + '/expenses', description='Despesa fictícia',
                      category='operacional', amount=amount, date_incurred=day)
        response = self.admin.get(personal + '/orcamento')
        page = response.get_data(as_text=True)
        self.assertEqual(response.status_code, 200)
        self.assertIn('Mês em andamento', page)
        self.assertIn('R$ 12,35', page)
        self.assertIn('2 de 3 meses com registros', page)
        self.assertIn('Sem histórico', page)
        self.assertNotIn('R$ 999,00', page)
        future = plus_months(current, 1).isoformat()[:7]
        planned = self.admin.get(personal + '/orcamento?month=' + future).get_data(as_text=True)
        self.assertIn('Mês futuro', planned)
        self.assertIn('R$ 12,35', planned)
        self.assertNotIn('R$ 100,00', planned)

    def test_theme_switch_persists_for_a_reader_and_rejects_invalid_requests(self):
        endpoint = '/account/theme'
        headers = {'Accept': 'application/json'}
        invalid_csrf = self.viewer.post(endpoint, data={'theme': 'light'}, headers=headers)
        self.assertEqual(invalid_csrf.status_code, 302)
        with self.viewer.session_transaction() as session:
            csrf = session['_csrf_token']
        invalid_theme = self.viewer.post(endpoint, data={'theme': 'contrast', '_csrf_token': csrf}, headers=headers)
        self.assertEqual(invalid_theme.status_code, 400)
        response = self.viewer.post(endpoint, data={'theme': 'light', '_csrf_token': csrf}, headers=headers)
        self.assertEqual(response.json, {'theme': 'light'})
        self.assertIn('data-theme="light"', self.viewer.get('/reports/monthly').get_data(as_text=True))
        self.assertIn('data-theme="dark"', self.admin.get('/').get_data(as_text=True))
        fallback = self.post(self.viewer, endpoint, theme='dark')
        self.assertEqual(fallback.status_code, 303)
        self.assertEqual(fallback.location, '/account')
        self.assertIn('data-theme="dark"', self.viewer.get('/').get_data(as_text=True))

    def test_desktop_notification_settings_require_session_and_csrf(self):
        endpoint = '/settings/notifications'
        ordinary_page = self.viewer.get('/').get_data(as_text=True)
        self.assertIn(endpoint, ordinary_page)
        self.assertEqual(self.viewer.get(endpoint).status_code, 200)
        self.assertIn('SMTP', self.viewer.get(endpoint).get_data(as_text=True))

        reminders = Mock(available=True)
        reminders.is_enabled.return_value = True
        reminders.save_enabled.return_value = True
        with patch.dict(finance.app.config, INFINANCE_DESKTOP=True, DESKTOP_REMINDERS=reminders):
            guest = finance.app.test_client()
            self.assertEqual(guest.get(endpoint).location, '/login')
            response = self.viewer.get(endpoint)
            self.assertEqual(response.status_code, 200)
            self.assertIn('name="enabled" value="1" aria-describedby="reminders-description" class="w-5 h-5 shrink-0" checked',
                          response.get_data(as_text=True))
            self.assertIn(endpoint, self.viewer.get('/alertas').get_data(as_text=True))
            self.viewer.post(endpoint, data={'enabled': '1'})
            reminders.save_enabled.assert_not_called()
            self.assertEqual(self.post(self.viewer, endpoint, enabled='sim').status_code, 400)
            response = self.post(self.viewer, endpoint)
            self.assertEqual(response.status_code, 303)
            self.assertEqual(response.location, endpoint)
            reminders.save_enabled.assert_called_once_with(False)

            reminders.available = False
            page = self.viewer.get(endpoint).get_data(as_text=True)
            self.assertIn('não oferece suporte a avisos', page)
            self.assertNotIn('Salvar preferência', page)
            self.post(self.viewer, endpoint, enabled='1')
            reminders.save_enabled.assert_called_once()

    def test_email_reminders_require_smtp_and_respect_scope_and_daily_delivery(self):
        endpoint = '/settings/notifications'
        self.assertEqual(self.viewer.get('/settings/email').location, '/')
        with finance.app.app_context():
            finance.execute("UPDATE users SET email = username || '@example.test'")
        blocked = self.post(self.viewer, endpoint, channel='email', enabled='1')
        self.assertEqual(blocked.status_code, 303)
        with finance.app.app_context():
            self.assertFalse(finance.get_user_by_username('auditor')['email_reminders'])

        self.database.with_name('smtp.ini').write_text(
            '[smtp]\nhost=smtp.example.test\nsender=sender@example.test\nrecovery_enabled=false\n',
            encoding='utf-8',
        )
        scope = self.space('Espaço com vencimento', 'PF')
        created = self.post(self.admin, scope + '/compromissos', label='Despesa privada da equipe',
                            kind='payable', nature='operational', category='outros', amount='100',
                            competence=self.today, due_on=self.today, installments='1', request_id=uuid4().hex)
        self.assertEqual(created.status_code, 302)
        self.assertIn('Despesa privada da equipe', self.admin.get(created.location).get_data(as_text=True))
        self.assertEqual(self.post(self.admin, endpoint, channel='email', enabled='1').status_code, 303)
        with finance.app.app_context():
            finance.execute("UPDATE users SET shared_access = 0 WHERE username = 'auditor'")
        self.assertEqual(self.post(self.viewer, endpoint, channel='email', enabled='1').status_code, 303)
        with patch('core.recovery_mail.send_message') as send:
            with finance.app.app_context():
                self.assertEqual(finance.send_due_email_reminders(), 1)
                self.assertEqual(finance.send_due_email_reminders(), 0)
            send.assert_called_once()
            self.assertEqual(send.call_args.args[1], 'admin@example.test')
            self.assertNotIn('Despesa privada da equipe', send.call_args.args[3])

            members = '/espacos/' + scope.split('/')[-1] + '/membros'
            self.post(self.admin, members, username='auditor', role='viewer')
            with finance.app.app_context():
                self.assertEqual(finance.send_due_email_reminders(), 1)
            self.assertEqual(send.call_args.args[1], 'auditor@example.test')

    def test_private_workspaces_scope_records_reports_exports_and_writes(self):
        personal = self.space('Casa', 'PF')
        business = self.space('Projeto', 'PJ')
        self.assertEqual(self.post(self.admin, personal + '/expenses',
                                   description='Mercado pessoal', amount='72.10').location, personal + '/expenses')
        self.assertEqual(self.post(self.admin, business + '/expenses',
                                   description='Hospedagem de projeto', amount='64.53').location, business + '/expenses')
        for root in (personal, business):
            self.assertEqual(self.admin.get(root + '/').status_code, 200)
            self.assertEqual(self.viewer.get(root + '/export/expenses.csv').status_code, 404)
        personal_export = self.admin.get(personal + '/export/expenses.csv').get_data(as_text=True)
        self.assertIn('Mercado pessoal', personal_export)
        self.assertNotIn('Hospedagem de projeto', personal_export)
        self.assertNotIn('Mercado pessoal', self.admin.get(business + '/reports/monthly').get_data(as_text=True))
        self.assertNotIn('Mercado pessoal', self.admin.get('/expenses').get_data(as_text=True))
        members = '/espacos/' + personal.split('/')[-1] + '/membros'
        self.assertEqual(self.post(self.admin, members, username='auditor', role='viewer').location, members)
        self.assertEqual(self.viewer.get(personal + '/export/expenses.csv').status_code, 200)
        self.assertEqual(self.viewer.get(members).status_code, 403)
        anonymous = finance.app.test_client()
        self.assertEqual(anonymous.get(personal + '/expenses').location, '/login')
        anonymous.get('/login')
        self.assertEqual(self.post(anonymous, '/login', username='auditor',
                                   password='Ficticia-Leitor-456').location, personal + '/expenses')
        self.assertEqual(self.post(self.viewer, personal + '/expenses',
                                   description='Desautorizada', amount='11').location, personal + '/')
        self.assertNotIn('Desautorizada', self.admin.get(personal + '/expenses').get_data(as_text=True))
        self.post(self.admin, members, username='auditor', role='remove')
        self.assertEqual(self.viewer.get(personal + '/expenses/1/edit').status_code, 404)
        self.assertEqual(self.viewer.get(business + '/expenses/1/edit').status_code, 404)

    def test_search_respects_workspace_and_handles_accents_and_literal_wildcards(self):
        root = self.space('Busca comercial', 'PJ')
        self.post(self.admin, root + '/expenses', description='Manutenção mensal', amount='100')
        self.assertEqual(self.viewer.get(root + '/busca?q=manutencao').status_code, 404)
        member_route = '/espacos/' + root.rsplit('/', 1)[-1] + '/membros'
        self.post(self.admin, member_route, username='auditor', role='viewer')
        content = self.viewer.get(root + '/busca?q=MANUTENCAO').get_data(as_text=True)
        self.assertIn('Manutenção mensal', content)
        self.assertIn(root + '/expenses/1/edit', content)
        for path in ('/busca?q=manutencao', root + '/busca?q=%25_', root + '/busca?q=manutencao%3Cscript%3E'):
            content = self.viewer.get(path).get_data(as_text=True)
            self.assertNotIn('Manutenção mensal', content)
            self.assertIn('Nenhum resultado neste espaço', content)

    def test_complete_backup_and_restore_preserve_workspace_records_and_credentials(self):
        root = self.space('Espaço restaurado', 'PJ')
        self.post(self.admin, root + '/expenses', description='Despesa para restaurar', amount='29.75')
        self.post(self.admin, '/espacos/' + root.rsplit('/', 1)[-1] + '/membros', username='auditor', role='viewer')
        (self.database.parent / '.infinance.secret').write_text('chave-ficticia', encoding='utf-8')
        with TemporaryDirectory(prefix='infinance-restore-') as directory:
            backup = Path(directory) / 'backup'
            restored = Path(directory) / 'restored'
            backup_installation(self.database.parent, backup)
            backup_installation(backup, restored)
            self.assertEqual((restored / '.infinance.secret').read_text(encoding='utf-8'), 'chave-ficticia')
            with patch.dict(finance.app.config, DATABASE=str(restored / 'infinance.db')):
                viewer = self.login('auditor', 'Ficticia-Leitor-456')
                self.assertIn('Despesa para restaurar', viewer.get(root + '/expenses').get_data(as_text=True))
            with self.assertRaises(FileExistsError):
                backup_installation(self.database.parent, restored)
            (backup / 'espacos' / f'{root.rsplit("/", 1)[-1]}.db').unlink()
            missing = Path(directory) / 'missing'
            with self.assertRaises(FileNotFoundError):
                backup_installation(backup, missing)
            self.assertFalse(missing.exists())

    def test_encrypted_backup_authenticates_and_restores_private_spaces(self):
        root = self.space('Protegido no backup', 'PF')
        self.post(self.admin, root + '/expenses', description='Despesa de backup', amount='120')
        password = 'Senha de backup fictícia'
        with TemporaryDirectory(prefix='infinance-crypto-test-') as directory:
            archive = Path(directory) / 'example.ifbackup'
            restore = Path(directory) / 'restore'
            create_encrypted_backup(self.database.parent, archive, password)
            contents = archive.read_bytes()
            self.assertNotIn(b'SQLite format', contents)
            self.assertNotIn(b'Despesa de backup', contents)
            with self.assertRaisesRegex(ValueError, 'Senha incorreta'):
                restore_encrypted_backup(archive, restore, password + 'x')
            self.assertFalse(restore.exists())
            archive.write_bytes(contents[:-1] + bytes([contents[-1] ^ 1]))
            with self.assertRaisesRegex(ValueError, 'arquivo de backup alterado'):
                restore_encrypted_backup(archive, restore, password)
            self.assertFalse(restore.exists())
            archive.write_bytes(contents)
            restore_encrypted_backup(archive, restore, password)
            with patch.dict(finance.app.config, DATABASE=str(restore / 'infinance.db')):
                self.assertIn('Despesa de backup', self.admin.get(root + '/expenses').get_data(as_text=True))
            with self.assertRaises(FileExistsError):
                restore_encrypted_backup(archive, restore, password)

    def test_profile_theme_and_desktop_reminder_respect_identity_and_scope(self):
        private = self.space('Agenda usada no desktop', 'PJ')
        route = private + '/agenda/lembrete'
        self.assertEqual(self.admin.get(route).status_code, 404)
        with patch.dict(finance.app.config, INFINANCE_DESKTOP=True):
            self.assertEqual(self.viewer.get(route).status_code, 404)
            self.assertFalse(self.admin.get(route).json['pending'])
        self.post(self.admin, private + '/compromissos', label='Vencimento de teste', kind='payable',
                  nature='operational', category='outros', competence=self.today, due_on=self.today,
                  amount='100', installments='1', request_id=uuid4().hex)
        with patch.dict(finance.app.config, INFINANCE_DESKTOP=True):
            self.assertIn(route, self.admin.get(private + '/agenda').get_data(as_text=True))
            self.assertNotIn('infinance-desktop-reminder', self.admin.get('/about').get_data(as_text=True))
            payload = self.admin.get(route).json
            self.assertTrue(payload['pending'])
            self.assertEqual(set(payload), {'pending', 'scope', 'user'})
            self.assertNotEqual(self.admin.get('/agenda/lembrete').json['scope'], payload['scope'])
            self.assertFalse(self.admin.get('/agenda/lembrete').json['pending'])
        self.post(self.viewer, '/account', action='theme', theme='light')
        self.assertIn('data-theme="light"', self.viewer.get('/').get_data(as_text=True))
        self.assertIn('data-theme="dark"', self.admin.get('/').get_data(as_text=True))

    def test_das_keeps_a_single_commitment_with_estimates_payments_and_rectifications(self):
        root = self.space('DAS comercial', 'PJ')
        route = root + '/das/controle'
        month = self.today[:7]
        self.post(self.admin, root + '/contas', action='account', name='Banco', kind='bank',
                  opening='500', opened_on=self.today)
        self.post(self.admin, route, month=month, kind='estimate', amount='120', request_id=uuid4().hex)
        with self.open_space_database(root) as db:
            self.assertEqual(db.execute('SELECT COUNT(*) FROM commitments').fetchone()[0], 0)
        declaration = dict(month=month, kind='declared', due_on=self.today, reference='Apuração original',
                           amount='95', request_id=uuid4().hex)
        for _ in range(2):
            self.post(self.admin, route, **declaration)
        self.post(self.admin, root + '/compromissos/1', cash_account_id='1', amount='30',
                  paid_on=self.today, request_id=uuid4().hex)
        for amount in ('20', '100'):
            self.post(self.admin, route, **{**declaration, 'amount': amount, 'reference': 'Retificação',
                                           'request_id': uuid4().hex})
        page = self.admin.get(route + '?month=' + month).get_data(as_text=True)
        for expected in ('R$ 120,00', 'R$ 100,00', 'R$ 30,00', 'R$ 70,00', 'Retificação'):
            self.assertIn(expected, page)
        self.assertEqual(self.viewer.get(route).status_code, 404)
        with self.open_space_database(root) as db:
            self.assertEqual(db.execute('SELECT COUNT(*) FROM das_revisions').fetchone()[0], 3)
            row, = db.execute('SELECT id, amount_cents FROM commitments')
            self.assertEqual(tuple(row), (1, 10000))
        self.post(self.admin, root + '/compromissos/1/pagamentos/1/estornar')
        self.post(self.admin, route, **{**declaration, 'amount': '0', 'reference': 'Retificação para zero',
                                       'request_id': uuid4().hex})
        with self.open_space_database(root) as db:
            self.assertEqual(finance.commitment_store.rows_for(db, pending_only=True), [])
        self.post(self.admin, route, **{**declaration, 'amount': '75', 'reference': 'Nova retificação',
                                       'request_id': uuid4().hex})
        with self.open_space_database(root) as db:
            row, = finance.commitment_store.rows_for(db, pending_only=True)
            self.assertEqual((row['id'], row['remaining_cents']), (1, 7500))

    def test_grouped_das_uses_startup_turnover_and_non_annualized_factor_r(self):
        fields = dict(competence='2026-04', started_on='2026-04', payroll='2800', revenue_III_V='7000',
                      revenue_I='3000')
        page = self.post(self.viewer, '/das/receitas', **fields).get_data(as_text=True)
        for expected in ('DAS estimado de R$ 540,00', 'R$ 120.000,00', '28,00%', 'Anexo III'):
            self.assertIn(expected, page)
        changed = {**fields, 'started_on': '2026-03', 'gross_history': '20000', 'payroll': '5598'}
        page = self.post(self.viewer, '/das/receitas', **changed).get_data(as_text=True)
        for expected in ('R$ 240.000,00', '27,99%', 'Anexo V'):
            self.assertIn(expected, page)
        out_of_scope = self.post(self.viewer, '/das/receitas', **{**fields, 'competence': '2027-04'})
        self.assertIn('Informe uma competência de 2026.', out_of_scope.get_data(as_text=True))

    def test_debt_strategies_compare_the_same_budget_and_report_liquidity_gap(self):
        page = self.post(self.viewer, '/planning/dividas', extra='100', monthly_cash='250',
                         balance_1='1000', minimum_1='100', rate_1='5',
                         balance_2='300', minimum_2='70', rate_2='1').get_data(as_text=True)
        self.assertIn('Faltariam R$ 20,00', page)
        self.assertIn('Avalanche, maior taxa primeiro', page)
        self.assertIn('Bola de neve, menor saldo primeiro', page)
        debts = [
            {'balance': Decimal('1000'), 'minimum': Decimal('100'), 'rate': Decimal('5')},
            {'balance': Decimal('300'), 'minimum': Decimal('70'), 'rate': Decimal('1')},
        ]
        result = compare_debt_strategies(debts, Decimal('100'), Decimal('250'))
        self.assertLess(result['avalanche']['interest'], result['snowball']['interest'])
        self.assertLess(result['snowball']['months'], result['minimum']['months'])

    def test_recurring_commitments_refresh_projection_and_keep_paid_items_on_stop(self):
        root = self.space('Operação recorrente', 'PJ')
        route = root + '/compromissos/recorrencias'
        start = date.today() + timedelta(days=1)
        month_end = plus_months(start.replace(day=1), 1) - timedelta(days=1)
        first = month_end.isoformat()
        self.post(self.admin, root + '/contas', action='account', name='Conta', kind='bank',
                  opening='1000', opened_on=self.today)
        fields = dict(label='Plano mensal', kind='payable', category='outros', interval='1',
                      amount='100', first_due_on=first, request_id=uuid4().hex)
        for _ in range(2):
            self.post(self.admin, route, **fields)
            self.assertIn('Plano mensal', self.admin.get(route).get_data(as_text=True))
        self.assertEqual(self.viewer.get(route).status_code, 404)
        with self.open_space_database(root) as db:
            dates = [row[0] for row in db.execute('SELECT due_on FROM commitments ORDER BY due_on')]
            self.assertEqual(dates[:3], [plus_months(month_end, i).isoformat() for i in range(3)])
            original_count = len(dates)
            finance.recurrences.advance(db, plus_months(date.today(), 2))
            self.assertEqual(db.execute('SELECT COUNT(*) FROM commitments').fetchone()[0], original_count + 2)
        self.post(self.admin, root + '/compromissos/1', cash_account_id='1', paid_on=self.today,
                  amount='10', request_id=uuid4().hex)
        self.post(self.admin, route + '/1/encerrar')
        with self.open_space_database(root) as db:
            row, = finance.commitment_store.rows_for(db, pending_only=True)
            self.assertEqual((row['id'], row['remaining_cents']), (1, 9000))
        self.assertIn('Encerrada em', self.admin.get(route).get_data(as_text=True))

    def test_renegotiation_atomically_replaces_only_selected_unpaid_debt_installments(self):
        root = self.space('Renegociação de teste', 'PF')
        self.post(self.admin, root + '/contas', action='account', name='Banco', kind='bank',
                  opening='500', opened_on=self.today)
        self.post(self.admin, root + '/dividas', creditor='Credor fictício', label='Empréstimo',
                  amount='300', request_id=uuid4().hex)
        debt = root + '/dividas/1'
        for cents in ('150', '150'):
            self.post(self.admin, debt, action='installment', nature='principal', amount=cents,
                      due_on=self.today, competence=self.today, request_id=uuid4().hex)
        self.post(self.admin, root + '/compromissos/1', cash_account_id='1', amount='50',
                  paid_on=self.today, request_id=uuid4().hex)
        replacement = dict(action='renegotiate', new_due_on=self.today, new_months='2', principal='50',
                           charges='10', reference='Acordo de teste', request_id=uuid4().hex)
        for selected in (['1', '2'], ['2'], ['2']):
            self.post(self.admin, debt, replaced_id=selected, **replacement)
        page = self.admin.get(debt).get_data(as_text=True)
        for expected in ('R$ 220,00', 'R$ 150,00 substituídos por R$ 120,00', 'Acordo de teste'):
            self.assertIn(expected, page)
        with self.open_space_database(root) as db:
            self.assertEqual([row[0] for row in db.execute('SELECT commitment_id FROM commitment_cancellations')], [2])
            self.assertEqual(db.execute('SELECT COUNT(*) FROM debt_agreements').fetchone()[0], 1)
            self.assertEqual(sum(row['remaining_cents'] for row in finance.commitment_store.rows_for(db, pending_only=True)), 22000)

    def test_transfers_budget_and_partial_settlement_preserve_account_totals(self):
        root = self.space('Estúdio', 'PJ')
        for name, opening in (('Banco', '500.00'), ('Reserva', '0.00')):
            self.post(self.admin, root + '/contas', action='account', name=name, kind='bank',
                      opening=opening, opened_on=self.today)
        self.post(self.admin, root + '/expenses', description='Material', amount='12.345',
                  category='operacional', cash_account_id='1', date_incurred=self.today)
        transfer = dict(action='transfer', source_id='1', destination_id='2',
                        amount='100.12', occurred_on=self.today, request_id=uuid4().hex)
        for _ in range(2):
            self.post(self.admin, root + '/contas', **transfer)
        item = dict(label='Fornecedor', kind='payable', nature='operational', category='operacional',
                    competence=self.today, due_on=self.today, amount='60.00', installments='1', request_id=uuid4().hex)
        for _ in range(2):
            self.post(self.admin, root + '/compromissos', **item)
        payment = dict(cash_account_id='1', amount='20', paid_on=self.today, request_id=uuid4().hex)
        for _ in range(2):
            self.post(self.admin, root + '/compromissos/1', **payment)
        self.post(self.admin, root + '/compromissos/1', **dict(payment, request_id=uuid4().hex, amount='41'))
        self.post(self.admin, root + '/orcamento', month=self.today[:7], category='operacional', limit='30')
        with self.open_space_database(root) as db:
            self.assertEqual(db.execute('SELECT amount_cents FROM expenses').fetchone()[0], 1235)
            self.assertEqual(db.execute('SELECT COUNT(*) FROM cash_transfers').fetchone()[0], 1)
            self.assertEqual(db.execute('SELECT COUNT(*) FROM commitments').fetchone()[0], 1)
            self.assertEqual(db.execute('SELECT COUNT(*) FROM commitment_payments').fetchone()[0], 1)
            balances = [row['balance_cents'] for row in finance.cash.balances(db, self.today)]
            self.assertEqual(balances, [36753, 10012])
        budget = self.admin.get(root + '/orcamento').get_data(as_text=True)
        self.assertIn('R$ 32,35', budget)
        self.assertIn('R$ -2,35', budget)
        report = self.admin.get(root + '/export/monthly.csv').get_data(as_text=True)
        self.assertIn('Pagamentos operacionais,32.35', report)
        self.assertIn('Caixa operacional líquido,-32.35', report)
        forecast = self.admin.get(root + '/compromissos?period=months').get_data(as_text=True)
        self.assertIn('R$ -40,00', forecast)
        self.assertIn('R$ 427,65', forecast)
        dashboard = self.admin.get(root + '/').get_data(as_text=True)
        self.assertIn('Caixa livre estimado', dashboard)
        self.assertIn('R$ 427,65', dashboard)
        for _ in range(2):
            self.post(self.admin, root + '/contas/transferencias/1/estornar')
            self.post(self.admin, root + '/compromissos/1/pagamentos/1/estornar')
        with self.open_space_database(root) as db:
            self.assertEqual([row['balance_cents'] for row in finance.cash.balances(db, self.today)], [48765, 0])
            self.assertEqual(db.execute('SELECT COUNT(*) FROM cash_transfers').fetchone()[0], 2)

    def test_tax_snapshot_and_integer_totals(self):
        root = self.space('Relatórios', 'PJ')
        with self.open_space_database(root) as db, db:
            db.execute("INSERT INTO clients (name, person_type, created_at) VALUES ('Amostra', 'PJ', ?)", (self.today,))
            db.execute("INSERT INTO services (name, service_type, tax_rate, created_at) VALUES ('Serviço', 'operacional', 0.125, ?)",
                       (self.today,))
        values = dict(client_id='1', service_id='1', amount='1.00', channel='PJ', invoice_issued='on',
                      date_received=self.today, status='recebido')
        self.post(self.admin, root + '/transactions', **values)
        with self.open_space_database(root) as db, db:
            db.execute('UPDATE services SET tax_rate = 0.3 WHERE id = 1')
        self.post(self.admin, root + '/transactions/1/edit', **values)
        export = self.admin.get(root + '/export/monthly.csv').get_data(as_text=True)
        self.assertIn('Impostos Estimados,0.13', export)
        self.assertIn('Receita Líquida,0.87', export)

    def test_documented_transfer_between_spaces_keeps_consolidated_balance(self):
        personal = self.space('Pessoal', 'PF')
        business = self.space('Empresa', 'PJ')
        for root, opening in ((personal, '25.00'), (business, '900.00')):
            self.post(self.admin, root + '/contas', action='account', name='Banco', kind='bank',
                      opening=opening, opened_on=self.today)
        data = dict(
            source=f"{business.split('/')[-1]}:1", destination=f"{personal.split('/')[-1]}:1",
            amount='200.10', occurred_on=self.today, nature='reembolso', reference='Documento fictício 1',
            request_id=uuid4().hex,
        )
        self.assertEqual(self.post(self.viewer, '/espacos/transferencias', **data).status_code, 404)
        for _ in range(2):
            self.post(self.admin, '/espacos/transferencias', **data)
        page = self.admin.get('/espacos/transferencias').get_data(as_text=True)
        self.assertIn('R$ 925,00', page)
        self.assertIn('R$ 225,10', self.admin.get(personal + '/contas').get_data(as_text=True))
        self.assertIn('R$ 699,90', self.admin.get(business + '/contas').get_data(as_text=True))
        self.assertIn('Receita Bruta,0.0', self.admin.get(personal + '/export/monthly.csv').get_data(as_text=True))
        self.post(self.admin, '/espacos/transferencias/1/estornar')
        self.assertIn('R$ 25,00', self.admin.get(personal + '/contas').get_data(as_text=True))

    def test_monthly_installments_keep_original_day_when_possible(self):
        anchor = date(2028, 1, 31)
        self.assertEqual(plus_months(anchor, 1), date(2028, 2, 29))
        self.assertEqual(plus_months(anchor, 2), date(2028, 3, 31))

    def test_card_purchase_allocates_cents_and_invoice_only_deducts_payment(self):
        root = self.space('Cartões', 'PF')
        self.post(self.admin, root + '/contas', action='account', name='Conta', kind='bank',
                  opening='500', opened_on='2025-01-01')
        self.post(self.admin, root + '/cartoes', name='Cartão de teste', closing_day='20', due_day='5')
        route = root + '/cartoes/1'
        purchased_on = '2025-06-20'
        purchase = dict(action='purchase', label='Equipamento', category='operacional', installments='3',
                        purchased_on=purchased_on, amount='302.01', month='2025-07', request_id=uuid4().hex)
        self.post(self.admin, route, **purchase)
        self.post(self.admin, route, **purchase)
        self.assertEqual(self.admin.get(route + '?month=2025-07').status_code, 200)
        with self.open_space_database(root) as db:
            rows = db.execute('SELECT due_on, amount_cents FROM commitments ORDER BY due_on').fetchall()
            self.assertEqual([tuple(row) for row in rows],
                             [('2025-07-05', 10067), ('2025-08-05', 10067), ('2025-09-05', 10067)])
            self.assertEqual(finance.cash.balances(db, self.today)[0]['balance_cents'], 50000)
        payment = dict(action='payment', amount='100.67', cash_account_id='1', paid_on=self.today,
                       month='2025-07', request_id=uuid4().hex)
        for _ in range(2):
            self.post(self.admin, route, **payment)
        self.post(self.admin, root + '/cartoes/1/compras/1/cancelar', month='2025-07')
        with self.open_space_database(root) as db:
            self.assertEqual(finance.cash.balances(db, self.today)[0]['balance_cents'], 39933)
            self.assertEqual(db.execute('SELECT COUNT(*) FROM expenses').fetchone()[0], 0)
            self.assertIsNone(db.execute('SELECT voided_on FROM card_purchases').fetchone()[0])
        self.post(self.admin, root + '/compromissos/1/pagamentos/1/estornar')
        self.post(self.admin, root + '/cartoes/1/compras/1/cancelar', month='2025-07')
        with self.open_space_database(root) as db:
            self.assertEqual(finance.cash.balances(db, self.today)[0]['balance_cents'], 50000)
            self.assertIsNotNone(db.execute('SELECT voided_on FROM card_purchases').fetchone()[0])
        self.assertEqual(first_invoice_month(date(2025, 6, 21), 20, 5), date(2025, 8, 1))

    def test_version_two_migration_backs_up_cents_and_rolls_back_incomplete_upgrade(self):
        old_file = self.database.with_name('older.sqlite')
        with closing(sqlite3.connect(old_file)) as db, db:
            db.execute('''
                CREATE TABLE expenses (id INTEGER PRIMARY KEY, amount REAL NOT NULL,
                    date_incurred TEXT, description TEXT, category TEXT, is_fixed INTEGER, notes TEXT, created_at TEXT)
            ''')
            db.execute("INSERT INTO expenses (amount, date_incurred) VALUES (1.005, '2026-11-01')")
            db.execute("INSERT INTO expenses (amount, date_incurred) VALUES (1e18, '2026-11-01')")
            db.execute('PRAGMA user_version = 2')
        with patch.dict(finance.app.config, DATABASE=str(old_file)):
            with finance.app.app_context():
                db = finance.get_primary_db()
                with self.assertRaisesRegex(ValueError, 'fora da faixa monetária'), db:
                    finance.init_db()
                self.assertEqual(db.execute('PRAGMA user_version').fetchone()[0], 2)
                self.assertNotIn('amount_cents', [row[1] for row in db.execute('PRAGMA table_info(expenses)')])
                with db:
                    db.execute('UPDATE expenses SET amount = 3.456 WHERE id = 2')
                with db:
                    finance.init_db()
                self.assertEqual(db.execute('PRAGMA user_version').fetchone()[0], finance.SCHEMA_VERSION)
                self.assertEqual([row[0] for row in db.execute('SELECT amount_cents FROM expenses ORDER BY id')], [101, 346])
        backups = sorted(self.database.parent.glob(f'{old_file.stem}-pre-v{finance.SCHEMA_VERSION}-*.db'))
        self.assertEqual(len(backups), 2)
        with closing(sqlite3.connect(backups[0])) as db:
            self.assertEqual(db.execute('PRAGMA integrity_check').fetchone()[0], 'ok')
            self.assertEqual(db.execute('SELECT COUNT(*) FROM expenses').fetchone()[0], 2)

    def test_das_estimate_respects_reference_period_sublimit_and_factor_boundary(self):
        at_threshold = finance.calculate_das_advanced(7000.0, 120000.0, 33600.0, competence='2026-11')
        below = finance.calculate_das_advanced(7000.0, 120000.0, 33599.99, competence='2026-11')
        self.assertEqual((at_threshold['annex'], at_threshold['estimated_das']), ('III', 420.0))
        self.assertEqual((below['annex'], below['estimated_das']), ('V', 1085.0))
        self.assertIn('3.600.000', finance.calculate_das_advanced(7000, 3600000.01, 0)['error'])
        self.assertIn('2026', finance.calculate_das_advanced(7000, 120000, 0, competence='2027-01')['error'])

    def test_csv_preview_confirmation_reconciliation_deduplication_and_removal(self):
        root = self.space('Conciliação', 'PF')
        self.post(self.admin, root + '/contas', action='account', name='Banco', kind='bank',
                  opening='100', opened_on=self.today)
        self.post(self.admin, root + '/expenses', description='Mercado', amount='12.75',
                  category='outros', cash_account_id='1', date_incurred=self.today)
        statement = f"Ref;Data;Histórico;Valor\nA-1;{self.today};Compra no mercado;-12,75\n".encode()
        for batch in (1, 2):
            response = self.post(self.admin, root + '/conciliacao', cash_account_id='1', delimiter=';',
                                 reference_column='Ref', date_column='Data', description_column='Histórico',
                                 amount_column='Valor', csv=(io.BytesIO(statement), 'extrato.csv'))
            self.assertEqual(response.location, f'{root}/conciliacao/{batch}')
            preview = self.admin.get(response.location).get_data(as_text=True)
            self.assertIn('Compra no mercado', preview)
            if batch == 2:
                self.assertIn('Referência já importada', preview)
            self.post(self.admin, response.location, action='confirm')
        with self.open_space_database(root) as db:
            self.assertEqual(db.execute('SELECT COUNT(*) FROM statement_entries').fetchone()[0], 1)
            self.assertEqual(finance.cash.balances(db, self.today)[0]['balance_cents'], 8725)
        item = root + '/conciliacao/1/item/1'
        self.assertIn('Mercado', self.admin.get(item).get_data(as_text=True))
        self.post(self.admin, item, movement='expense:1')
        with self.open_space_database(root) as db:
            self.assertEqual(db.execute('SELECT matched_movement FROM statement_entries').fetchone()[0], 'expense:1')
        self.post(self.admin, root + '/conciliacao/1', action='reverse')
        self.assertEqual(self.admin.get(item).status_code, 404)
        with self.open_space_database(root) as db:
            self.assertEqual(finance.cash.balances(db, self.today)[0]['balance_cents'], 8725)
            self.assertEqual(db.execute('SELECT COUNT(*) FROM statement_preview').fetchone()[0], 2)

    def test_statement_links_multiple_movements_and_requires_reason_for_variance(self):
        root = self.space('Conciliação de divergências', 'PJ')
        earlier = (date.today() - timedelta(days=2)).isoformat()
        self.post(self.admin, root + '/contas', action='account', name='Conta', kind='bank',
                  opening='200', opened_on=earlier)
        for description, amount, when in (('Pagamento fracionado', '20', earlier), ('Complemento', '35', self.today)):
            self.post(self.admin, root + '/expenses', description=description, amount=amount,
                      category='outros', cash_account_id='1', date_incurred=when)
        document = f'Ref;Data;Histórico;Valor\nA;{self.today};Lote bancário;-50\nB;{self.today};Outro;-20\n'.encode()
        route = root + '/conciliacao'
        self.post(self.admin, route, cash_account_id='1', delimiter=';', reference_column='Ref',
                  date_column='Data', description_column='Histórico', amount_column='Valor',
                  csv=(io.BytesIO(document), 'extrato.csv'))
        self.post(self.admin, route + '/1', action='confirm')
        item = route + '/1/item/1'
        self.post(self.admin, item, movement=['expense:1', 'expense:2'])
        with self.open_space_database(root) as db:
            self.assertEqual(db.execute('SELECT COUNT(*) FROM statement_links').fetchone()[0], 0)
        self.post(self.admin, item, movement=['expense:1', 'expense:2'], note='Desconto bancário confirmado')
        page = self.admin.get(item).get_data(as_text=True)
        self.assertIn('Desconto bancário confirmado', page)
        self.assertIn('R$ 5,00', page)
        self.post(self.admin, route + '/1/item/2', movement='expense:1')
        with self.open_space_database(root) as db:
            self.assertEqual([tuple(row) for row in db.execute('SELECT movement, entry_id FROM statement_links')],
                             [('expense:1', 1), ('expense:2', 1)])
            self.assertEqual(finance.cash.balances(db, self.today)[0]['balance_cents'], 14500)
        self.post(self.admin, route + '/1', action='reverse')
        with self.open_space_database(root) as db:
            self.assertEqual(db.execute('SELECT COUNT(*) FROM statement_links').fetchone()[0], 0)

    def test_payroll_and_dividends_2026_tables(self):
        from core.payroll import estimate_dividends, estimate_payroll
        payroll = estimate_payroll(Decimal('1500'), 0, Decimal('0'), Decimal('100'))
        self.assertEqual((payroll['inss'], payroll['complement'], payroll['irrf']),
                         (Decimal('165.00'), Decimal('24.20'), Decimal('0')))
        payroll = estimate_payroll(Decimal('5000'), 0, Decimal('0'), Decimal('0'))
        self.assertEqual((payroll['irrf'], payroll['net']), (Decimal('0'), Decimal('4450.00')))
        self.assertEqual(estimate_dividends(Decimal('1'), Decimal('49999'), Decimal('0'))['monthly_tax'], 0)
        result = estimate_dividends(Decimal('10000'), Decimal('50000'), Decimal('300'))
        self.assertEqual(result['to_withhold'], Decimal('5700.00'))
        response = self.post(self.viewer, '/das/pro-labore-e-lucros', mode='payroll', month='2026-01',
                             gross='1500', dependents='0')
        self.assertIn('R$ 24,20', response.get_data(as_text=True))

    def test_crisis_plans_persist_scenarios_and_close_in_scope(self):
        root = self.space('Recuperação reservada', 'PF')
        route = root + '/planning/plano-de-crise'
        fields = dict(name='Ajuste de caixa', due_on=self.today, notes='Negociar vencimentos com fornecedores',
                      revenue='500', essentials='300', taxes='50', installments='100', lost_revenue='150',
                      extra_cost='20', reductions='30', extra_revenue='70', request_id=uuid4().hex)
        for _ in range(2):
            self.post(self.admin, route, **fields)
        self.assertEqual(self.viewer.get(route).status_code, 404)
        page = self.admin.get(route).get_data(as_text=True)
        for amount in ('R$ 50,00', 'R$ -120,00', 'R$ -20,00'):
            self.assertIn(amount, page)
        self.post(self.admin, route + '/1/concluir')
        with self.open_space_database(root) as db:
            rows = db.execute('SELECT completed_on FROM crisis_plans').fetchall()
            self.assertEqual([row[0] for row in rows], [self.today])

    def test_portfolio_transfers_preserve_assets_and_exclude_operating_expenses(self):
        root = self.space('Investimentos pessoais', 'PF')
        self.post(self.admin, root + '/contas', action='account', name='Banco', kind='bank',
                  opening='1000', opened_on=self.today)
        route = root + '/patrimonio/carteiras'
        self.post(self.admin, route, name='Carteira fictícia')
        detail = route + '/1'
        key = uuid4().hex
        for _ in range(2):
            self.post(self.admin, detail, action='deposit', account_id='1', occurred_on=self.today,
                      amount='250', fees='5', request_id=key)
        self.post(self.admin, detail, action='mark', amount='280', request_id=uuid4().hex)
        self.post(self.admin, detail, action='withdraw', account_id='1', occurred_on=self.today,
                  amount='50', taxes='10', request_id=uuid4().hex)
        self.assertEqual(self.viewer.get(detail).status_code, 404)
        with self.open_space_database(root) as db:
            self.assertEqual(finance.cash.balances(db, self.today)[0]['balance_cents'], 78500)
            self.assertEqual(finance.investments.positions(db)[0]['estimated'], 23000)
            self.assertEqual(dict(finance.cash.month_flow(db, *finance.month_to_date_range(self.today[:7]),
                                                         self.today))['Pagamentos operacionais'], 0)
        self.assertIn('R$ 1.015,00', self.admin.get(root + '/patrimonio').get_data(as_text=True))

    def test_consolidated_balances_open_unvisited_v8_space_and_keep_legacy_statement_match(self):
        root = self.space('Espaço legado da versão 8', 'PJ')
        self.post(self.admin, root + '/contas', action='account', name='Banco', kind='bank',
                  opening='70', opened_on=self.today)
        with self.open_space_database(root) as db, db:
            batch = db.execute(
                "INSERT INTO statement_batches (cash_account_id, state, imported_at) VALUES (1, 'confirmed', ?)",
                (self.today,),
            ).lastrowid
            db.execute('''
                INSERT INTO statement_entries (batch_id, cash_account_id, bank_reference, date_posted, description,
                                               amount_cents, matched_movement) VALUES (?, 1, 'EX', ?, 'Legado', -100, 'expense:7')
            ''', (batch, self.today))
            for name in ('statement_reviews', 'statement_links', 'portfolio_marks', 'portfolio_movements', 'portfolios'):
                db.execute(f'DROP TABLE {name}')
            db.execute('PRAGMA user_version = 8')
        page = self.admin.get('/espacos/transferencias').get_data(as_text=True)
        self.assertIn('R$ 70,00', page)
        with self.open_space_database(root) as db:
            self.assertEqual(db.execute('SELECT movement FROM statement_links').fetchone()[0], 'expense:7')

    def test_investment_and_debt_scenarios(self):
        growth = project_investment(*map(Decimal, ('1000', '100', '12', '0', '1')))
        self.assertEqual(growth['nominal'], Decimal('2200.00'))
        self.assertLess(growth['real'], growth['nominal'])
        loss = project_investment(*map(Decimal, ('1000', '0', '1', '-10', '0')))
        self.assertEqual(loss['growth'], Decimal('-100.00'))
        debt = compare_debt_payment(*map(Decimal, ('1000', '1', '200', '400', '500', '300')))
        self.assertLess(debt['early_months'], debt['normal_months'])
        self.assertLess(debt['early_total'], debt['normal_total'])
        self.assertEqual(debt['reserve_gap'], Decimal('200'))

    def test_reserve_goals_and_latest_valuations_without_double_counting_cash(self):
        root = self.space('Patrimônio', 'PF')
        self.post(self.admin, root + '/contas', action='account', name='Reserva', kind='reserve',
                  opening='200', opened_on=self.today)
        self.post(self.admin, root + '/patrimonio', action='goal', cash_account_id='1',
                  name='Emergência', amount='500', target_date='')
        self.post(self.admin, root + '/patrimonio', action='valuation', name='Equipamento',
                  kind='asset', amount='1200', valued_on='2025-01-01')
        self.post(self.admin, root + '/patrimonio', action='valuation', name='Equipamento',
                  kind='asset', amount='1000', valued_on=self.today)
        self.post(self.admin, root + '/patrimonio', action='valuation', name='Saldo a quitar',
                  kind='liability', amount='350', valued_on=self.today)
        output = self.admin.get(root + '/patrimonio').get_data(as_text=True)
        self.assertIn('R$ 850,00', output)
        self.assertIn('R$ 200,00 de R$ 500,00', output)
        self.assertNotIn('R$ 1.200,00', output)

    def test_contract_proposal_is_excluded_until_activation_and_end_preserves_receipts(self):
        root = self.space('Operação comercial', 'PJ')
        self.post(self.admin, root + '/contas', action='account', name='Banco', kind='bank',
                  opening='0', opened_on=self.today)
        self.post(self.admin, root + '/contratos', name='Projeto teste', client='Cliente fictício',
                  months='2', price='75.50', due_on=self.today, request_id=uuid4().hex)
        with self.open_space_database(root) as db:
            self.assertEqual(db.execute('SELECT COUNT(*) FROM commitments').fetchone()[0], 0)
        for _ in range(2):
            self.post(self.admin, root + '/contratos/1', action='activate')
        self.post(self.admin, root + '/compromissos/1', cash_account_id='1', amount='50',
                  paid_on=self.today, request_id=uuid4().hex)
        self.assertIn('R$ 75,50', self.admin.get(root + '/contratos').get_data(as_text=True))
        self.assertIn('R$ 50,00', self.admin.get(root + '/contratos').get_data(as_text=True))
        self.assertEqual(self.viewer.get(root + '/contratos/1').status_code, 404)
        self.post(self.admin, root + '/contratos/1', action='end')
        followup = self.post(self.admin, root + '/compromissos/2', cash_account_id='1', amount='5',
                             paid_on=self.today, request_id=uuid4().hex)
        self.assertEqual(followup.status_code, 404)
        with self.open_space_database(root) as db:
            self.assertEqual(db.execute('SELECT COUNT(*) FROM commitments').fetchone()[0], 2)
            self.assertEqual(db.execute('SELECT commitment_id FROM commitment_cancellations').fetchone()[0], 2)
        report = self.admin.get(root + '/export/monthly.csv').get_data(as_text=True)
        self.assertIn('Recebimentos operacionais,50.0', report)

    def test_contract_links_to_client_and_preserves_name_on_deletion(self):
        root = self.space('Contratos vinculados', 'PJ')
        self.post(self.admin, root + '/clients', name='Cliente cadastrado', person_type='PJ')
        route = root + '/contratos'
        self.post(self.admin, route, name='Contrato fictício', client_id='1',
                  months='1', price='300', due_on=self.today, request_id=uuid4().hex)
        self.assertIn('Abrir cliente cadastrado', self.admin.get(route + '/1').get_data(as_text=True))
        self.post(self.admin, route + '/1', action='activate')
        self.assertIn('1 de 1 propostas iniciais', self.admin.get(route).get_data(as_text=True))
        self.post(self.admin, root + '/clients/1/delete')
        content = self.admin.get(route + '/1').get_data(as_text=True)
        self.assertIn('Cliente cadastrado', content)
        self.assertNotIn('Abrir cliente cadastrado', content)

    def test_contract_adjustment_and_renewal_preserve_prior_receivables(self):
        root = self.space('Revisão comercial', 'PJ')
        contracts = root + '/contratos'
        detail = contracts + '/1'
        start = date.today().replace(day=1)
        dates = [finance.agreements.plus_months(start, i).isoformat() for i in range(5)]
        self.post(self.admin, root + '/contas', action='account', name='Banco', kind='bank',
                  opening='0', opened_on=self.today)
        self.post(self.admin, contracts, name='Contrato de teste', client='Cliente fictício',
                  months='4', price='100', due_on=dates[0], request_id=uuid4().hex)
        self.post(self.admin, detail, action='activate')
        self.post(self.admin, root + '/compromissos/2', cash_account_id='1', amount='50',
                  paid_on=self.today, request_id=uuid4().hex)
        self.post(self.admin, root + '/compromissos/3', cash_account_id='1', amount='100',
                  paid_on=self.today, request_id=uuid4().hex)
        self.post(self.admin, root + '/compromissos/3/pagamentos/2/estornar')
        member_route = '/espacos/' + root.rsplit('/', 1)[-1] + '/membros'
        self.post(self.admin, member_route, username='auditor', role='viewer')
        adjustment = dict(action='adjust', effective_on=dates[1], price='120.45', request_id=uuid4().hex)
        self.assertEqual(self.post(self.viewer, detail, **adjustment).location, root + '/')
        for _ in range(2):
            self.post(self.admin, detail, **adjustment)
        page = self.viewer.get(detail).get_data(as_text=True)
        self.assertIn('Histórico de reajustes', page)
        self.assertNotIn('Aplicar reajuste', page)
        with self.open_space_database(root) as db:
            self.assertEqual([row[0] for row in db.execute('SELECT amount_cents FROM commitments ORDER BY id')],
                             [10000, 10000, 10000, 12045])
            event, = db.execute('SELECT amount_cents, affected_count FROM contract_adjustments')
            self.assertEqual(tuple(event), (12045, 1))
            self.assertIsNotNone(db.execute('SELECT reversed_on FROM commitment_payments WHERE id=2').fetchone()[0])
        self.assertIn('R$ 120,45', self.admin.get(contracts + '?month=' + dates[3][:7]).get_data(as_text=True))

        renewal = dict(action='renew', months='2', price='130', request_id=uuid4().hex)
        self.assertEqual(self.post(self.admin, detail, due_on=dates[3], **renewal).location, detail)
        self.assertEqual(self.post(self.viewer, detail, due_on=dates[4], **renewal).location, root + '/')
        for _ in range(2):
            self.assertEqual(self.post(self.admin, detail, due_on=dates[4], **renewal).location, contracts + '/2')
        self.assertEqual(self.post(self.admin, detail, due_on=dates[4], **{**renewal, 'request_id': uuid4().hex}).location, detail)
        self.assertIn('Ver contrato anterior', self.admin.get(contracts + '/2').get_data(as_text=True))
        with self.open_space_database(root) as db:
            self.assertEqual(db.execute('SELECT COUNT(*) FROM commercial_contracts').fetchone()[0], 2)
            self.assertEqual(db.execute('SELECT COUNT(*) FROM commitments').fetchone()[0], 4)
        self.post(self.admin, contracts + '/2', action='activate')
        with self.open_space_database(root) as db:
            self.assertEqual(db.execute('SELECT COUNT(*) FROM commitments').fetchone()[0], 6)
        self.assertIn('R$ 130,00', self.admin.get(contracts + '?month=' + dates[4][:7]).get_data(as_text=True))

    def test_opening_v6_workspace_preserves_contracts_and_creates_upgrade_backup(self):
        root = self.space('Contratos legados', 'PJ')
        self.post(self.admin, root + '/contratos', name='Contrato legado', client='Cliente',
                  months='1', price='100', due_on=self.today, request_id=uuid4().hex)
        with self.open_space_database(root) as db, db:
            for table in ('das_revisions', 'das_periods', 'debt_agreements', 'recurrence_rules'):
                db.execute(f'DROP TABLE {table}')
            db.execute('DROP INDEX idx_contract_client')
            db.execute('ALTER TABLE commercial_contracts DROP COLUMN client_id')
            db.execute('ALTER TABLE users DROP COLUMN theme')
            db.execute('PRAGMA user_version = 6')
        self.assertIn('Contrato legado', self.admin.get(root + '/contratos/1').get_data(as_text=True))
        self.assertEqual(self.admin.get(root + '/das/controle').status_code, 200)
        self.assertEqual(self.admin.get(root + '/compromissos/recorrencias').status_code, 200)
        workspace_id = root.rsplit('/', 1)[-1]
        backup, = (self.database.parent / 'espacos').glob(f'{workspace_id}-pre-v{finance.SCHEMA_VERSION}-*.db')
        with closing(sqlite3.connect(backup)) as db:
            self.assertEqual(db.execute('PRAGMA user_version').fetchone()[0], 6)
            self.assertEqual(db.execute('SELECT monthly_cents FROM commercial_contracts').fetchone()[0], 10000)

    def test_debt_separates_payoff_quote_from_schedule_and_principal_from_expense(self):
        root = self.space('Dívidas de teste', 'PF')
        self.post(self.admin, root + '/contas', action='account', name='Banco', kind='bank',
                  opening='500', opened_on=self.today)
        self.post(self.admin, root + '/dividas', creditor='Credor fictício', label='Empréstimo informado',
                  amount='300', annual_cet='27.25', request_id=uuid4().hex)
        self.post(self.admin, root + '/dividas/1', action='payoff', payoff='250', payoff_date=self.today)
        due = (date.today() + timedelta(days=3)).isoformat()
        for nature, amount in (('principal', '300'), ('operational', '20')):
            self.post(self.admin, root + '/dividas/1', action='installment', nature=nature, amount=amount,
                      due_on=due, competence=self.today, request_id=uuid4().hex)
        detail = self.admin.get(root + '/dividas/1').get_data(as_text=True)
        for value in ('R$ 250,00', 'R$ 320,00', '27,25%'):
            self.assertIn(value, detail)
        for identifier, amount in ((1, '30'), (2, '5')):
            self.post(self.admin, f'{root}/compromissos/{identifier}', cash_account_id='1', amount=amount,
                      paid_on=self.today, request_id=uuid4().hex)
        report = self.admin.get(root + '/export/monthly.csv').get_data(as_text=True)
        self.assertIn('Pagamentos operacionais,5.0', report)
        self.assertIn('Amortização de principal,30.0', report)
        self.assertIn('R$ 465,00', self.admin.get(root + '/contas').get_data(as_text=True))

    def test_ofx_banking_uses_existing_preview_and_deduplication(self):
        root = self.space('Extrato bancário', 'PF')
        self.post(self.admin, root + '/contas', action='account', name='Banco', kind='bank',
                  opening='100', opened_on=self.today)
        timestamp = self.today.replace('-', '') + '120000[-3:BRT]'
        document = f'''OFXHEADER:100
DATA:OFXSGML
CHARSET:1252

<OFX><STMTRS><CURDEF>BRL
<BANKTRANLIST><STMTTRN>
<DTPOSTED>{timestamp}
<TRNAMT>-12.37
<FITID>PX-01
<NAME>Serviço
<MEMO>Compra &amp; teste
</STMTTRN></BANKTRANLIST></STMTRS></OFX>'''.encode('cp1252')
        for index in (1, 2):
            response = self.post(self.admin, root + '/conciliacao', cash_account_id='1', format='ofx',
                                 csv=(io.BytesIO(document), 'banco.ofx'))
            self.assertEqual(response.location, f'{root}/conciliacao/{index}')
            if index == 2:
                self.assertIn('Referência já importada', self.admin.get(response.location).get_data(as_text=True))
            self.post(self.admin, response.location, action='confirm')
        with self.open_space_database(root) as db:
            rows = db.execute('SELECT description, amount_cents FROM statement_entries').fetchall()
            self.assertEqual([tuple(row) for row in rows], [('Serviço · Compra & teste', -1237)])
            self.assertEqual(finance.cash.balances(db, self.today)[0]['balance_cents'], 10000)
        with self.assertRaisesRegex(ValueError, 'BRL'):
            parse_ofx(document.replace(b'BRL', b'USD'))
        with self.assertRaisesRegex(ValueError, 'um único extrato'):
            parse_ofx(document.replace(b'</OFX>', b'<STMTRS></STMTRS></OFX>'))

    def test_opening_v3_workspace_preserves_balance_and_creates_upgrade_backup(self):
        root = self.space('Espaço legado', 'PF')
        self.post(self.admin, root + '/contas', action='account', name='Conta', kind='bank',
                  opening='43.21', opened_on=self.today)
        with self.open_space_database(root) as db, db:
            for table in ('debt_agreements', 'contract_renewals', 'contract_adjustments', 'contract_commitments',
                          'debt_commitments', 'commercial_contracts', 'debts', 'commitment_cancellations'):
                db.execute(f'DROP TABLE {table}')
            db.execute('PRAGMA user_version = 3')
        self.assertEqual(self.admin.get(root + '/contratos').status_code, 200)
        self.assertIn('R$ 43,21', self.admin.get(root + '/contas').get_data(as_text=True))
        workspace_id = root.rsplit('/', 1)[-1]
        backup, = (self.database.parent / 'espacos').glob(f'{workspace_id}-pre-v{finance.SCHEMA_VERSION}-*.db')
        with closing(sqlite3.connect(backup)) as db:
            self.assertEqual(db.execute('PRAGMA user_version').fetchone()[0], 3)
            self.assertEqual(db.execute('SELECT opening_cents FROM cash_accounts').fetchone()[0], 4321)

    def test_alerts_preserve_action_history_and_workspace_permissions(self):
        root = self.space('Agenda reservada', 'PJ')
        self.post(self.admin, root + '/contas', action='account', name='Banco', kind='bank',
                  opening='40', opened_on=self.today)
        self.post(self.admin, root + '/expenses', description='Aquisição', category='outros',
                  amount='13.50', date_incurred=self.today)
        self.post(self.admin, root + '/orcamento', month=self.today[:7], category='outros', limit='10')
        due = (date.today() + timedelta(days=3)).isoformat()
        self.post(self.admin, root + '/compromissos', label='Fornecedor fictício', kind='payable',
                  nature='operational', category='outros', competence=self.today, due_on=due,
                  amount='50', installments='1', request_id=uuid4().hex)
        route = root + '/alertas'
        page = self.admin.get(route).get_data(as_text=True)
        for item in ('Fornecedor fictício', 'Orçamento excedido', 'R$ 3,50', 'Saldo projetado negativo'):
            self.assertIn(item, page)
        self.assertEqual(self.viewer.get(route).status_code, 404)
        member_route = '/espacos/' + root.rsplit('/', 1)[-1] + '/membros'
        self.post(self.admin, member_route, username='auditor', role='viewer')
        key = f'commitment:1:{due}:due'
        self.assertEqual(self.viewer.get(route).status_code, 200)
        self.assertEqual(self.post(self.viewer, route, alert_key=key, action='ignored').location, root + '/')
        for _ in range(2):
            self.post(self.admin, route, alert_key=key, action='planned', note='Confirmar vencimento')
        with self.open_space_database(root) as db:
            self.assertEqual(db.execute('SELECT COUNT(*) FROM alert_actions').fetchone()[0], 1)
        self.post(self.admin, root + '/compromissos/1', cash_account_id='1', amount='50',
                  paid_on=self.today, request_id=uuid4().hex)
        self.assertIn('Ações planejadas sem alerta atual', self.admin.get(route).get_data(as_text=True))
        self.post(self.admin, route, alert_key=key, action='done', note='Pagamento confirmado')
        with self.open_space_database(root) as db:
            self.assertEqual([row[0] for row in db.execute('SELECT action FROM alert_actions ORDER BY id')], ['planned', 'done'])
        other_space = self.space('Sem alertas', 'PF')
        self.assertNotIn('Pagamento confirmado', self.admin.get(other_space + '/alertas').get_data(as_text=True))

    def test_concentration_alert_excludes_pending_and_checks_data_minimum(self):
        root = self.space('Receitas em teste', 'PJ')
        for name in ('Ateliê fictício', 'Estúdio fictício'):
            self.post(self.admin, root + '/clients', name=name, person_type='PJ')
        self.post(self.admin, root + '/services', name='Serviço fictício', service_type='Operacional', tax_rate='0')
        rows = [(1, '40', 'recebido'), (1, '20', 'recebido'), (2, '900', 'a_receber'), (2, '40', 'recebido')]
        for index, (client, amount, state) in enumerate(rows, start=1):
            self.post(self.admin, root + '/transactions', client_id=str(client), service_id='1', amount=amount,
                      status=state, date_received=self.today, channel='PJ')
            page = self.admin.get(root + '/alertas').get_data(as_text=True)
            if index < 4:
                self.assertNotIn('Concentração de receita', page)
        self.assertIn('Concentração de receita · Ateliê fictício', page)
        self.assertIn('60,00%', page)

    def test_calendar_exports_pending_month_and_stable_ical_alarm(self):
        root = self.space('Agenda teste', 'PF')
        title = 'Revisão de tarefa; ' + 'á' * 65
        for label, due in ((title, '2027-01-15'), ('Fora do mês', '2027-02-01')):
            self.post(self.admin, root + '/compromissos', label=label, kind='receivable',
                      nature='operational', category='outros', competence=due, due_on=due,
                      amount='20', installments='1', request_id=uuid4().hex)
        month_route = root + '/agenda?month=2027-01'
        self.assertIn(title, self.admin.get(month_route).get_data(as_text=True))
        route = root + '/agenda.ics?month=2027-01'
        self.assertEqual(self.viewer.get(route).status_code, 404)
        downloaded = self.admin.get(route)
        self.assertEqual(downloaded.mimetype, 'text/calendar')
        self.assertIn('infinance-agenda-2027-01.ics', downloaded.headers['Content-Disposition'])
        data = downloaded.get_data(as_text=True)
        self.assertIn('DTSTART;VALUE=DATE:20270115\r\n', data)
        self.assertIn('TRIGGER:-P1D\r\n', data)
        self.assertIn(r'Revisão de tarefa\;', data)
        self.assertNotIn('Fora do mês', data)
        self.assertTrue(all(len(line.encode('utf-8')) <= 75 for line in data.split('\r\n')))
        event_id, = (line for line in data.split('\r\n') if line.startswith('UID:'))
        self.assertIn(event_id, self.admin.get(route).get_data(as_text=True))

    def test_opening_v4_workspace_creates_alert_storage_with_backup(self):
        root = self.space('Agenda legada', 'PF')
        self.post(self.admin, root + '/compromissos', label='Vencimento existente', kind='payable',
                  nature='operational', category='outros', competence=self.today, due_on=self.today,
                  amount='5', installments='1', request_id=uuid4().hex)
        with self.open_space_database(root) as db, db:
            db.execute('DROP TABLE alert_actions')
            db.execute('DROP TABLE calendar_identity')
            db.execute('PRAGMA user_version = 4')
        self.assertIn('Vencimento existente', self.admin.get(root + '/alertas').get_data(as_text=True))
        self.assertIn('BEGIN:VEVENT', self.admin.get(root + '/agenda.ics').get_data(as_text=True))
        workspace_id = root.rsplit('/', 1)[-1]
        backup, = (self.database.parent / 'espacos').glob(f'{workspace_id}-pre-v{finance.SCHEMA_VERSION}-*.db')
        with closing(sqlite3.connect(backup)) as db:
            self.assertEqual(db.execute('PRAGMA user_version').fetchone()[0], 4)
            self.assertEqual(db.execute('SELECT amount_cents FROM commitments').fetchone()[0], 500)
