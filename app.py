from __future__ import annotations

import csv
import hashlib
import io
import json
import logging
import os
import re
import secrets
import sqlite3
import sys
import threading
import time
import webbrowser
from collections import OrderedDict
from collections.abc import Iterable
from contextlib import closing, contextmanager
from datetime import date, datetime, timedelta
from decimal import Decimal
from functools import wraps
from math import isfinite
from pathlib import Path
from typing import Any
from uuid import uuid4

import click
from flask import Flask, Response, abort, flash, g, redirect, render_template, request, send_file, session, url_for
from werkzeug.security import check_password_hash, generate_password_hash

from core.access_control import VALID_ROLES, has_permission
from core.accounts import USERNAME, new_recovery_code, normalize_email, recovery_code_digest, valid_email, valid_password
from core.database_backup import backup_database
from core.planning import compare_debt_payment, compare_debt_strategies, parse_number, project_investment, recovery_scenario, service_price
from core import workspaces as workspace_store
from core import agreements, alerts, assets, cards, cash, commitments as commitment_store, crisis, email_reminders, investments, payroll, recurrences, recovery_mail, search, statement_import, tax_register, updates
from core.money import migrate_legacy_amounts, reais, tax_cents, to_cents
from core.fiscal import PGDAS_MANUAL, RULE_SOURCE, RULE_YEAR, SUBLIMIT_SOURCE, calculate_das_advanced, simulate_grouped_das

try:
    from openpyxl import Workbook
except Exception:
    Workbook = None

try:
    from reportlab.lib.pagesizes import A4
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    from reportlab.pdfgen import canvas
    from reportlab.lib.utils import simpleSplit
except Exception:
    A4 = None
    pdfmetrics = None
    TTFont = None
    canvas = None

try:
    from waitress import create_server as create_waitress_server
except Exception:
    create_waitress_server = None

SOURCE_DIR = Path(__file__).resolve().parent
IS_FROZEN = getattr(sys, 'frozen', False)
BASE_DIR = Path(getattr(sys, '_MEIPASS', SOURCE_DIR)).resolve() if IS_FROZEN else SOURCE_DIR
APP_VERSION = json.loads((BASE_DIR / 'package.json').read_text(encoding='utf-8'))['version']


def resolve_data_dir() -> Path:
    explicit = (os.getenv('INFINANCE_DATA_DIR') or '').strip()
    if explicit:
        return Path(explicit).expanduser().resolve()
    if not IS_FROZEN:
        return SOURCE_DIR
    if sys.platform == 'win32':
        return Path(os.getenv('LOCALAPPDATA') or Path.home() / 'AppData' / 'Local') / 'INFinance'
    if sys.platform == 'darwin':
        return Path.home() / 'Library' / 'Application Support' / 'INFinance'
    return Path(os.getenv('XDG_DATA_HOME') or Path.home() / '.local' / 'share') / 'infinance'


DATA_DIR = resolve_data_dir()
DATA_DIR.mkdir(parents=True, exist_ok=True, mode=0o700)
DATABASE = DATA_DIR / 'infinance.db'
PDF_FONT_NAME = 'INFinanceUnicode'
SECRET_FILE = DATA_DIR / '.infinance.secret'
SETUP_PASSWORD_FILE = DATA_DIR / '.infinance-setup'
SCHEMA_VERSION = 11
_SMTP_SETTINGS_LOCK = threading.Lock()
_BOOTSTRAP_LOCK = threading.Lock()
_BOOTSTRAP_ONCE = threading.Event()
_LOGIN_LOCK = threading.Lock()
_LOGIN_ATTEMPTS: OrderedDict[str, tuple[float, int]] = OrderedDict()
_DUMMY_PASSWORD_HASH = generate_password_hash(secrets.token_urlsafe(24))

AUTHORS = [
    {
        'name': 'INformigados',
        'role': 'Criador e desenvolvedor principal',
        'github_url': 'https://github.com/informigados',
        'github_display': 'github.com/informigados',
        'image': 'images/authors/informigados.webp',
    },
    {
        'name': 'Alex Brito',
        'role': 'Co-desenvolvedor',
        'github_url': 'https://github.com/alexbritodev',
        'github_display': 'github.com/alexbritodev',
        'image': 'images/authors/alex-brito-dev.webp',
    },
]

PUBLIC_ENDPOINTS = {
    'static',
    'login',
    'register_account',
    'registration_availability',
    'recover_account',
    'favicon_legacy',
}

POST_LOGIN_ENDPOINTS = {
    'dashboard',
    'about',
    'help_page',
    'company',
    'clients',
    'services',
    'transactions',
    'expenses',
    'simulator',
    'das_advanced',
    'das_grouped',
    'owner_tax_estimates',
    'tax_register',
    'finance_search',
    'monthly_report',
    'planning',
    'debt_strategies',
    'crisis_plans',
    'users',
    'workspaces',
    'workspace_transfers',
    'cash_accounts',
    'credit_cards',
    'expense_budget',
    'commitments',
    'recurrence_list',
    'bank_statements',
    'assets',
    'investment_portfolios',
    'contracts',
    'debts',
    'financial_alerts',
    'financial_calendar',
}
POST_LOGIN_SESSION_KEY = '_post_login_endpoint'
POST_LOGIN_WORKSPACE_KEY = '_post_login_workspace'

ADMIN_ENDPOINTS = {
    'users',
    'update_user_role',
    'update_user_shared_access',
    'email_settings',
    'approve_user',
}

WRITE_METHODS = {'POST', 'PUT', 'PATCH', 'DELETE'}
WRITE_EXEMPT_ENDPOINTS = {
    'logout', 'change_password', 'account_settings', 'simulator', 'das_advanced', 'das_grouped', 'planning', 'debt_strategies',
    'workspaces', 'workspace_members', 'workspace_transfers', 'reverse_workspace_transfer',
    'owner_tax_estimates', 'about', 'update_theme', 'notification_settings',
}
UNSCOPED_ENDPOINTS = PUBLIC_ENDPOINTS | {
    'logout', 'users', 'approve_user', 'delete_user', 'update_user_username', 'update_user_role',
    'update_user_shared_access', 'account_settings', 'update_theme', 'change_password', 'about', 'workspaces', 'workspace_members',
    'workspace_transfers', 'reverse_workspace_transfer', 'notification_settings', 'email_settings', 'help_page',
}
WORKSPACE_ENDPOINTS: set[str] = set()
RECURRENCE_VIEWS = {
    'dashboard', 'commitments', 'financial_alerts', 'financial_calendar',
    'export_financial_calendar', 'desktop_reminder', 'recurrence_list',
}
CLIENTS_PER_PAGE = 12
SERVICES_PER_PAGE = 12
TRANSACTIONS_PER_PAGE = 20
EXPENSES_PER_PAGE = 20
CSRF_EXPIRED_MESSAGE = 'Sua sessão expirou ou o formulário está desatualizado. Recarregue a página e tente novamente.'


def resolve_secret_key() -> str:
    env_key = os.getenv('INFINANCE_SECRET_KEY') or os.getenv('SECRET_KEY')
    if env_key:
        return env_key

    if SECRET_FILE.exists():
        file_key = SECRET_FILE.read_text(encoding='utf-8').strip()
        if file_key:
            return file_key

    # Fallback seguro para execução local com persistência em arquivo.
    generated = secrets.token_hex(32)
    try:
        with open(SECRET_FILE, 'w', encoding='utf-8',
                  opener=lambda path, flags: os.open(path, flags, 0o600)) as secret_file:
            secret_file.write(generated)
    except OSError as exc:
        logging.getLogger(__name__).warning('Nao foi possivel persistir SECRET_FILE: %s', exc)
    return generated


def resolve_session_cookie_secure() -> bool:
    explicit = (os.getenv('INFINANCE_SESSION_COOKIE_SECURE') or '').strip().lower()
    if explicit in {'1', 'true', 'yes', 'on'}:
        return True
    if explicit in {'0', 'false', 'no', 'off'}:
        return False

    host_raw = (os.getenv('INFINANCE_HOST') or os.getenv('FLASK_RUN_HOST') or '127.0.0.1').strip().lower()
    return host_raw not in {'127.0.0.1', 'localhost', '::1'}

app = Flask(
    __name__,
    template_folder=str(BASE_DIR / 'templates'),
    static_folder=str(BASE_DIR / 'static'),
)
app.config['SECRET_KEY'] = resolve_secret_key()
app.config['DATABASE'] = str(DATABASE)
app.config['SESSION_COOKIE_HTTPONLY'] = True
app.config['SESSION_COOKIE_SAMESITE'] = 'Lax'
app.config['SESSION_COOKIE_SECURE'] = resolve_session_cookie_secure()
app.config['MAX_CONTENT_LENGTH'] = 1024 * 1024
app.config['ALLOW_LOCAL_SETUP'] = False
app.config['INFINANCE_DESKTOP'] = False

SERVICE_TYPES = {
    'operacional': {'label': 'Operacional / Gestão / Suporte', 'default_rate': 0.06},
    'intelectual': {'label': 'Intelectual / Desenvolvimento / Consultoria', 'default_rate': 0.155},
    'personalizado': {'label': 'Personalizado', 'default_rate': 0.0},
}

CHANNELS = {
    'PJ': 'Pessoa Jurídica',
    'PF': 'Pessoa Física',
}

TRANSACTION_STATUS = {
    'recebido': 'Recebido',
    'a_receber': 'A receber',
    'parcial': 'Parcial',
}

EXPENSE_CATEGORIES = {
    'impostos': 'Impostos e Taxas',
    'ferramentas': 'Ferramentas e Software',
    'operacional': 'Operacional',
    'marketing': 'Marketing',
    'financeiro': 'Financeiro',
    'outros': 'Outros',
}

ANNEX_OPTIONS = {
    'I': 'Anexo I',
    'II': 'Anexo II',
    'III': 'Anexo III',
    'IV': 'Anexo IV',
    'V': 'Anexo V',
    'III_V': 'Anexo III ou V (Fator R)',
}

ALLOWED_SCHEMA_ALTERS: dict[str, dict[str, str]] = {
    'users': {
        'email': 'TEXT',
        'is_approved': 'INTEGER NOT NULL DEFAULT 1 CHECK (is_approved IN (0, 1))',
        'shared_access': 'INTEGER NOT NULL DEFAULT 1 CHECK (shared_access IN (0, 1))',
        'recovery_code_hash': 'TEXT',
        'email_reset_hash': 'TEXT',
        'email_reset_expires': 'INTEGER',
        'email_reminders': 'INTEGER NOT NULL DEFAULT 0 CHECK (email_reminders IN (0, 1))',
        'email_reminder_retry_at': 'INTEGER',
        'email_reminder_sent': 'TEXT',
        'theme': "TEXT NOT NULL DEFAULT 'dark' CHECK (theme IN ('dark', 'light'))",
    },
    'transactions': {
        'status': "TEXT NOT NULL DEFAULT 'recebido'",
        'invoice_number': 'TEXT',
        'invoice_description': 'TEXT',
        'expected_pf_tax': 'REAL NOT NULL DEFAULT 0',
        'amount_cents': "INTEGER CHECK (typeof(amount_cents) IN ('integer', 'null'))",
        'expected_pf_tax_cents': "INTEGER CHECK (typeof(expected_pf_tax_cents) IN ('integer', 'null'))",
        'tax_rate_snapshot': 'TEXT',
        'cash_account_id': 'INTEGER REFERENCES cash_accounts(id)',
    },
    'expenses': {
        'amount_cents': "INTEGER CHECK (typeof(amount_cents) IN ('integer', 'null'))",
        'cash_account_id': 'INTEGER REFERENCES cash_accounts(id)',
    },
    'services': {
        'cnae_description': 'TEXT',
        'annex': "TEXT NOT NULL DEFAULT 'III'",
        'factor_r_applicable': 'INTEGER NOT NULL DEFAULT 1',
    },
    'commercial_contracts': {
        'client_id': 'INTEGER REFERENCES clients(id) ON DELETE SET NULL',
    },
}


def connect_db(path, *, existing=False) -> sqlite3.Connection:
    target = f'{Path(path).resolve().as_uri()}?mode=rw' if existing else path
    db = sqlite3.connect(target, uri=existing)
    try:
        db.row_factory = sqlite3.Row
        db.create_function('money_cents', 1, lambda value: to_cents(value, signed=True), deterministic=True)
        db.create_function('tax_cents', 2, tax_cents, deterministic=True)
        db.execute('PRAGMA foreign_keys = ON')
        db.execute('PRAGMA journal_mode = WAL')
        db.execute('PRAGMA synchronous = NORMAL')
    except sqlite3.Error:
        db.close()
        raise
    return db


def get_primary_db() -> sqlite3.Connection:
    if 'db' not in g:
        g.db = connect_db(app.config['DATABASE'])
    return g.db


def get_db() -> sqlite3.Connection:
    if 'active_workspace' not in g:
        return get_primary_db()
    if 'workspace_db' not in g:
        g.workspace_db = connect_workspace_db(g.active_workspace['id'])
    return g.workspace_db


@app.teardown_appcontext
def close_db(exception: Exception | None) -> None:
    for name in ('workspace_db', 'db'):
        db = g.pop(name, None)
        if db is not None:
            db.close()


def ensure_column(cur: sqlite3.Cursor, table: str, column: str, ddl: str) -> None:
    table_rules = ALLOWED_SCHEMA_ALTERS.get(table)
    if table_rules is None or table_rules.get(column) != ddl:
        raise ValueError(f'Alteração de schema não permitida para {table}.{column}.')
    if not re.fullmatch(r'[A-Za-z_][A-Za-z0-9_]*', table) or not re.fullmatch(r'[A-Za-z_][A-Za-z0-9_]*', column):
        raise ValueError('Identificador de schema inválido.')

    columns = [row['name'] for row in cur.execute(f'PRAGMA table_info({table})').fetchall()]
    if column not in columns:
        cur.execute(f'ALTER TABLE {table} ADD COLUMN {column} {ddl}')


def init_db(db=None, *, primary=True) -> None:
    db = db if db is not None else get_primary_db()
    with closing(db.cursor()) as cur:
        cur.execute('BEGIN IMMEDIATE')
        version = cur.execute('PRAGMA user_version').fetchone()[0]
        if version > SCHEMA_VERSION:
            raise RuntimeError('O banco foi criado por uma versão mais recente do INFinance.')
        if version == SCHEMA_VERSION:
            return
        if cur.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%'").fetchone():
            database = Path(cur.execute('PRAGMA database_list').fetchone()[2])
            timestamp = datetime.now().strftime('%Y%m%d-%H%M%S-%f')
            backup_database(database, database.with_name(f'{database.stem}-pre-v{SCHEMA_VERSION}-{timestamp}.db'))
        schema = '''
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                username TEXT NOT NULL UNIQUE,
                password_hash TEXT NOT NULL,
                role TEXT NOT NULL DEFAULT 'viewer',
                must_change_password INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL,
                last_login_at TEXT
            );

            CREATE TABLE IF NOT EXISTS clients (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                person_type TEXT NOT NULL,
                notes TEXT,
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS services (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                service_type TEXT NOT NULL,
                tax_rate REAL NOT NULL,
                cnae TEXT,
                cnae_description TEXT,
                annex TEXT NOT NULL DEFAULT 'III',
                factor_r_applicable INTEGER NOT NULL DEFAULT 1,
                description_template TEXT,
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS transactions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                client_id INTEGER NOT NULL,
                service_id INTEGER NOT NULL,
                amount REAL NOT NULL,
                channel TEXT NOT NULL,
                invoice_issued INTEGER NOT NULL DEFAULT 0,
                invoice_number TEXT,
                invoice_description TEXT,
                expected_pf_tax REAL NOT NULL DEFAULT 0,
                date_received TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'recebido',
                notes TEXT,
                created_at TEXT NOT NULL,
                FOREIGN KEY (client_id) REFERENCES clients(id),
                FOREIGN KEY (service_id) REFERENCES services(id)
            );

            CREATE TABLE IF NOT EXISTS expenses (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                description TEXT NOT NULL,
                category TEXT NOT NULL DEFAULT 'outros',
                amount REAL NOT NULL,
                date_incurred TEXT NOT NULL,
                is_fixed INTEGER NOT NULL DEFAULT 0,
                notes TEXT,
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS company_settings (
                id INTEGER PRIMARY KEY CHECK (id = 1),
                company_name TEXT NOT NULL DEFAULT 'INFinance Company',
                legal_name TEXT,
                tax_regime TEXT NOT NULL DEFAULT 'Simples Nacional',
                employees_count INTEGER NOT NULL DEFAULT 1,
                payroll_monthly REAL NOT NULL DEFAULT 0,
                prolabore_monthly REAL NOT NULL DEFAULT 0,
                notes TEXT,
                updated_at TEXT NOT NULL
            );

            CREATE INDEX IF NOT EXISTS idx_transactions_date ON transactions(date_received);
            CREATE INDEX IF NOT EXISTS idx_transactions_client_id ON transactions(client_id);
            CREATE INDEX IF NOT EXISTS idx_transactions_service_id ON transactions(service_id);
            CREATE INDEX IF NOT EXISTS idx_expenses_date ON expenses(date_incurred);
            '''
        for statement in schema.strip().rstrip(';').split(';'):
            cur.execute(statement)

        ensure_column(cur, 'transactions', 'status', "TEXT NOT NULL DEFAULT 'recebido'")
        ensure_column(cur, 'transactions', 'invoice_number', 'TEXT')
        ensure_column(cur, 'transactions', 'invoice_description', 'TEXT')
        ensure_column(cur, 'transactions', 'expected_pf_tax', 'REAL NOT NULL DEFAULT 0')
        ensure_column(cur, 'services', 'cnae_description', 'TEXT')
        ensure_column(cur, 'services', 'annex', "TEXT NOT NULL DEFAULT 'III'")
        ensure_column(cur, 'services', 'factor_r_applicable', 'INTEGER NOT NULL DEFAULT 1')

        ensure_column(cur, 'users', 'email', 'TEXT')
        ensure_column(cur, 'users', 'is_approved', 'INTEGER NOT NULL DEFAULT 1 CHECK (is_approved IN (0, 1))')
        ensure_column(cur, 'users', 'recovery_code_hash', 'TEXT')
        for column in ('shared_access', 'email_reset_hash', 'email_reset_expires',
                       'email_reminders', 'email_reminder_retry_at', 'email_reminder_sent'):
            ensure_column(cur, 'users', column, ALLOWED_SCHEMA_ALTERS['users'][column])
        ensure_column(cur, 'users', 'theme', ALLOWED_SCHEMA_ALTERS['users']['theme'])
        cur.execute('CREATE UNIQUE INDEX IF NOT EXISTS idx_users_email ON users(email COLLATE NOCASE)')
        if primary:
            workspace_store.install_schema(cur)
        cash.install_schema(cur)
        cards.install_schema(cur)
        commitment_store.install_schema(cur)
        recurrences.install_schema(cur)
        crisis.install_schema(cur)
        statement_import.install_schema(cur)
        assets.install_schema(cur)
        investments.install_schema(cur)
        agreements.install_schema(cur)
        ensure_column(cur, 'commercial_contracts', 'client_id', ALLOWED_SCHEMA_ALTERS['commercial_contracts']['client_id'])
        cur.execute('CREATE INDEX IF NOT EXISTS idx_contract_client ON commercial_contracts(client_id)')
        alerts.install_schema(cur)
        tax_register.install_schema(cur)
        for table, columns in (
            ('transactions', ('amount_cents', 'expected_pf_tax_cents', 'tax_rate_snapshot', 'cash_account_id')),
            ('expenses', ('amount_cents', 'cash_account_id')),
        ):
            for column in columns:
                ensure_column(cur, table, column, ALLOWED_SCHEMA_ALTERS[table][column])
        cur.execute('CREATE INDEX IF NOT EXISTS idx_transactions_cash ON transactions(cash_account_id, date_received)')
        cur.execute('CREATE INDEX IF NOT EXISTS idx_expenses_cash ON expenses(cash_account_id, date_incurred)')
        migrate_legacy_amounts(cur)
        seed_data(cur, version, primary=primary)
        cur.execute(f'PRAGMA user_version = {SCHEMA_VERSION}')


def seed_data(cur: sqlite3.Cursor, previous_version: int, *, primary: bool) -> None:
    user_count = cur.execute('SELECT COUNT(*) AS total FROM users').fetchone()['total']
    client_count = cur.execute('SELECT COUNT(*) AS total FROM clients').fetchone()['total']
    service_count = cur.execute('SELECT COUNT(*) AS total FROM services').fetchone()['total']
    expense_count = cur.execute('SELECT COUNT(*) AS total FROM expenses').fetchone()['total']
    company_count = cur.execute('SELECT COUNT(*) AS total FROM company_settings').fetchone()['total']

    now = datetime.now().isoformat(timespec='seconds')
    today = datetime.now().strftime('%Y-%m-%d')

    admin_password = os.getenv('INFINANCE_ADMIN_PASSWORD')
    if primary and user_count == 0 and admin_password:
        admin_username = get_default_system_username()
        admin_email = normalize_email(os.getenv('INFINANCE_ADMIN_EMAIL', ''))
        if not valid_password(admin_password):
            raise ValueError('INFINANCE_ADMIN_PASSWORD deve ter de 12 a 128 caracteres.')
        if admin_email and not valid_email(admin_email):
            raise ValueError('INFINANCE_ADMIN_EMAIL inválido.')

        cur.execute(
            '''INSERT INTO users (username, email, password_hash, role, created_at)
               VALUES (?, ?, ?, 'admin', ?)''',
            (admin_username, admin_email or None, generate_password_hash(admin_password), now),
        )
    elif primary and (legacy_admin := cur.execute(
        "SELECT id, username, password_hash FROM users WHERE role = 'admin' AND id = 1"
    ).fetchone()) and check_password_hash(legacy_admin['password_hash'], 'Admin@123'):
        cur.execute(
            'UPDATE users SET password_hash = ?, must_change_password = 1 WHERE id = ?',
            (generate_password_hash(secrets.token_urlsafe(32)), legacy_admin['id']),
        )

    demo = primary and previous_version == 0 and user_count == 0 and os.getenv('INFINANCE_DEMO') == '1'
    if demo and client_count == 0:
        cur.executemany(
            'INSERT INTO clients (name, person_type, notes, created_at) VALUES (?, ?, ?, ?)',
            [
                ('Cliente Exemplo PF', 'PF', 'Cliente pessoa física para testes', now),
                ('Cliente Exemplo PJ', 'PJ', 'Cliente pessoa jurídica para testes', now),
            ],
        )

    if demo and service_count == 0:
        cur.executemany(
            '''INSERT INTO services (name, service_type, tax_rate, cnae, cnae_description, annex, factor_r_applicable, description_template, created_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)''',
            [
                (
                    'Gerenciamento de site',
                    'operacional',
                    0.06,
                    '6319-4/00',
                    'Portais, provedores de conteúdo e outros serviços de informação na internet',
                    'III',
                    1,
                    'Prestação de serviços de gerenciamento, manutenção e administração operacional de website, incluindo atualização de conteúdo, monitoramento e suporte técnico.',
                    now,
                ),
                (
                    'Desenvolvimento web sob demanda',
                    'intelectual',
                    0.155,
                    '6201-5/01',
                    'Desenvolvimento de programas de computador sob encomenda',
                    'III_V',
                    1,
                    'Prestação de serviços técnicos especializados em desenvolvimento e implementação de soluções web sob demanda.',
                    now,
                ),
            ],
        )

    if demo and expense_count == 0:
        cur.executemany(
            '''INSERT INTO expenses (description, category, amount, date_incurred, is_fixed, notes, created_at)
               VALUES (?, ?, ?, ?, ?, ?, ?)''',
            [
                ('Plano de hospedagem', 'ferramentas', 89.9, today, 1, 'Infra mensal', now),
                ('Contabilidade', 'operacional', 250.0, today, 1, 'Assessoria mensal', now),
            ],
        )

    if company_count == 0:
        cur.execute(
            '''INSERT INTO company_settings (
                   id, company_name, legal_name, tax_regime, employees_count,
                   payroll_monthly, prolabore_monthly, notes, updated_at
               ) VALUES (1, ?, ?, ?, ?, ?, ?, ?, ?)''',
            (
                'Minha Empresa',
                '',
                'Simples Nacional',
                1,
                0.0,
                0.0,
                'Configure os dados da empresa para melhorar simulações e relatórios.',
                now,
            ),
        )

def fetch_all(query: str, params: tuple[Any, ...] = ()) -> list[sqlite3.Row]:
    return get_db().execute(query, params).fetchall()


def fetch_one(query: str, params: tuple[Any, ...] = ()) -> sqlite3.Row | None:
    return get_db().execute(query, params).fetchone()


def execute(query: str, params: tuple[Any, ...] = ()) -> sqlite3.Cursor:
    db = get_db()
    cursor = db.execute(query, params)
    db.commit()
    return cursor


def normalize_username(raw_value: str) -> str:
    return (raw_value or '').strip().lower()


def get_default_system_username() -> str:
    return normalize_username((os.getenv('INFINANCE_ADMIN_USER') or 'admin').strip() or 'admin')


def is_protected_system_user(user_row: sqlite3.Row | dict[str, Any] | None) -> bool:
    return user_row is not None and user_row['id'] == 1 and user_row['role'] == 'admin'


def can_access_shared_area(user_row):
    return bool(user_row['shared_access']) or is_protected_system_user(user_row)


def count_users() -> int:
    row = fetch_one('SELECT COUNT(*) AS total FROM users')
    return int(row['total'] or 0) if row is not None else 0


def get_user_by_id(user_id: int) -> sqlite3.Row | None:
    return get_primary_db().execute('SELECT * FROM users WHERE id = ?', (user_id,)).fetchone()


def get_user_by_username(username: str) -> sqlite3.Row | None:
    return get_primary_db().execute('SELECT * FROM users WHERE username = ?', (normalize_username(username),)).fetchone()


def get_user_by_email(email: str) -> sqlite3.Row | None:
    return get_primary_db().execute(
        'SELECT * FROM users WHERE email = ? COLLATE NOCASE', (normalize_email(email),),
    ).fetchone()


def get_current_user() -> dict[str, Any] | None:
    cached = g.get('current_user_cache')
    if cached is not None:
        return cached

    user_id = session.get('user_id')
    if not user_id:
        g.current_user_cache = None
        return None

    row = get_user_by_id(int(user_id))
    if (
        row is None or not row['is_approved'] or not has_permission(row['role'], 'read')
        or session.get('credential_tag') != credential_tag(row['password_hash'])
    ):
        session.clear()
        g.current_user_cache = None
        return None

    g.current_user_cache = {
        'id': row['id'],
        'username': row['username'],
        'role': row['role'],
        'is_protected': is_protected_system_user(row),
        'shared_access': can_access_shared_area(row),
        'theme': row['theme'],
        'must_change_password': bool(row['must_change_password']),
    }
    return g.current_user_cache


def queue_post_login_endpoint(endpoint: str | None) -> None:
    session.pop(POST_LOGIN_WORKSPACE_KEY, None)
    if endpoint in POST_LOGIN_ENDPOINTS:
        session[POST_LOGIN_SESSION_KEY] = endpoint
        if workspace_id := g.get('requested_workspace'):
            session[POST_LOGIN_WORKSPACE_KEY] = workspace_id
        return
    session.pop(POST_LOGIN_SESSION_KEY, None)


def consume_post_login_target() -> str:
    endpoint = session.pop(POST_LOGIN_SESSION_KEY, None)
    workspace_id = session.pop(POST_LOGIN_WORKSPACE_KEY, None)
    if endpoint in POST_LOGIN_ENDPOINTS:
        return url_for(endpoint, workspace_id=workspace_id) if workspace_id and endpoint in WORKSPACE_ENDPOINTS else url_for(endpoint)
    return url_for('dashboard')


def static_file_version(filename: str) -> str:
    normalized = (filename or '').replace('\\', '/').lstrip('/')
    if not normalized:
        return '0'

    static_root = (BASE_DIR / 'static').resolve()
    candidate = (static_root / normalized).resolve()
    if static_root != candidate and static_root not in candidate.parents:
        return '0'

    try:
        return str(int(candidate.stat().st_mtime))
    except OSError:
        return '0'


def asset_url(filename: str) -> str:
    return url_for('static', filename=filename, v=static_file_version(filename))


def credential_tag(password_hash: str) -> str:
    return hashlib.sha256(password_hash.encode()).hexdigest()


def sign_in_user(user_row: sqlite3.Row) -> None:
    session['user_id'] = int(user_row['id'])
    session['username'] = user_row['username']
    session['role'] = user_row['role']
    session['credential_tag'] = credential_tag(user_row['password_hash'])
    execute(
        'UPDATE users SET last_login_at = ? WHERE id = ?',
        (datetime.now().isoformat(timespec='seconds'), int(user_row['id'])),
    )


def sign_out_user() -> None:
    session.clear()


def is_admin_user() -> bool:
    user = get_current_user()
    return has_permission(user['role'], 'admin') if user else False


def can_write_data() -> bool:
    user = get_current_user()
    workspace = g.get('active_workspace')
    return has_permission(workspace['role'] if workspace else user['role'], 'write') if user else False


def admin_required(view_function):
    @wraps(view_function)
    def wrapper(*args, **kwargs):
        if not is_admin_user():
            flash('Acesso restrito a administradores.', 'error')
            return redirect(url_for('dashboard'))
        return view_function(*args, **kwargs)

    return wrapper

def safe_float(value: Any, default: float | None = None) -> float | None:
    try:
        number = float(value)
        return number if isfinite(number) else default
    except (TypeError, ValueError):
        return default


def form_amount(field: str, default: float | None = None) -> float | None:
    cents = form_cents(field)
    if cents is not None:
        return reais(cents)
    return default if not request.form.get(field, '').strip() else None


def form_cents(field, default=None):
    raw = request.form.get(field, '').strip()
    if not raw:
        return default
    try:
        return to_cents(raw)
    except ValueError:
        return None


def form_cash_account(event_date, fallback=None):
    return cash.assigned_account(get_db(), request.form.get('cash_account_id', str(fallback or '')), event_date)


def transaction_references_exist(client_id: int, service_id: int) -> bool:
    if not (0 < client_id <= 2**63 - 1 and 0 < service_id <= 2**63 - 1):
        return False
    return fetch_one(
        'SELECT 1 FROM clients WHERE id = ? AND EXISTS (SELECT 1 FROM services WHERE id = ?)',
        (client_id, service_id),
    ) is not None


def normalize_percent_input(raw_value: str) -> float:
    normalized = str(raw_value or '').replace(',', '.').strip()
    parsed = safe_float(normalized, 0.0)
    if parsed is None:
        return 0.0
    if parsed < 0:
        return 0.0
    # O campo recebe percentual em escala humana: 6 => 6%.
    return min(parsed, 100) / 100


def parse_date_or_default(raw_value: str, default: str | None = None) -> str:
    value = (raw_value or '').strip()
    if not value:
        return default or datetime.now().strftime('%Y-%m-%d')
    try:
        return datetime.strptime(value, '%Y-%m-%d').date().isoformat()
    except ValueError:
        return default or datetime.now().strftime('%Y-%m-%d')


def parse_month_or_default(raw_month: str) -> str:
    return parse_month_or_none(raw_month) or datetime.now().strftime('%Y-%m')


def parse_month_or_none(raw_month: str) -> str | None:
    month = (raw_month or '').strip()
    if not month:
        return None
    try:
        return datetime.strptime(month, '%Y-%m').date().isoformat()[:7]
    except ValueError:
        return None


def parse_page_or_default(raw_page: str, default: int = 1) -> int:
    try:
        page = int((raw_page or '').strip())
        return page if page > 0 else default
    except (TypeError, ValueError, AttributeError):
        return default


def parse_search_term(raw_value: str, max_length: int = 80) -> str:
    return (raw_value or '').strip()[:max_length]


def build_pagination(total_items: int, requested_page: int, per_page: int) -> dict[str, int | bool]:
    safe_total = max(int(total_items or 0), 0)
    safe_per_page = max(int(per_page or 1), 1)
    total_pages = max((safe_total + safe_per_page - 1) // safe_per_page, 1)
    current_page = min(max(int(requested_page or 1), 1), total_pages)
    offset = (current_page - 1) * safe_per_page
    start_page = max(1, current_page - 2)
    end_page = min(total_pages, current_page + 2)
    return {
        'total_items': safe_total,
        'per_page': safe_per_page,
        'total_pages': total_pages,
        'current_page': current_page,
        'offset': offset,
        'pages': list(range(start_page, end_page + 1)),
        'has_prev': current_page > 1,
        'has_next': current_page < total_pages,
        'prev_page': current_page - 1,
        'next_page': current_page + 1,
    }


def month_to_date_range(month: str) -> tuple[str, str] | None:
    parsed_month = parse_month_or_none(month)
    if parsed_month is None:
        return None
    month_start = datetime.strptime(parsed_month, '%Y-%m').replace(day=1)
    if month_start.year == 9999 and month_start.month == 12:
        return '9999-12-01', '9999-12-32'
    next_month = (month_start + timedelta(days=32)).replace(day=1)
    return month_start.date().isoformat(), next_month.date().isoformat()


def parse_annex(raw_annex: str, default: str = 'III') -> str:
    annex = (raw_annex or '').strip().upper()
    if annex in ANNEX_OPTIONS:
        return annex
    return default


def to_bool(raw_value: Any) -> bool:
    return str(raw_value).strip().lower() in {'1', 'true', 'on', 'yes', 'sim'}


def format_brl_plain(value: float) -> str:
    formatted = f'{float(value):,.2f}'
    return 'R$ ' + formatted.replace(',', 'X').replace('.', ',').replace('X', '.')


def get_company_settings() -> sqlite3.Row:
    row = fetch_one('SELECT * FROM company_settings WHERE id = 1')
    if row is not None:
        return row

    now = datetime.now().isoformat(timespec='seconds')
    execute(
        '''INSERT INTO company_settings (
               id, company_name, legal_name, tax_regime, employees_count,
               payroll_monthly, prolabore_monthly, notes, updated_at
           ) VALUES (1, ?, ?, ?, ?, ?, ?, ?, ?)''',
        ('Minha Empresa', '', 'Simples Nacional', 1, 0.0, 0.0, '', now),
    )
    return fetch_one('SELECT * FROM company_settings WHERE id = 1')


def calculate_transaction(amount: float, channel: str, invoice_issued: bool, service_tax_rate: float, expected_pf_tax: float) -> dict[str, float]:
    gross = round(max(amount, 0.0), 2)
    invoice_tax = 0.0
    pf_tax = 0.0

    if channel == 'PJ' and invoice_issued:
        invoice_tax = round(gross * max(service_tax_rate, 0.0), 2)
    elif channel == 'PF':
        pf_tax = round(max(expected_pf_tax, 0.0), 2)

    total_tax = round(invoice_tax + pf_tax, 2)
    net = round(gross - total_tax, 2)
    effective_rate = round((total_tax / gross) * 100, 2) if gross > 0 else 0.0

    return {
        'gross': gross,
        'invoice_tax': invoice_tax,
        'pf_tax': pf_tax,
        'total_tax': total_tax,
        'net': net,
        'effective_rate': effective_rate,
    }


def get_transactions_filtered(
    month: str | None = None,
    limit: int | None = None,
    offset: int = 0,
    search: str | None = None,
    *,
    received_only: bool = False,
) -> list[dict[str, Any]]:
    params: list[Any] = []
    where_clauses = ["t.status = 'recebido'"] if received_only else []

    if month:
        month_range = month_to_date_range(month)
        if month_range is not None:
            month_start, next_month_start = month_range
            where_clauses.append('t.date_received >= ? AND t.date_received < ?')
            params.extend((month_start, next_month_start))

    if search:
        like_term = f'%{search.lower()}%'
        where_clauses.append(
            '('
            "LOWER(c.name) LIKE ? OR "
            "LOWER(s.name) LIKE ? OR "
            "LOWER(COALESCE(t.invoice_number, '')) LIKE ? OR "
            "LOWER(COALESCE(t.notes, '')) LIKE ?"
            ')'
        )
        params.extend((like_term, like_term, like_term, like_term))

    query = '''
        SELECT t.*, c.name AS client_name, c.person_type AS client_person_type,
               s.name AS service_name, s.tax_rate, s.service_type, s.cnae,
               s.cnae_description, s.annex AS service_annex, s.factor_r_applicable
        FROM transactions t
        JOIN clients c ON c.id = t.client_id
        JOIN services s ON s.id = t.service_id
    '''
    if where_clauses:
        query += ' WHERE ' + ' AND '.join(where_clauses)
    query += ' ORDER BY date(t.date_received) DESC, t.id DESC'

    if limit is not None and limit > 0:
        query += ' LIMIT ? OFFSET ?'
        params.extend((int(limit), max(int(offset), 0)))

    rows = fetch_all(query, tuple(params))

    rendered: list[dict[str, Any]] = []
    for row in rows:
        item = dict(row)
        gross = max(row['amount_cents'], 0)
        invoice_tax = tax_cents(gross, row['tax_rate_snapshot'] or '0') if row['channel'] == 'PJ' and row['invoice_issued'] else 0
        pf_tax = max(row['expected_pf_tax_cents'], 0) if row['channel'] == 'PF' else 0
        tax = invoice_tax + pf_tax
        item['calc'] = {
            'gross': reais(gross), 'invoice_tax': reais(invoice_tax), 'pf_tax': reais(pf_tax),
            'total_tax': reais(tax), 'net': reais(gross - tax),
            'effective_rate': round(100 * tax / gross, 2) if gross else 0.0,
        }
        rendered.append(item)

    return rendered


def count_transactions_filtered(month: str | None = None, search: str | None = None) -> int:
    params: list[Any] = []
    where_clauses: list[str] = []

    if month:
        month_range = month_to_date_range(month)
        if month_range is not None:
            month_start, next_month_start = month_range
            where_clauses.append('t.date_received >= ? AND t.date_received < ?')
            params.extend((month_start, next_month_start))

    if search:
        like_term = f'%{search.lower()}%'
        where_clauses.append(
            '('
            "LOWER(c.name) LIKE ? OR "
            "LOWER(s.name) LIKE ? OR "
            "LOWER(COALESCE(t.invoice_number, '')) LIKE ? OR "
            "LOWER(COALESCE(t.notes, '')) LIKE ?"
            ')'
        )
        params.extend((like_term, like_term, like_term, like_term))

    query = '''
        SELECT COUNT(*) AS total
        FROM transactions t
        JOIN clients c ON c.id = t.client_id
        JOIN services s ON s.id = t.service_id
    '''
    if where_clauses:
        query += ' WHERE ' + ' AND '.join(where_clauses)

    row = fetch_one(query, tuple(params))
    return int(row['total'] or 0) if row is not None else 0


def summarize_transactions_cents(month: str | None = None) -> dict[str, int]:
    params: list[Any] = []
    where_clauses = ["t.status = 'recebido'"]

    if month:
        month_range = month_to_date_range(month)
        if month_range is not None:
            month_start, next_month_start = month_range
            where_clauses.append('t.date_received >= ? AND t.date_received < ?')
            params.extend((month_start, next_month_start))

    query = '''
        SELECT
            COALESCE(SUM(max(t.amount_cents, 0)), 0) AS gross_total,
            COALESCE(SUM(CASE WHEN t.channel = 'PJ' AND t.invoice_issued = 1
                THEN tax_cents(max(t.amount_cents, 0), COALESCE(t.tax_rate_snapshot, '0')) ELSE 0 END), 0) AS invoice_tax_total,
            COALESCE(SUM(CASE WHEN t.channel = 'PF' THEN max(t.expected_pf_tax_cents, 0) ELSE 0 END), 0) AS pf_tax_total,
            COALESCE(SUM(CASE WHEN t.channel = 'PJ' THEN max(t.amount_cents, 0) ELSE 0 END), 0) AS pj_total,
            COALESCE(SUM(CASE WHEN t.channel = 'PF' THEN max(t.amount_cents, 0) ELSE 0 END), 0) AS pf_total,
            COALESCE(SUM(CASE WHEN t.invoice_issued = 1 THEN 1 ELSE 0 END), 0) AS invoice_count
        FROM transactions t
        JOIN services s ON s.id = t.service_id
    '''
    if where_clauses:
        query += ' WHERE ' + ' AND '.join(where_clauses)

    totals = dict(fetch_one(query, tuple(params)))
    totals['total_tax_total'] = totals['invoice_tax_total'] + totals['pf_tax_total']
    totals['net_total'] = totals['gross_total'] - totals['total_tax_total']
    return totals


def present_income_totals(cents):
    return {key: value if key == 'invoice_count' else reais(value) for key, value in cents.items()}


def summarize_transactions_sql(month: str | None = None) -> dict[str, float | int]:
    return present_income_totals(summarize_transactions_cents(month))


def get_expenses_filtered(
    month: str | None = None,
    limit: int | None = None,
    offset: int = 0,
    search: str | None = None,
) -> list[sqlite3.Row]:
    query = '''
        SELECT id, description, category, amount_cents / 100.0 AS amount, amount_cents,
               date_incurred, is_fixed, notes, created_at, cash_account_id FROM expenses
    '''
    params: list[Any] = []
    where_clauses: list[str] = []

    if month:
        month_range = month_to_date_range(month)
        if month_range is not None:
            month_start, next_month_start = month_range
            where_clauses.append('date_incurred >= ? AND date_incurred < ?')
            params.extend((month_start, next_month_start))

    if search:
        like_term = f'%{search.lower()}%'
        where_clauses.append(
            '('
            "LOWER(description) LIKE ? OR "
            "LOWER(COALESCE(notes, '')) LIKE ? OR "
            "LOWER(category) LIKE ?"
            ')'
        )
        params.extend((like_term, like_term, like_term))

    if where_clauses:
        query += ' WHERE ' + ' AND '.join(where_clauses)

    query += ' ORDER BY date(date_incurred) DESC, id DESC'
    if limit is not None and limit > 0:
        query += ' LIMIT ? OFFSET ?'
        params.extend((int(limit), max(int(offset), 0)))

    return fetch_all(query, tuple(params))


def count_expenses_filtered(month: str | None = None, search: str | None = None) -> int:
    query = 'SELECT COUNT(*) AS total FROM expenses'
    params: list[Any] = []
    where_clauses: list[str] = []

    if month:
        month_range = month_to_date_range(month)
        if month_range is not None:
            month_start, next_month_start = month_range
            where_clauses.append('date_incurred >= ? AND date_incurred < ?')
            params.extend((month_start, next_month_start))

    if search:
        like_term = f'%{search.lower()}%'
        where_clauses.append(
            '('
            "LOWER(description) LIKE ? OR "
            "LOWER(COALESCE(notes, '')) LIKE ? OR "
            "LOWER(category) LIKE ?"
            ')'
        )
        params.extend((like_term, like_term, like_term))

    if where_clauses:
        query += ' WHERE ' + ' AND '.join(where_clauses)

    row = fetch_one(query, tuple(params))
    return int(row['total'] or 0) if row is not None else 0


def summarize_expenses_total(month: str | None = None, search: str | None = None) -> float:
    query = 'SELECT COALESCE(SUM(amount_cents), 0) AS total FROM expenses'
    params: list[Any] = []
    where_clauses: list[str] = []

    if month:
        month_range = month_to_date_range(month)
        if month_range is not None:
            month_start, next_month_start = month_range
            where_clauses.append('date_incurred >= ? AND date_incurred < ?')
            params.extend((month_start, next_month_start))

    if search:
        like_term = f'%{search.lower()}%'
        where_clauses.append(
            '('
            "LOWER(description) LIKE ? OR "
            "LOWER(COALESCE(notes, '')) LIKE ? OR "
            "LOWER(category) LIKE ?"
            ')'
        )
        params.extend((like_term, like_term, like_term))

    if where_clauses:
        query += ' WHERE ' + ' AND '.join(where_clauses)

    row = fetch_one(query, tuple(params))
    return reais(row['total']) if row is not None else 0.0


def build_monthly_report_data(month: str) -> dict[str, Any]:
    transactions = get_transactions_filtered(month, received_only=True)
    expenses = get_expenses_filtered(month)

    totals = summarize_transactions_cents(month)
    income_totals = present_income_totals(totals)
    total_expense_cents = sum(row['amount_cents'] for row in expenses)
    expense_total = reais(total_expense_cents)
    profit_after_expenses = reais(totals['net_total'] - total_expense_cents)

    by_category: dict[str, int] = {}
    for expense in expenses:
        key = expense['category']
        by_category[key] = by_category.get(key, 0) + expense['amount_cents']

    report_data = {
        'month': month,
        'transactions': transactions,
        'expenses': expenses,
        'income_totals': income_totals,
        'expense_total': expense_total,
        'profit_after_expenses': profit_after_expenses,
        'expense_by_category': {key: reais(value) for key, value in by_category.items()},
        'cash_flow': cash.month_flow(get_db(), *month_to_date_range(month), date.today().isoformat()),
    }
    report_data['insights'] = build_monthly_insights(report_data)
    return report_data


def build_monthly_insights(report_data: dict[str, Any]) -> list[str]:
    insights: list[str] = []
    gross = float(report_data['income_totals']['gross_total'])
    net = float(report_data['income_totals']['net_total'])
    expense_total = float(report_data['expense_total'])
    result = float(report_data['profit_after_expenses'])

    if gross > 0:
        margin = (result / gross) * 100
        insights.append(f'Margem operacional estimada: {margin:.2f}% sobre a receita bruta do período.')
    else:
        insights.append('Sem receita no período para cálculo de margem operacional.')

    if expense_total > 0:
        top_category = max(report_data['expense_by_category'].items(), key=lambda item: item[1])
        insights.append(
            f'Maior categoria de despesas: {EXPENSE_CATEGORIES.get(top_category[0], top_category[0])} em {format_brl_plain(top_category[1])}.'
        )
    else:
        insights.append('Não há despesas registradas no período selecionado.')

    tax_total = float(report_data['income_totals']['total_tax_total'])
    if net > 0:
        tax_rate = (tax_total / gross) * 100 if gross > 0 else 0.0
        insights.append(f'Pressão tributária estimada: {tax_rate:.2f}% da receita bruta.')

    return insights


def csv_response(filename: str, rows: list[list[Any]]) -> Response:
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerows(
        [
            "'" + value
            if isinstance(value, str) and (
                value.startswith(('\t', '\r', '\n'))
                or value.lstrip().startswith(('=', '+', '-', '@', '＝', '＋', '－', '＠'))
            )
            else value
            for value in row
        ]
        for row in rows
    )
    # BOM UTF-8 garante abertura correta no Excel (Windows) com acentuação.
    data = '\ufeff' + buffer.getvalue()
    response = Response(data, mimetype='text/csv; charset=utf-8')
    response.headers['Content-Disposition'] = f'attachment; filename="{filename}"'
    return response


def xlsx_response(filename: str, sheets: list[tuple[str, list[list[Any]]]]):
    if Workbook is None:
        flash('Exportação XLSX indisponível: pacote openpyxl não instalado.', 'error')
        return None

    workbook = Workbook()
    first_sheet = True
    for sheet_name, rows in sheets:
        if first_sheet:
            ws = workbook.active
            ws.title = sheet_name
            first_sheet = False
        else:
            ws = workbook.create_sheet(sheet_name)

        for row_number, row in enumerate(rows, start=1):
            ws.append(row)
            for column, value in enumerate(row, start=1):
                if isinstance(value, str):
                    ws.cell(row=row_number, column=column).data_type = 's'

    output = io.BytesIO()
    workbook.save(output)
    output.seek(0)
    return send_file(
        output,
        as_attachment=True,
        download_name=filename,
        mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
    )


def txt_response(filename: str, lines: list[str]) -> Response:
    content = '\n'.join(lines) + '\n'
    response = Response(content, mimetype='text/plain; charset=utf-8')
    response.headers['Content-Disposition'] = f'attachment; filename="{filename}"'
    return response


def resolve_pdf_font() -> str:
    if pdfmetrics is None or TTFont is None:
        return 'Helvetica'
    if PDF_FONT_NAME in pdfmetrics.getRegisteredFontNames():
        return PDF_FONT_NAME

    font_candidates: Iterable[Path] = (
        BASE_DIR / 'static' / 'fonts' / 'DejaVuSans.ttf',
        Path(r'C:\Windows\Fonts\arial.ttf'),
        Path('/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf'),
        Path('/Library/Fonts/Arial Unicode.ttf'),
    )
    for candidate in font_candidates:
        if not candidate.exists():
            continue
        try:
            pdfmetrics.registerFont(TTFont(PDF_FONT_NAME, str(candidate)))
            return PDF_FONT_NAME
        except (OSError, ValueError, RuntimeError):
            continue
    return 'Helvetica'


def pdf_response(filename: str, lines: list[str]):
    if canvas is None or A4 is None:
        flash('Exportação PDF indisponível: pacote reportlab não instalado.', 'error')
        return None

    width, height = A4
    output = io.BytesIO()
    doc = canvas.Canvas(output, pagesize=A4)
    font = resolve_pdf_font()
    doc.setFont(font, 10)
    y = height - 40

    for raw_line in lines:
        for paragraph in raw_line.splitlines() or ['']:
            for line in simpleSplit(paragraph, font, 10, width - 80) or ['']:
                while pdfmetrics.stringWidth(line, font, 10) > width - 80:
                    # Long identifiers may have no whitespace for simpleSplit.
                    end = min(len(line), 100)
                    while pdfmetrics.stringWidth(line[:end], font, 10) > width - 80:
                        end -= 1
                    if y < 50:
                        doc.showPage()
                        doc.setFont(font, 10)
                        y = height - 40
                    doc.drawString(40, y, line[:end])
                    y -= 16
                    line = line[end:]
                if y < 50:
                    doc.showPage()
                    doc.setFont(font, 10)
                    y = height - 40
                doc.drawString(40, y, line)
                y -= 16

    doc.save()
    output.seek(0)
    return send_file(output, as_attachment=True, download_name=filename, mimetype='application/pdf')


def get_or_create_csrf_token() -> str:
    token = session.get('_csrf_token')
    if not token:
        token = secrets.token_urlsafe(32)
        session['_csrf_token'] = token
    return token


@app.before_request
def verify_csrf() -> Response | None:
    if request.method not in {'POST', 'PUT', 'PATCH', 'DELETE'}:
        return None
    if request.endpoint == 'static':
        return None

    expected = session.get('_csrf_token')
    provided = request.form.get('_csrf_token') or request.headers.get('X-CSRF-Token')
    if not expected or not provided or not secrets.compare_digest(expected.encode(), provided.encode()):
        flash(CSRF_EXPIRED_MESSAGE, 'error')
        if request.endpoint == 'registration_availability':
            abort(400)
        if request.endpoint in {'login', 'register_account', 'recover_account'}:
            return redirect(url_for(request.endpoint))
        if workspace_id := g.get('requested_workspace'):
            return redirect(url_for('dashboard', workspace_id=workspace_id))
        return redirect(url_for('dashboard'))

    return None


@app.before_request
def enforce_auth_and_permissions() -> Response | None:
    endpoint = request.endpoint or ''
    if not endpoint or endpoint in PUBLIC_ENDPOINTS:
        return None

    user = get_current_user()
    if user is None:
        if request.method == 'GET':
            queue_post_login_endpoint(endpoint)
        else:
            session.pop(POST_LOGIN_SESSION_KEY, None)
            session.pop(POST_LOGIN_WORKSPACE_KEY, None)
        return redirect(url_for('login'))

    if user['must_change_password'] and endpoint not in {'change_password', 'logout'}:
        return redirect(url_for('change_password'))

    if workspace_id := g.get('requested_workspace'):
        g.active_workspace = workspace_store.select_workspace(get_primary_db(), user['id'], workspace_id)
    elif not user['shared_access'] and endpoint in WORKSPACE_ENDPOINTS:
        if endpoint == 'dashboard' and request.method in {'GET', 'HEAD'}:
            return redirect(url_for('workspaces'))
        abort(403)

    if endpoint in ADMIN_ENDPOINTS and not has_permission(user['role'], 'admin'):
        flash('Acesso restrito a administradores.', 'error')
        return redirect(url_for('dashboard'))

    if request.method in WRITE_METHODS and endpoint not in WRITE_EXEMPT_ENDPOINTS and not can_write_data():
        flash('Seu perfil possui permissão apenas de leitura.', 'error')
        return redirect(url_for('dashboard'))

    if endpoint in WORKSPACE_ENDPOINTS and request.method in {'GET', 'HEAD'}:
        db = get_db()
        if not db.in_transaction:
            if (endpoint in RECURRENCE_VIEWS and request.method == 'GET'
                    and (endpoint != 'desktop_reminder' or app.config['INFINANCE_DESKTOP'])):
                recurrences.advance(db, date.today())
            db.execute('BEGIN')

    return None


@app.after_request
def set_security_headers(response: Response) -> Response:
    response.headers['X-Content-Type-Options'] = 'nosniff'
    response.headers['X-Frame-Options'] = 'DENY'
    response.headers['X-Permitted-Cross-Domain-Policies'] = 'none'
    response.headers['Cross-Origin-Opener-Policy'] = 'same-origin'
    response.headers['Cross-Origin-Resource-Policy'] = 'same-origin'
    response.headers['Permissions-Policy'] = 'camera=(), microphone=(), geolocation=()'
    response.headers['Referrer-Policy'] = 'strict-origin-when-cross-origin'
    response.headers['Content-Security-Policy'] = (
        "default-src 'self'; "
        "script-src 'self'; "
        "style-src 'self'; "
        "img-src 'self' data: blob:; "
        "font-src 'self' data:; "
        "connect-src 'self'; "
        "object-src 'none'; "
        "base-uri 'self'; "
        "frame-ancestors 'none'; "
        "form-action 'self'"
    )
    if request.is_secure:
        response.headers['Strict-Transport-Security'] = 'max-age=31536000; includeSubDomains'
    if request.endpoint not in {'static', 'favicon_legacy'}:
        response.headers['Cache-Control'] = 'no-store'
    return response


@app.context_processor
def inject_globals() -> dict[str, Any]:
    user = get_current_user()
    return {
        'SERVICE_TYPES': SERVICE_TYPES,
        'CHANNELS': CHANNELS,
        'TRANSACTION_STATUS': TRANSACTION_STATUS,
        'EXPENSE_CATEGORIES': EXPENSE_CATEGORIES,
        'ANNEX_OPTIONS': ANNEX_OPTIONS,
        'VALID_ROLES': VALID_ROLES,
        'now_year': datetime.now().year,
        'csrf_token': get_or_create_csrf_token,
        'current_endpoint': request.endpoint or '',
        'current_user': user,
        'active_workspace': g.get('active_workspace'),
        'show_workspace': request.endpoint in WORKSPACE_ENDPOINTS,
        'can_write': can_write_data(),
        'is_admin': has_permission(user['role'], 'admin') if user else False,
        'asset_url': asset_url,
    }


@app.errorhandler(403)
@app.errorhandler(404)
def page_unavailable(error):
    message = (
        'Sua conta não tem acesso a esta página.'
        if error.code == 403 else 'A página solicitada não está disponível.'
    )
    return render_template('page_unavailable.html', message=message), error.code


@app.route('/login', methods=['GET', 'POST'])
def login() -> str:
    if get_current_user() is not None:
        return redirect(url_for('dashboard'))

    if request.method == 'POST':
        address = request.remote_addr or ''
        retry_after = reserve_login_attempt(address)
        if retry_after:
            return Response(
                'Muitas tentativas de acesso. Aguarde e tente novamente.',
                status=429, headers={'Retry-After': str(retry_after)},
                mimetype='text/plain',
            )
        identity = request.form.get('username', '').strip()
        password = request.form.get('password', '')
        user = get_user_by_email(identity) if '@' in identity else get_user_by_username(identity)

        password_hash = user['password_hash'] if user is not None else _DUMMY_PASSWORD_HASH
        if len(password) > 128 or not check_password_hash(password_hash, password) or user is None:
            flash('Credenciais inválidas.', 'error')
            return redirect(url_for('login'))

        with _LOGIN_LOCK:
            _LOGIN_ATTEMPTS.pop(address, None)
        if not user['is_approved']:
            flash('Sua conta aguarda a aprovação de um administrador.', 'error')
            return redirect(url_for('login'))
        target = consume_post_login_target()
        session.clear()
        sign_in_user(user)
        flash('Sessão iniciada com sucesso.', 'session-success')
        if user['must_change_password']:
            return redirect(url_for('change_password'))
        return redirect(target)

    first_account = count_users() == 0
    return render_template(
        'login.html', first_account=first_account, registration_available=not first_account or can_create_first_account(),
    )


def reserve_login_attempt(address: str, limit: int = 12) -> int:
    now = time.monotonic()
    with _LOGIN_LOCK:
        while _LOGIN_ATTEMPTS and next(iter(_LOGIN_ATTEMPTS.values()))[0] <= now:
            _LOGIN_ATTEMPTS.popitem(last=False)
        expires, attempts = _LOGIN_ATTEMPTS.get(address, (now + 60, 0))
        if attempts >= limit:
            return max(1, int(expires - now))
        if not attempts and len(_LOGIN_ATTEMPTS) >= 4096:
            return 60
        _LOGIN_ATTEMPTS[address] = (expires, attempts + 1)
    return 0


def can_create_first_account() -> bool:
    host = request.host
    if host.startswith('['):
        host = host.partition(']')[0][1:]
    else:
        host = host.partition(':')[0]
    return (
        app.config['ALLOW_LOCAL_SETUP'] and is_loopback_host(request.remote_addr or '') and is_loopback_host(host)
    )


def password_form_error(password: str) -> str | None:
    if not valid_password(password):
        return 'Escolha uma senha com 12 a 128 caracteres.'
    if password != request.form.get('password_confirmation'):
        return 'As senhas informadas precisam ser iguais.'
    return None


def auth_form_limit(scope: str, limit: int = 12) -> None:
    retry_after = reserve_login_attempt(f'{scope}:{request.remote_addr or ""}', limit)
    if retry_after:
        abort(Response(
            'Muitas tentativas. Aguarde e tente novamente.',
            status=429, headers={'Retry-After': str(retry_after)}, mimetype='text/plain',
        ))


@app.post('/register/availability')
def registration_availability():
    if get_current_user() is not None or (count_users() == 0 and not can_create_first_account()):
        abort(403)
    auth_form_limit('availability', limit=40)
    field = request.form.get('field')
    value = request.form.get('value', '')
    if field == 'email':
        value = normalize_email(value)
        valid = valid_email(value)
        existing = get_user_by_email(value) if valid else None
    elif field == 'username':
        value = normalize_username(value)
        valid = bool(USERNAME.fullmatch(value))
        existing = get_user_by_username(value) if valid else None
    else:
        abort(400)
    return {'status': 'invalid' if not valid else 'in_use' if existing else 'available'}


@app.route('/register', methods=['GET', 'POST'])
def register_account():
    if get_current_user() is not None:
        return redirect(url_for('account_settings'))
    first_account = count_users() == 0
    if first_account and not can_create_first_account():
        abort(403)
    username = normalize_username(request.form.get('username', ''))
    email = normalize_email(request.form.get('email', ''))
    if request.method == 'POST':
        auth_form_limit('register')
        password = request.form.get('password', '')
        if not USERNAME.fullmatch(username) or not valid_email(email):
            flash('Informe um e-mail válido e um nome de usuário de 3 a 40 caracteres com letras, números, ponto, hífen ou sublinhado.', 'error')
        elif error := password_form_error(password):
            flash(error, 'error')
        else:
            code, digest = new_recovery_code()
            password_hash = generate_password_hash(password)
            db = get_db()
            try:
                with db:
                    db.execute('BEGIN IMMEDIATE')
                    first_account = count_users() == 0
                    if first_account and not can_create_first_account():
                        abort(403)
                    db.execute(
                        '''INSERT INTO users (username, email, password_hash, role, is_approved, shared_access,
                                              recovery_code_hash, created_at)
                           VALUES (?, ?, ?, ?, ?, ?, ?, ?)''',
                        (username, email, password_hash, 'admin' if first_account else 'viewer',
                         int(first_account), int(first_account), digest, datetime.now().isoformat(timespec='seconds')),
                    )
            except sqlite3.IntegrityError:
                flash('Não foi possível cadastrar a conta. Verifique o e-mail e o nome de usuário ou use a recuperação de senha.', 'error')
            else:
                return render_template(
                    'recovery_code.html', code=code, pending=not first_account, continue_url=url_for('login'),
                ), 201
    return render_template('register.html', first_account=first_account, username=username, email=email)


@app.route('/recover', methods=['GET', 'POST'])
def recover_account():
    if get_current_user() is not None:
        return redirect(url_for('account_settings'))
    email = normalize_email(request.form.get('email', ''))
    smtp = recovery_mail.load_settings(smtp_config_path())
    email_active = smtp is not None and smtp.recovery_enabled
    method = request.args.get('method', 'code')
    if method not in {'code', 'email', 'local'}:
        abort(404)
    if request.method == 'POST':
        if method == 'local':
            abort(405)
        if method == 'email' and not email_active:
            abort(400)
        if request.form.get('action') == 'send':
            if method != 'email':
                abort(400)
            auth_form_limit('recover-email', limit=5)
            email = normalize_email(request.form.get('request_email', ''))
            request_recovery_email(smtp, email)
            flash('Se o e-mail corresponder a uma conta aprovada, você receberá um código. Confira também o spam.', 'success')
            return render_template('recover.html', email=email, method=method, smtp_enabled=True)
        auth_form_limit('recover')
        code = request.form.get('recovery_code', '').strip()
        password = request.form.get('password', '')
        if error := password_form_error(password):
            flash(error, 'error')
        elif not valid_email(email) or not re.fullmatch(r'[A-Za-z0-9_-]{32}', code):
            flash('E-mail ou código de recuperação inválido.', 'error')
        else:
            new_code, new_digest = new_recovery_code()
            predicate = 'recovery_code_hash = ?'
            credentials = (recovery_code_digest(code),)
            if method == 'email':
                predicate = 'email_reset_hash = ? AND email_reset_expires > ?'
                credentials = (*credentials, int(time.time()))
            cursor = execute(
                f'''UPDATE users SET password_hash = ?, must_change_password = 0, recovery_code_hash = ?,
                           email_reset_hash = NULL, email_reset_expires = NULL
                    WHERE email = ? COLLATE NOCASE AND {predicate}''',
                (generate_password_hash(password), new_digest, email, *credentials),
            )
            if cursor.rowcount:
                session.clear()
                return render_template(
                    'recovery_code.html', code=new_code, recovered=True, continue_url=url_for('login'),
                )
            flash('E-mail ou código de recuperação inválido.', 'error')
    return render_template('recover.html', email=email, method=method, smtp_enabled=email_active)


def request_recovery_email(smtp: recovery_mail.MailSettings, email: str) -> None:
    if not valid_email(email):
        return
    now = int(time.time())
    code, digest = new_recovery_code()
    expires = now + recovery_mail.TOKEN_TTL
    cursor = execute(
        '''UPDATE users SET email_reset_hash = ?, email_reset_expires = ?
           WHERE email = ? COLLATE NOCASE AND is_approved = 1
             AND (email_reset_expires IS NULL OR email_reset_expires <= ?)''',
        (digest, expires, email, expires - recovery_mail.RESEND_DELAY),
    )
    if cursor.rowcount:
        try:
            recovery_mail.send_code(smtp, email, code)
        except (OSError, ValueError) as error:
            app.logger.warning('Falha ao enviar e-mail de recuperação (%s).', type(error).__name__)


def save_account_theme(user_id: int, theme: str | None) -> bool:
    if theme not in {'dark', 'light'}:
        return False
    with get_primary_db() as db:
        db.execute('UPDATE users SET theme = ? WHERE id = ?', (theme, user_id))
    return True


@app.post('/account/theme')
def update_theme():
    theme = request.form.get('theme')
    if not save_account_theme(get_current_user()['id'], theme):
        abort(400)
    if request.accept_mimetypes.best == 'application/json':
        return {'theme': theme}
    return redirect(url_for('account_settings'), code=303)


@app.route('/settings/notifications', methods=['GET', 'POST'])
def notification_settings():
    reminders = app.config.get('DESKTOP_REMINDERS')
    user = get_user_by_id(get_current_user()['id'])
    smtp_ready = recovery_mail.load_settings(smtp_config_path()) is not None
    email_ready = smtp_ready and valid_email(user['email'] or '')
    if request.method == 'POST':
        enabled = request.form.get('enabled', '0')
        channel = request.form.get('channel', 'desktop')
        if enabled not in {'0', '1'}:
            abort(400)
        if channel == 'email':
            if enabled == '1' and not email_ready:
                flash('Para ativar os lembretes, configure o SMTP e informe o e-mail da sua conta.', 'error')
            else:
                execute('UPDATE users SET email_reminders = ? WHERE id = ?', (int(enabled), user['id']))
                flash('Preferência de lembretes por e-mail salva.', 'success')
        elif channel != 'desktop':
            abort(400)
        elif reminders is None or not reminders.available:
            flash('Os lembretes estão indisponíveis neste computador.', 'error')
        elif reminders.save_enabled(enabled == '1'):
            flash('Preferência de notificações salva.', 'success')
        else:
            flash('Não foi possível salvar a preferência de notificações.', 'error')
        return redirect(url_for('notification_settings'), code=303)
    return render_template(
        'notifications.html', available=bool(reminders and reminders.available),
        enabled=bool(reminders and reminders.is_enabled()), smtp_ready=smtp_ready,
        email_ready=email_ready, email_enabled=bool(user['email_reminders']), email=user['email'],
    )


def smtp_config_path():
    return Path(app.config['DATABASE']).with_name('smtp.ini')


def send_due_email_reminders(stopped=lambda: False):
    settings = recovery_mail.load_settings(smtp_config_path())
    if settings is None:
        return 0
    return email_reminders.send_due(
        get_primary_db(), open_finance_db, settings, can_access_shared_area, stopped=stopped,
    )


@app.cli.command('send-due-reminders')
def send_due_reminders_command():
    sent = send_due_email_reminders()
    click.echo(f'Lembretes por e-mail enviados: {sent}.')


@contextmanager
def email_reminder_worker(enabled=True):
    if not enabled:
        yield
        return
    stop = threading.Event()

    def run():
        while not stop.is_set():
            try:
                with app.app_context():
                    send_due_email_reminders(stop.is_set)
            except (sqlite3.Error, OSError) as error:
                app.logger.warning('Verificação de lembretes por e-mail indisponível (%s).', type(error).__name__)
            stop.wait(60)

    thread = threading.Thread(target=run, name='INFinance email reminders', daemon=True)
    thread.start()
    try:
        yield
    finally:
        stop.set()


@app.route('/settings/email', methods=['GET', 'POST'])
@admin_required
def email_settings():
    path = smtp_config_path()
    saved = recovery_mail.load_settings(path)
    fields = {
        'host': saved.host if saved else '', 'port': saved.port if saved else 587,
        'security': saved.security if saved else 'starttls', 'sender': saved.sender if saved else '',
        'username': saved.username if saved else '', 'recovery_enabled': bool(saved and saved.recovery_enabled),
    }
    user = get_user_by_id(get_current_user()['id'])
    if request.method == 'POST':
        action = request.form.get('action')
        if action not in {'save', 'test'}:
            abort(400)
        auth_form_limit('smtp', limit=5)
        current = request.form.get('current_password', '')
        fields.update({
            key: request.form.get(key, '').strip() for key in ('host', 'port', 'security', 'sender', 'username')
        })
        fields['recovery_enabled'] = request.form.get('recovery_enabled') == '1'
        if len(current) > 128 or not check_password_hash(user['password_hash'], current):
            flash('A senha atual está incorreta.', 'error')
        else:
            try:
                port = fields['port']
                if not re.fullmatch(r'[0-9]{1,5}', port):
                    raise ValueError('Informe uma porta SMTP numérica.')
                with _SMTP_SETTINGS_LOCK:
                    previous = recovery_mail.load_settings(path)
                    password = request.form.get('smtp_password', '')
                    endpoint = (fields['host'].lower(), int(port), fields['security'], fields['username'])
                    if not password and previous and endpoint == (
                        previous.host.lower(), previous.port, previous.security, previous.username,
                    ):
                        password = previous.password
                    candidate = recovery_mail.make_settings(
                        fields['host'], int(port), fields['security'], fields['sender'],
                        fields['username'], password, fields['recovery_enabled'],
                    )
                    if action == 'save':
                        recovery_mail.save_settings(path, candidate)
                if action == 'save':
                    flash('Configuração de e-mail salva.', 'success')
                    return redirect(url_for('email_settings'), code=303)
                if not valid_email(user['email'] or ''):
                    raise ValueError('Cadastre seu e-mail em Minha conta para receber o teste.')
                recovery_mail.send_message(
                    candidate, user['email'], 'INFinance · Teste de SMTP',
                    'O INFinance conseguiu enviar uma mensagem com a configuração SMTP informada.',
                )
                flash('E-mail de teste entregue ao servidor SMTP. Confira sua caixa de entrada.', 'success')
            except ValueError as error:
                flash(str(error), 'error')
            except OSError as error:
                app.logger.warning('Falha na operação de configuração SMTP (%s).', type(error).__name__)
                flash('A operação SMTP falhou. Confira o servidor, as credenciais e as permissões da pasta de dados.', 'error')
    return render_template(
        'email_settings.html', fields=fields, saved=saved is not None,
        password_saved=bool(saved and saved.password), recipient=user['email'],
    )


@app.route('/account', methods=['GET', 'POST'])
def account_settings():
    user = get_user_by_id(get_current_user()['id'])
    email = user['email'] or ''
    if request.method == 'POST':
        if request.form.get('action') == 'theme':
            theme = request.form.get('theme')
            if save_account_theme(user['id'], theme):
                flash('Tema salvo para esta conta.', 'success')
            return redirect(url_for('account_settings'))
        auth_form_limit('account')
        email = normalize_email(request.form.get('email', ''))
        current = request.form.get('current_password', '')
        if not valid_email(email):
            flash('Informe um e-mail válido.', 'error')
        elif len(current) > 128 or not check_password_hash(user['password_hash'], current):
            flash('A senha atual está incorreta.', 'error')
        else:
            code, digest = new_recovery_code()
            try:
                cursor = execute(
                    '''UPDATE users SET email = ?, recovery_code_hash = ?,
                              email_reset_hash = NULL, email_reset_expires = NULL,
                              email_reminders = CASE WHEN email = ? COLLATE NOCASE THEN email_reminders ELSE 0 END
                       WHERE id = ? AND password_hash = ? AND is_approved = 1''',
                    (email, digest, email, user['id'], user['password_hash']),
                )
            except sqlite3.IntegrityError:
                get_db().rollback()
                flash('Este e-mail já está associado a uma conta.', 'error')
            else:
                if not cursor.rowcount:
                    session.clear()
                    return redirect(url_for('login'))
                return render_template('recovery_code.html', code=code, continue_url=url_for('account_settings'))
    return render_template('account.html', user=user, email=email)


@app.route('/account/password', methods=['GET', 'POST'])
def change_password():
    user = get_user_by_id(get_current_user()['id'])
    if request.method == 'POST':
        current = request.form.get('current_password', '')
        password = request.form.get('password', '')
        if len(current) > 128 or not check_password_hash(user['password_hash'], current):
            flash('A senha atual está incorreta.', 'error')
        elif not valid_password(password) or password == current:
            flash('Escolha uma nova senha diferente, com 12 a 128 caracteres.', 'error')
        else:
            cursor = execute(
                '''UPDATE users SET password_hash = ?, must_change_password = 0,
                          email_reset_hash = NULL, email_reset_expires = NULL
                   WHERE id = ? AND password_hash = ?''',
                (generate_password_hash(password), user['id'], user['password_hash']),
            )
            if not cursor.rowcount:
                session.clear()
                return redirect(url_for('login'))
            remove_legacy_setup_file(user)
            session.clear()
            flash('Senha alterada. Entre novamente.', 'success')
            return redirect(url_for('login'))
    return render_template('change_password.html')


@app.cli.command('reset-local-password')
@click.argument('username')
def reset_local_password(username):
    password = click.prompt('Nova senha', hide_input=True, confirmation_prompt=True)
    try:
        reset_password_for_local_user(username, password)
    except ValueError as error:
        raise click.ClickException(str(error)) from error
    click.echo('Senha alterada. Entre novamente e gere um código de recuperação em Minha conta.')


def reset_password_for_local_user(username, password):
    user = get_user_by_username(username)
    if user is None:
        raise ValueError('Usuário não encontrado nesta base de dados.')
    if not valid_password(password):
        raise ValueError('Escolha uma senha com 12 a 128 caracteres.')
    cursor = execute(
        '''UPDATE users SET password_hash = ?, must_change_password = 0, recovery_code_hash = NULL,
                  email_reset_hash = NULL, email_reset_expires = NULL
           WHERE id = ?''',
        (generate_password_hash(password), user['id']),
    )
    if not cursor.rowcount:
        raise ValueError('Usuário não encontrado nesta base de dados.')
    remove_legacy_setup_file(user)


def remove_legacy_setup_file(user):
    if is_protected_system_user(user):
        try:
            SETUP_PASSWORD_FILE.unlink(missing_ok=True)
        except OSError:
            app.logger.warning('Não foi possível remover o arquivo legado de senha temporária.')


@app.route('/logout', methods=['POST'])
def logout() -> Response:
    sign_out_user()
    flash('Sessão encerrada.', 'session-success')
    return redirect(url_for('login'))


@app.route('/users')
@admin_required
def users() -> str:
    all_users = fetch_all(
        'SELECT id, username, email, role, is_approved, shared_access, last_login_at FROM users ORDER BY is_approved, id'
    )
    total_users = len(all_users)
    users_view: list[dict[str, Any]] = []
    for row in all_users:
        row_data = dict(row)
        row_data['is_protected'] = is_protected_system_user(row)
        row_data['can_delete'] = not row_data['is_protected'] and row['id'] != get_current_user()['id']
        users_view.append(row_data)
    return render_template('users.html', users=users_view, total_users=total_users)


@app.route('/users/<int:user_id>/username', methods=['POST'])
@admin_required
def update_user_username(user_id: int) -> Response:
    user = get_user_by_id(user_id)
    if user is None:
        flash('Usuário não encontrado.', 'error')
        return redirect(url_for('users'))
    if is_protected_system_user(user):
        flash('O nome do administrador inicial é protegido.', 'error')
        return redirect(url_for('users'))

    username = normalize_username(request.form.get('username', ''))
    if not USERNAME.fullmatch(username):
        flash('Informe de 3 a 40 caracteres com letras, números, ponto, hífen ou sublinhado.', 'error')
        return redirect(url_for('users'))

    existing = get_user_by_username(username)
    if existing is not None and int(existing['id']) != int(user_id):
        flash('Usuário já existe.', 'error')
        return redirect(url_for('users'))

    try:
        execute('UPDATE users SET username = ? WHERE id = ?', (username, user_id))
    except sqlite3.IntegrityError:
        get_db().rollback()
        flash('Usuário já existe.', 'error')
        return redirect(url_for('users'))
    flash('Usuário atualizado com sucesso.', 'success')
    return redirect(url_for('users'))


@app.route('/users/<int:user_id>/role', methods=['POST'])
@admin_required
def update_user_role(user_id: int) -> Response:
    user = get_user_by_id(user_id)
    if user is None or not user['is_approved']:
        flash('Aprove a conta antes de atribuir um perfil.', 'error')
        return redirect(url_for('users'))

    role = (request.form.get('role', user['role']) or user['role']).strip().lower()
    if role not in VALID_ROLES:
        flash('Perfil inválido.', 'error')
        return redirect(url_for('users'))

    current = get_current_user()
    if (current['id'] == user_id or is_protected_system_user(user)) and role != 'admin':
        flash('Você não pode remover seu próprio perfil administrador nem o do administrador inicial.', 'error')
        return redirect(url_for('users'))

    execute('UPDATE users SET role = ? WHERE id = ?', (role, user_id))
    flash('Perfil atualizado com sucesso.', 'success')
    return redirect(url_for('users'))


@app.route('/users/<int:user_id>/approve', methods=['POST'])
@admin_required
def approve_user(user_id: int) -> Response:
    shared_access = request.form.get('shared_access')
    if shared_access not in {'0', '1'}:
        flash('Escolha se a conta terá acesso à Área compartilhada.', 'error')
        return redirect(url_for('users'))
    cursor = execute(
        'UPDATE users SET is_approved = 1, shared_access = ? WHERE id = ? AND is_approved = 0',
        (int(shared_access), user_id),
    )
    if cursor.rowcount:
        flash('Conta aprovada.', 'success')
    else:
        flash('Nenhuma conta pendente encontrada.', 'error')
    return redirect(url_for('users'))


@app.post('/users/<int:user_id>/shared-access')
@admin_required
def update_user_shared_access(user_id):
    user = get_user_by_id(user_id)
    shared_access = request.form.get('shared_access')
    if user is None or not user['is_approved'] or is_protected_system_user(user) or shared_access not in {'0', '1'}:
        flash('Não foi possível alterar o acesso à Área compartilhada.', 'error')
    else:
        execute('UPDATE users SET shared_access = ? WHERE id = ?', (int(shared_access), user_id))
        flash('Acesso à Área compartilhada atualizado.', 'success')
    return redirect(url_for('users'))


@app.route('/users/<int:user_id>/delete', methods=['POST'])
@admin_required
def delete_user(user_id: int) -> Response:
    user = get_user_by_id(user_id)
    if user is None:
        flash('Usuário não encontrado.', 'error')
        return redirect(url_for('users'))

    if is_protected_system_user(user) or get_current_user()['id'] == user_id:
        flash('O administrador inicial e a própria conta não podem ser excluídos por aqui.', 'error')
        return redirect(url_for('users'))

    if count_users() <= 1:
        flash('Não é permitido excluir o último usuário do sistema.', 'error')
        return redirect(url_for('users'))

    try:
        execute('DELETE FROM users WHERE id = ?', (user_id,))
    except sqlite3.IntegrityError:
        get_primary_db().rollback()
        flash('O usuário é titular de um espaço financeiro.', 'error')
        return redirect(url_for('users'))
    flash('Usuário excluído com sucesso.', 'success')
    return redirect(url_for('users'))


@app.route('/')
def dashboard() -> str:
    transactions = get_transactions_filtered(limit=12)
    totals = summarize_transactions_sql()
    company = get_company_settings()

    current_month = datetime.now().strftime('%Y-%m')
    month_data = build_monthly_report_data(current_month)
    today = date.today()
    db = get_db()
    accounts = account_balances(db, today.isoformat())
    cash_position = None
    if accounts:
        balance_cents = sum(row['balance_cents'] for row in accounts)
        reserved_cents = sum(max(0, row['balance_cents']) for row in accounts if row['kind'] == 'reserve')
        cutoff = (today + timedelta(days=30)).isoformat()
        committed_cents = sum(row['remaining_cents'] for row in commitment_store.rows_for(db, pending_only=True)
                              if row['kind'] == 'payable' and row['due_on'] <= cutoff)
        cash_position = {
            'balance': balance_cents,
            'reserved': reserved_cents,
            'committed': committed_cents,
            'free': balance_cents - reserved_cents - committed_cents,
        }

    client_total = fetch_one('SELECT COUNT(*) AS total FROM clients')['total']
    service_total = fetch_one('SELECT COUNT(*) AS total FROM services')['total']
    expense_total_count = fetch_one('SELECT COUNT(*) AS total FROM expenses')['total']

    return render_template(
        'dashboard.html',
        transactions=transactions,
        totals=totals,
        month_data=month_data,
        cash_position=cash_position,
        company=company,
        client_total=client_total,
        service_total=service_total,
        expense_total_count=expense_total_count,
    )


@app.route('/about', methods=['GET', 'POST'])
def about() -> str:
    authors = [
        {
            **author,
            'initials': ''.join(part[0] for part in author['name'].split()[:2]).upper() or 'IF',
        }
        for author in AUTHORS
    ]
    update = updates.check_for_update(APP_VERSION) if request.method == 'POST' else None
    return render_template('about.html', authors=authors, version=APP_VERSION, update=update)


@app.get('/ajuda')
def help_page():
    return render_template('help.html')


@app.route('/company', methods=['GET', 'POST'])
def company_settings() -> str:
    settings = get_company_settings()

    if request.method == 'POST':
        company_name = request.form.get('company_name', '').strip() or settings['company_name']
        legal_name = request.form.get('legal_name', '').strip()
        tax_regime = request.form.get('tax_regime', 'Simples Nacional').strip() or 'Simples Nacional'
        employees_count = request.form.get('employees_count', type=int)
        payroll_monthly = form_amount('payroll_monthly', 0.0)
        prolabore_monthly = form_amount('prolabore_monthly', 0.0)
        notes = request.form.get('notes', '').strip()

        employees_count = employees_count or 0
        if not 0 <= employees_count <= 2**31 - 1 or payroll_monthly is None or prolabore_monthly is None:
            flash('Informe valores válidos para funcionários, folha e pró-labore.', 'error')
            return redirect(url_for('company_settings'))

        execute(
            '''UPDATE company_settings
               SET company_name = ?, legal_name = ?, tax_regime = ?, employees_count = ?,
                   payroll_monthly = ?, prolabore_monthly = ?, notes = ?, updated_at = ?
               WHERE id = 1''',
            (
                company_name,
                legal_name,
                tax_regime,
                employees_count,
                payroll_monthly,
                prolabore_monthly,
                notes,
                datetime.now().isoformat(timespec='seconds'),
            ),
        )
        flash('Configurações da empresa atualizadas com sucesso.', 'success')
        return redirect(url_for('company_settings'))

    return render_template('company.html', company=settings)


@app.route('/clients', methods=['GET', 'POST'])
def clients() -> str:
    if request.method == 'POST':
        name = request.form.get('name', '').strip()
        person_type = request.form.get('person_type', 'PF').strip().upper()
        notes = request.form.get('notes', '').strip()

        if not name:
            flash('Informe o nome do cliente.', 'error')
            return redirect(url_for('clients'))

        if person_type not in {'PF', 'PJ'}:
            person_type = 'PF'

        execute(
            'INSERT INTO clients (name, person_type, notes, created_at) VALUES (?, ?, ?, ?)',
            (name, person_type, notes, datetime.now().isoformat(timespec='seconds')),
        )
        flash('Cliente cadastrado com sucesso.', 'success')
        return redirect(url_for('clients'))

    search_query = parse_search_term(request.args.get('q', ''))
    page = parse_page_or_default(request.args.get('page', '1'))
    where_clauses: list[str] = []
    params: list[Any] = []

    if search_query:
        like_term = f'%{search_query.lower()}%'
        where_clauses.append("(LOWER(name) LIKE ? OR LOWER(COALESCE(notes, '')) LIKE ?)")
        params.extend((like_term, like_term))

    where_sql = f" WHERE {' AND '.join(where_clauses)}" if where_clauses else ''
    total_row = fetch_one(f'SELECT COUNT(*) AS total FROM clients{where_sql}', tuple(params))
    total_items = int(total_row['total'] or 0) if total_row is not None else 0
    pagination = build_pagination(total_items, page, CLIENTS_PER_PAGE)

    page_params = [*params, int(pagination['per_page']), int(pagination['offset'])]
    rows = fetch_all(
        f'SELECT * FROM clients{where_sql} ORDER BY id DESC LIMIT ? OFFSET ?',
        tuple(page_params),
    )
    return render_template('clients.html', clients=rows, search_query=search_query, pagination=pagination)


@app.route('/clients/<int:client_id>/edit', methods=['GET', 'POST'])
def edit_client(client_id: int) -> str:
    row = fetch_one('SELECT * FROM clients WHERE id = ?', (client_id,))
    if row is None:
        flash('Cliente não encontrado.', 'error')
        return redirect(url_for('clients'))

    if request.method == 'POST':
        name = request.form.get('name', '').strip()
        person_type = request.form.get('person_type', 'PF').strip().upper()
        notes = request.form.get('notes', '').strip()

        if not name:
            flash('Informe o nome do cliente.', 'error')
            return redirect(url_for('edit_client', client_id=client_id))

        if person_type not in {'PF', 'PJ'}:
            person_type = row['person_type']

        execute(
            'UPDATE clients SET name = ?, person_type = ?, notes = ? WHERE id = ?',
            (name, person_type, notes, client_id),
        )
        flash('Cliente atualizado com sucesso.', 'success')
        return redirect(url_for('clients'))

    return render_template('client_edit.html', client=row)


@app.route('/clients/<int:client_id>/delete', methods=['POST'])
def delete_client(client_id: int):
    linked = fetch_one('SELECT COUNT(*) AS total FROM transactions WHERE client_id = ?', (client_id,))
    if linked and linked['total'] > 0:
        flash('Não foi possível excluir: existem entradas vinculadas a este cliente.', 'error')
        return redirect(url_for('clients'))

    execute('DELETE FROM clients WHERE id = ?', (client_id,))
    flash('Cliente excluído com sucesso.', 'success')
    return redirect(url_for('clients'))


@app.route('/services', methods=['GET', 'POST'])
def services() -> str:
    if request.method == 'POST':
        name = request.form.get('name', '').strip()
        service_type = request.form.get('service_type', 'operacional').strip()
        tax_rate = normalize_percent_input(request.form.get('tax_rate', '0'))
        cnae = request.form.get('cnae', '').strip()
        cnae_description = request.form.get('cnae_description', '').strip()
        annex = parse_annex(request.form.get('annex', 'III_V'), 'III_V')
        factor_r_applicable = 1 if to_bool(request.form.get('factor_r_applicable')) else 0
        description_template = request.form.get('description_template', '').strip()

        if not name:
            flash('Informe o nome do serviço.', 'error')
            return redirect(url_for('services'))

        if service_type not in SERVICE_TYPES:
            service_type = 'personalizado'

        execute(
            '''INSERT INTO services (
                   name, service_type, tax_rate, cnae, cnae_description, annex, factor_r_applicable,
                   description_template, created_at
               ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)''',
            (
                name,
                service_type,
                tax_rate,
                cnae,
                cnae_description,
                annex,
                factor_r_applicable,
                description_template,
                datetime.now().isoformat(timespec='seconds'),
            ),
        )
        flash('Serviço cadastrado com sucesso.', 'success')
        return redirect(url_for('services'))

    search_query = parse_search_term(request.args.get('q', ''))
    page = parse_page_or_default(request.args.get('page', '1'))
    where_clauses: list[str] = []
    params: list[Any] = []

    if search_query:
        like_term = f'%{search_query.lower()}%'
        where_clauses.append(
            "("
            "LOWER(name) LIKE ? OR "
            "LOWER(COALESCE(cnae, '')) LIKE ? OR "
            "LOWER(COALESCE(cnae_description, '')) LIKE ?"
            ")"
        )
        params.extend((like_term, like_term, like_term))

    where_sql = f" WHERE {' AND '.join(where_clauses)}" if where_clauses else ''
    total_row = fetch_one(f'SELECT COUNT(*) AS total FROM services{where_sql}', tuple(params))
    total_items = int(total_row['total'] or 0) if total_row is not None else 0
    pagination = build_pagination(total_items, page, SERVICES_PER_PAGE)

    page_params = [*params, int(pagination['per_page']), int(pagination['offset'])]
    rows = fetch_all(
        f'SELECT * FROM services{where_sql} ORDER BY id DESC LIMIT ? OFFSET ?',
        tuple(page_params),
    )
    return render_template('services.html', services=rows, search_query=search_query, pagination=pagination)


@app.route('/services/<int:service_id>/edit', methods=['GET', 'POST'])
def edit_service(service_id: int) -> str:
    row = fetch_one('SELECT * FROM services WHERE id = ?', (service_id,))
    if row is None:
        flash('Serviço não encontrado.', 'error')
        return redirect(url_for('services'))

    if request.method == 'POST':
        name = request.form.get('name', '').strip()
        service_type = request.form.get('service_type', row['service_type']).strip()
        tax_rate_raw = request.form.get('tax_rate')
        tax_rate = row['tax_rate'] if tax_rate_raw is None else normalize_percent_input(tax_rate_raw)
        cnae = request.form.get('cnae', '').strip()
        cnae_description = request.form.get('cnae_description', '').strip()
        annex = parse_annex(request.form.get('annex', row['annex'] if row['annex'] else 'III_V'), row['annex'] if row['annex'] else 'III_V')
        factor_r_applicable = 1 if to_bool(request.form.get('factor_r_applicable')) else 0
        description_template = request.form.get('description_template', '').strip()

        if not name:
            flash('Informe o nome do serviço.', 'error')
            return redirect(url_for('edit_service', service_id=service_id))

        if service_type not in SERVICE_TYPES:
            service_type = row['service_type']

        execute(
            '''UPDATE services
               SET name = ?, service_type = ?, tax_rate = ?, cnae = ?, cnae_description = ?,
                   annex = ?, factor_r_applicable = ?, description_template = ?
               WHERE id = ?''',
            (
                name,
                service_type,
                tax_rate,
                cnae,
                cnae_description,
                annex,
                factor_r_applicable,
                description_template,
                service_id,
            ),
        )
        flash('Serviço atualizado com sucesso.', 'success')
        return redirect(url_for('services'))

    return render_template('service_edit.html', service=row)


@app.route('/services/<int:service_id>/delete', methods=['POST'])
def delete_service(service_id: int):
    linked = fetch_one('SELECT COUNT(*) AS total FROM transactions WHERE service_id = ?', (service_id,))
    if linked and linked['total'] > 0:
        flash('Não foi possível excluir: existem entradas vinculadas a este serviço.', 'error')
        return redirect(url_for('services'))

    execute('DELETE FROM services WHERE id = ?', (service_id,))
    flash('Serviço excluído com sucesso.', 'success')
    return redirect(url_for('services'))

@app.route('/transactions', methods=['GET', 'POST'])
def transactions() -> str:
    if request.method == 'POST':
        client_id = request.form.get('client_id', type=int)
        service_id = request.form.get('service_id', type=int)
        amount = form_cents('amount')
        channel = request.form.get('channel', 'PJ').strip().upper()
        invoice_issued = 1 if request.form.get('invoice_issued') == 'on' else 0
        invoice_number = request.form.get('invoice_number', '').strip()
        invoice_description = request.form.get('invoice_description', '').strip()
        expected_pf_tax = form_cents('expected_pf_tax', 0)
        date_received = parse_date_or_default(request.form.get('date_received', ''))
        status = request.form.get('status', 'recebido').strip()
        notes = request.form.get('notes', '').strip()

        if not client_id or not service_id or amount is None or expected_pf_tax is None:
            flash('Preencha cliente, serviço e valor.', 'error')
            return redirect(url_for('transactions'))

        if amount <= 0:
            flash('Informe um valor maior que zero.', 'error')
            return redirect(url_for('transactions'))

        if not transaction_references_exist(client_id, service_id):
            flash('Selecione um cliente e um serviço cadastrados.', 'error')
            return redirect(url_for('transactions'))

        if channel not in CHANNELS:
            channel = 'PJ'

        if status not in TRANSACTION_STATUS:
            status = 'recebido'

        try:
            account_id = form_cash_account(date_received)
        except ValueError as exc:
            flash(str(exc), 'error')
            return redirect(url_for('transactions'))
        execute(
            '''INSERT INTO transactions (
                   client_id, service_id, amount, channel, invoice_issued, invoice_number,
                   invoice_description, expected_pf_tax, date_received, status, notes, created_at,
                   amount_cents, expected_pf_tax_cents, cash_account_id
               ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)''',
            (
                client_id,
                service_id,
                reais(amount),
                channel,
                invoice_issued,
                invoice_number,
                invoice_description,
                reais(expected_pf_tax),
                date_received,
                status,
                notes,
                datetime.now().isoformat(timespec='seconds'),
                amount, expected_pf_tax, account_id,
            ),
        )
        flash('Entrada cadastrada com sucesso.', 'success')
        return redirect(url_for('transactions'))

    client_rows = fetch_all('SELECT * FROM clients ORDER BY name ASC')
    service_rows = fetch_all('SELECT * FROM services ORDER BY name ASC')
    selected_month = parse_month_or_none(request.args.get('month', ''))
    search_query = parse_search_term(request.args.get('q', ''))
    page = parse_page_or_default(request.args.get('page', '1'))
    total_items = count_transactions_filtered(selected_month, search_query or None)
    pagination = build_pagination(total_items, page, TRANSACTIONS_PER_PAGE)
    rendered = get_transactions_filtered(
        selected_month,
        limit=int(pagination['per_page']),
        offset=int(pagination['offset']),
        search=search_query or None,
    )

    return render_template(
        'transactions.html',
        clients=client_rows,
        services=service_rows,
        cash_accounts=cash.accounts(get_db()),
        transactions=rendered,
        selected_month=selected_month or '',
        search_query=search_query,
        pagination=pagination,
    )


@app.route('/transactions/<int:transaction_id>/edit', methods=['GET', 'POST'])
def edit_transaction(transaction_id: int) -> str:
    row = fetch_one('SELECT * FROM transactions WHERE id = ?', (transaction_id,))
    if row is None:
        flash('Entrada não encontrada.', 'error')
        return redirect(url_for('transactions'))

    if request.method == 'POST':
        client_id = request.form.get('client_id', type=int)
        service_id = request.form.get('service_id', type=int)
        amount = form_cents('amount')
        channel = request.form.get('channel', row['channel']).strip().upper()
        invoice_issued = 1 if request.form.get('invoice_issued') == 'on' else 0
        invoice_number = request.form.get('invoice_number', '').strip()
        invoice_description = request.form.get('invoice_description', '').strip()
        expected_pf_tax = form_cents('expected_pf_tax', 0)
        date_received = parse_date_or_default(request.form.get('date_received', ''), row['date_received'])
        status = request.form.get('status', row['status']).strip()
        notes = request.form.get('notes', '').strip()

        if not client_id or not service_id or amount is None or amount <= 0 or expected_pf_tax is None:
            flash('Preencha cliente, serviço e valor válido.', 'error')
            return redirect(url_for('edit_transaction', transaction_id=transaction_id))

        if not transaction_references_exist(client_id, service_id):
            flash('Selecione um cliente e um serviço cadastrados.', 'error')
            return redirect(url_for('edit_transaction', transaction_id=transaction_id))

        if channel not in CHANNELS:
            channel = row['channel']

        if status not in TRANSACTION_STATUS:
            status = row['status']

        try:
            account_id = form_cash_account(date_received, row['cash_account_id'])
        except ValueError as exc:
            flash(str(exc), 'error')
            return redirect(url_for('edit_transaction', transaction_id=transaction_id))
        execute(
            '''UPDATE transactions
               SET client_id = ?, service_id = ?, amount = ?, channel = ?, invoice_issued = ?,
                   invoice_number = ?, invoice_description = ?, expected_pf_tax = ?, date_received = ?,
                   status = ?, notes = ?, amount_cents = ?, expected_pf_tax_cents = ?, cash_account_id = ?,
                   tax_rate_snapshot = CASE WHEN service_id = ? THEN tax_rate_snapshot ELSE
                       (SELECT CAST(tax_rate AS TEXT) FROM services WHERE id = ?) END
               WHERE id = ?''',
            (
                client_id,
                service_id,
                reais(amount),
                channel,
                invoice_issued,
                invoice_number,
                invoice_description,
                reais(expected_pf_tax),
                date_received,
                status,
                notes,
                amount, expected_pf_tax, account_id, service_id, service_id,
                transaction_id,
            ),
        )
        flash('Entrada atualizada com sucesso.', 'success')
        return redirect(url_for('transactions'))

    client_rows = fetch_all('SELECT * FROM clients ORDER BY name ASC')
    service_rows = fetch_all('SELECT * FROM services ORDER BY name ASC')
    return render_template(
        'transaction_edit.html', transaction=row, clients=client_rows, services=service_rows,
        cash_accounts=cash.accounts(get_db()),
    )


@app.route('/transactions/<int:transaction_id>/delete', methods=['POST'])
def delete_transaction(transaction_id: int):
    execute('DELETE FROM transactions WHERE id = ?', (transaction_id,))
    flash('Entrada excluída com sucesso.', 'success')
    return redirect(url_for('transactions'))


@app.route('/expenses', methods=['GET', 'POST'])
def expenses() -> str:
    if request.method == 'POST':
        description = request.form.get('description', '').strip()
        category = request.form.get('category', 'outros').strip()
        amount = form_cents('amount')
        date_incurred = parse_date_or_default(request.form.get('date_incurred', ''))
        is_fixed = 1 if request.form.get('is_fixed') == 'on' else 0
        notes = request.form.get('notes', '').strip()

        if not description or amount is None or amount <= 0:
            flash('Preencha descrição e valor válido para a despesa.', 'error')
            return redirect(url_for('expenses'))

        if category not in EXPENSE_CATEGORIES:
            category = 'outros'

        try:
            account_id = form_cash_account(date_incurred)
        except ValueError as exc:
            flash(str(exc), 'error')
            return redirect(url_for('expenses'))
        execute(
            '''INSERT INTO expenses (description, category, amount, date_incurred, is_fixed, notes, created_at,
                                     amount_cents, cash_account_id) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)''',
            (description, category, reais(amount), date_incurred, is_fixed, notes,
             datetime.now().isoformat(timespec='seconds'), amount, account_id),
        )
        flash('Despesa cadastrada com sucesso.', 'success')
        return redirect(url_for('expenses'))

    selected_month = parse_month_or_none(request.args.get('month', ''))
    search_query = parse_search_term(request.args.get('q', ''))
    page = parse_page_or_default(request.args.get('page', '1'))
    total_items = count_expenses_filtered(selected_month, search_query or None)
    pagination = build_pagination(total_items, page, EXPENSES_PER_PAGE)
    rows = get_expenses_filtered(
        selected_month,
        limit=int(pagination['per_page']),
        offset=int(pagination['offset']),
        search=search_query or None,
    )
    total = summarize_expenses_total(selected_month, search_query or None)
    return render_template(
        'expenses.html',
        expenses=rows,
        cash_accounts=cash.accounts(get_db()),
        expense_total=total,
        selected_month=selected_month or '',
        search_query=search_query,
        pagination=pagination,
    )


@app.route('/expenses/<int:expense_id>/edit', methods=['GET', 'POST'])
def edit_expense(expense_id: int) -> str:
    row = fetch_one('SELECT * FROM expenses WHERE id = ?', (expense_id,))
    if row is None:
        flash('Despesa não encontrada.', 'error')
        return redirect(url_for('expenses'))

    if request.method == 'POST':
        description = request.form.get('description', '').strip()
        category = request.form.get('category', row['category']).strip()
        amount = form_cents('amount')
        date_incurred = parse_date_or_default(request.form.get('date_incurred', ''), row['date_incurred'])
        is_fixed = 1 if request.form.get('is_fixed') == 'on' else 0
        notes = request.form.get('notes', '').strip()

        if not description or amount is None or amount <= 0:
            flash('Preencha descrição e valor válido para a despesa.', 'error')
            return redirect(url_for('edit_expense', expense_id=expense_id))

        if category not in EXPENSE_CATEGORIES:
            category = row['category']

        try:
            account_id = form_cash_account(date_incurred, row['cash_account_id'])
        except ValueError as exc:
            flash(str(exc), 'error')
            return redirect(url_for('edit_expense', expense_id=expense_id))
        execute(
            '''UPDATE expenses
               SET description = ?, category = ?, amount = ?, date_incurred = ?, is_fixed = ?, notes = ?,
                   amount_cents = ?, cash_account_id = ?
               WHERE id = ?''',
            (description, category, reais(amount), date_incurred, is_fixed, notes, amount, account_id, expense_id),
        )
        flash('Despesa atualizada com sucesso.', 'success')
        return redirect(url_for('expenses'))

    return render_template('expense_edit.html', expense=row, cash_accounts=cash.accounts(get_db()))


@app.route('/expenses/<int:expense_id>/delete', methods=['POST'])
def delete_expense(expense_id: int):
    execute('DELETE FROM expenses WHERE id = ?', (expense_id,))
    flash('Despesa excluída com sucesso.', 'success')
    return redirect(url_for('expenses'))


@app.route('/simulator', methods=['GET', 'POST'])
def simulator() -> str:
    service_rows = fetch_all('SELECT * FROM services ORDER BY name ASC')
    result = None
    selected_service = None
    form_data = {
        'service_id': '',
        'amount': '',
        'channel': 'PJ',
        'invoice_issued': False,
        'expected_pf_tax': '0',
    }

    if request.method == 'POST':
        if not service_rows:
            flash('Cadastre ao menos um serviço antes de usar o simulador.', 'error')
            return redirect(url_for('services'))

        service_id_raw = (request.form.get('service_id') or '').strip()
        amount_raw = (request.form.get('amount') or '').strip().replace(',', '.')
        expected_pf_tax_raw = (request.form.get('expected_pf_tax') or '').strip().replace(',', '.')
        amount = safe_float(amount_raw, 0.0) or 0.0
        service_id = request.form.get('service_id', type=int)
        channel = request.form.get('channel', 'PJ').strip().upper()
        invoice_issued = request.form.get('invoice_issued') == 'on'
        expected_pf_tax = safe_float(expected_pf_tax_raw, 0.0) or 0.0

        if channel not in CHANNELS:
            channel = 'PJ'

        form_data = {
            'service_id': service_id_raw,
            'amount': amount_raw,
            'channel': channel,
            'invoice_issued': invoice_issued,
            'expected_pf_tax': expected_pf_tax_raw or '0',
        }

        selected_service = fetch_one('SELECT * FROM services WHERE id = ?', (service_id,))
        if selected_service:
            result = calculate_transaction(amount, channel, invoice_issued, selected_service['tax_rate'], expected_pf_tax)
            result['service_name'] = selected_service['name']
            result['service_rate_percent'] = round(selected_service['tax_rate'] * 100, 2)
            result['cnae'] = selected_service['cnae']
            result['annex'] = selected_service['annex'] or 'III'

    return render_template(
        'simulator.html',
        services=service_rows,
        result=result,
        selected_service=selected_service,
        form_data=form_data,
    )


@app.route('/das/receitas', methods=['GET', 'POST'])
def das_grouped():
    amounts = {key: '' for key in ANNEX_OPTIONS}
    fields = {'competence': f'{RULE_YEAR}-01', 'started_on': '', 'gross_history': '', 'payroll': ''}
    result = None
    error = None
    if request.method == 'POST':
        fields = {key: request.form.get(key, '').strip() for key in fields}
        amounts = {key: request.form.get(f'revenue_{key}', '').strip() for key in amounts}
        try:
            competence = parse_month_or_none(fields['competence'])
            start = parse_month_or_none(fields['started_on'])
            if not competence or not competence.startswith(f'{RULE_YEAR}-'):
                raise ValueError(f'Informe uma competência de {RULE_YEAR}.')
            if fields['started_on'] and not start:
                raise ValueError('Informe um mês válido para o início de atividade.')
            revenues = {key: Decimal(to_cents(value or '0')) / 100 for key, value in amounts.items()}
            past_gross = Decimal(to_cents(fields['gross_history'] or '0')) / 100
            payroll = Decimal(to_cents(fields['payroll'])) / 100
            if start != competence and not fields['gross_history']:
                raise ValueError('Informe a receita do histórico, inclusive quando for zero.')
            result = simulate_grouped_das(revenues, past_gross, payroll, competence, start)
        except ValueError as exc:
            error = str(exc)
    return render_template('das_grouped.html', fields=fields, amounts=amounts, result=result, error=error,
                           rule_year=RULE_YEAR, official_manual=PGDAS_MANUAL)


@app.route('/das', methods=['GET', 'POST'])
def das_advanced() -> str:
    company = get_company_settings()
    payroll_default_12m = (float(company['payroll_monthly']) + float(company['prolabore_monthly'])) * 12
    today = datetime.now()
    result = None
    input_data = {
        'competence': today.strftime('%Y-%m') if today.year == RULE_YEAR else f'{RULE_YEAR}-12',
        'monthly_revenue': 0.0,
        'rbt12': 0.0,
        'payroll_12m': payroll_default_12m,
        'annex_mode': 'III_V',
        'forced_annex': '',
    }

    if request.method == 'POST':
        input_data = {
            'competence': request.form.get('competence', '').strip(),
            'monthly_revenue': form_amount('monthly_revenue', 0.0),
            'rbt12': form_amount('rbt12', 0.0),
            'payroll_12m': form_amount('payroll_12m', payroll_default_12m),
            'annex_mode': parse_annex(request.form.get('annex_mode', 'III_V'), 'III_V'),
            'forced_annex': request.form.get('forced_annex', '').strip().upper(),
        }

        if any(input_data[field] is None for field in ('monthly_revenue', 'rbt12', 'payroll_12m')):
            result = {'error': 'Informe valores monetários válidos.'}
        else:
            result = calculate_das_advanced(
                monthly_revenue=input_data['monthly_revenue'],
                rbt12=input_data['rbt12'],
                payroll_12m=input_data['payroll_12m'],
                annex_mode=input_data['annex_mode'],
                forced_annex=input_data['forced_annex'] or None,
                competence=input_data['competence'],
            )

    return render_template('das.html', result=result, input_data=input_data, company=company,
                           rule_year=RULE_YEAR, rule_source=RULE_SOURCE, sublimit_source=SUBLIMIT_SOURCE)


@app.route('/reports/monthly')
def monthly_report() -> str:
    month = parse_month_or_default(request.args.get('month', ''))
    data = build_monthly_report_data(month)
    data['company'] = get_company_settings()
    return render_template('monthly_report.html', **data)


@app.route('/planning/dividas', methods=['GET', 'POST'])
def debt_strategies():
    rows = [{'balance': '', 'minimum': '', 'rate': ''} for _ in range(8)]
    extra = monthly_cash = ''
    result = error = None
    if request.method == 'POST':
        extra = request.form.get('extra', '').strip()
        monthly_cash = request.form.get('monthly_cash', '').strip()
        rows = [{name: request.form.get(f'{name}_{index}', '').strip() for name in row}
                for index, row in enumerate(rows, start=1)]
        try:
            debts = [{name: parse_number(value) for name, value in row.items()} for row in rows if any(row.values())]
            result = compare_debt_strategies(debts, parse_number(extra), parse_number(monthly_cash))
        except ValueError as exc:
            error = str(exc)
    return render_template('debt_strategies.html', rows=rows, extra=extra, monthly_cash=monthly_cash,
                           result=result, error=error)


@app.route('/planning', methods=['GET', 'POST'])
def planning():
    calculators = {
        'recovery': (
            'Cenário de recuperação',
            'Use valores mensais. O resultado compara o saldo com e sem parcelas de dívidas.',
            recovery_scenario,
            {'recurring': 'Receita recorrente', 'additional': 'Receita adicional',
             'essentials': 'Despesas essenciais', 'installments': 'Parcelas de dívidas', 'taxes': 'Tributos estimados'},
            {'revenue': 'Receita total', 'before_debt': 'Saldo sem parcelas', 'balance': 'Saldo com parcelas',
             'gap': 'Valor que falta para equilibrar o mês'},
        ),
        'pricing': (
            'Preço de serviço',
            'Inclua o rateio de despesas fixas no custo da hora uma vez. Tributos e margem são percentuais do preço.',
            service_price,
            {'hours': 'Horas de trabalho', 'hourly_cost': 'Custo por hora (R$)', 'extra_costs': 'Outros custos (R$)',
             'tax_percent': 'Tributos sobre o preço (%)', 'margin_percent': 'Margem desejada (%)'},
            {'cost': 'Custo total', 'price': 'Preço estimado'},
        ),
        'debt': (
            'Antecipação de dívida',
            'Cenário de parcela fixa com juros mensais. A antecipação reduz o principal hoje. Informe os valores do contrato. Multas, descontos e custos extras ficam fora desta estimativa.',
            compare_debt_payment,
            {'balance': 'Saldo principal', 'interest': 'Juros mensais (%)', 'installment': 'Parcela mensal',
             'extra_payment': 'Antecipação hoje', 'free_cash': 'Caixa livre hoje', 'minimum_reserve': 'Reserva mínima'},
            {'normal_months': 'Prazo original', 'early_months': 'Prazo após antecipação',
             'normal_total': 'Total sem antecipação', 'early_total': 'Total com antecipação',
             'interest_savings': 'Diferença de juros', 'cash_after': 'Caixa após antecipar', 'reserve_gap': 'Falta para a reserva mínima'},
        ),
        'investment': (
            'Projeção de investimento',
            'Use uma taxa mensal assumida já líquida das taxas e dos tributos relevantes. Os aportes ocorrem no fim do mês. O saldo real é ajustado pela inflação informada.',
            project_investment,
            {'initial': 'Capital inicial', 'contribution': 'Aporte mensal', 'months': 'Meses',
             'monthly_return': 'Retorno mensal líquido (%)', 'monthly_inflation': 'Inflação mensal (%)'},
            {'contributed': 'Total aportado', 'nominal': 'Saldo nominal estimado',
             'real': 'Saldo em reais de hoje', 'growth': 'Rendimento estimado'},
        ),
    }
    selected = request.form.get('calculator') if request.method == 'POST' else request.args.get('scenario')
    if selected not in calculators:
        selected = 'recovery'
    title, description, calculate, fields, result_labels = calculators[selected]
    values = {field: request.form.get(field, '0') for field in fields}
    result = None
    if request.method == 'POST':
        try:
            result = calculate(**{field: parse_number(value, signed=field == 'monthly_return') for field, value in values.items()})
        except ValueError as exc:
            flash(str(exc), 'error')
    return render_template(
        'planning.html', selected=selected, title=title, description=description, fields=fields,
        values=values, result=result, result_labels=result_labels,
    )


@app.route('/favicon.ico')
def favicon_legacy():
    return app.send_static_file('infinance-icon.svg')

@app.route('/export/transactions.csv')
def export_transactions_csv():
    month = parse_month_or_none(request.args.get('month', ''))
    transactions = get_transactions_filtered(month)
    rows: list[list[Any]] = [[
        'ID',
        'Data',
        'Cliente',
        'Serviço',
        'Canal',
        'Status',
        'Bruto',
        'Imposto',
        'Líquido',
        'Nota Emitida',
        'Número Nota',
    ]]
    for item in transactions:
        rows.append([
            item['id'],
            item['date_received'],
            item['client_name'],
            item['service_name'],
            item['channel'],
            item['status'],
            item['calc']['gross'],
            item['calc']['total_tax'],
            item['calc']['net'],
            'Sim' if item['invoice_issued'] else 'Não',
            item['invoice_number'] or '',
        ])

    suffix = f'-{month}' if month else ''
    return csv_response(f'infinance-entradas{suffix}.csv', rows)


@app.route('/export/transactions.xlsx')
def export_transactions_xlsx():
    month = parse_month_or_none(request.args.get('month', ''))
    transactions = get_transactions_filtered(month)
    rows: list[list[Any]] = [[
        'ID',
        'Data',
        'Cliente',
        'Serviço',
        'Canal',
        'Status',
        'Bruto',
        'Imposto',
        'Líquido',
        'Nota Emitida',
        'Número Nota',
    ]]
    for item in transactions:
        rows.append([
            item['id'],
            item['date_received'],
            item['client_name'],
            item['service_name'],
            item['channel'],
            item['status'],
            item['calc']['gross'],
            item['calc']['total_tax'],
            item['calc']['net'],
            'Sim' if item['invoice_issued'] else 'Não',
            item['invoice_number'] or '',
        ])

    suffix = f'-{month}' if month else ''
    response = xlsx_response(f'infinance-entradas{suffix}.xlsx', [('Entradas', rows)])
    return response or redirect(url_for('transactions', month=month) if month else url_for('transactions'))


@app.route('/export/expenses.csv')
def export_expenses_csv():
    month = parse_month_or_none(request.args.get('month', ''))
    expenses_rows = get_expenses_filtered(month)
    rows: list[list[Any]] = [[
        'ID',
        'Data',
        'Descrição',
        'Categoria',
        'Valor',
        'Fixa',
        'Observações',
    ]]
    for expense in expenses_rows:
        rows.append([
            expense['id'],
            expense['date_incurred'],
            expense['description'],
            EXPENSE_CATEGORIES.get(expense['category'], expense['category']),
            expense['amount'],
            'Sim' if expense['is_fixed'] else 'Não',
            expense['notes'] or '',
        ])

    suffix = f'-{month}' if month else ''
    return csv_response(f'infinance-despesas{suffix}.csv', rows)


@app.route('/export/expenses.xlsx')
def export_expenses_xlsx():
    month = parse_month_or_none(request.args.get('month', ''))
    expenses_rows = get_expenses_filtered(month)
    rows: list[list[Any]] = [[
        'ID',
        'Data',
        'Descrição',
        'Categoria',
        'Valor',
        'Fixa',
        'Observações',
    ]]
    for expense in expenses_rows:
        rows.append([
            expense['id'],
            expense['date_incurred'],
            expense['description'],
            EXPENSE_CATEGORIES.get(expense['category'], expense['category']),
            expense['amount'],
            'Sim' if expense['is_fixed'] else 'Não',
            expense['notes'] or '',
        ])

    suffix = f'-{month}' if month else ''
    response = xlsx_response(f'infinance-despesas{suffix}.xlsx', [('Despesas', rows)])
    return response or redirect(url_for('expenses', month=month) if month else url_for('expenses'))


@app.route('/export/monthly.csv')
def export_monthly_csv():
    month = parse_month_or_default(request.args.get('month', ''))
    data = build_monthly_report_data(month)

    rows: list[list[Any]] = [
        ['Resumo Mensal', month],
        ['Receita Bruta', data['income_totals']['gross_total']],
        ['Impostos Estimados', data['income_totals']['total_tax_total']],
        ['Receita Líquida', data['income_totals']['net_total']],
        ['Despesas', data['expense_total']],
        ['Resultado Operacional', data['profit_after_expenses']],
        [],
        ['Entradas'],
        ['Data', 'Cliente', 'Serviço', 'Canal', 'Bruto', 'Imposto', 'Líquido'],
    ]

    for item in data['transactions']:
        rows.append([
            item['date_received'],
            item['client_name'],
            item['service_name'],
            item['channel'],
            item['calc']['gross'],
            item['calc']['total_tax'],
            item['calc']['net'],
        ])

    rows.append([])
    rows.append(['Despesas'])
    rows.append(['Data', 'Descrição', 'Categoria', 'Valor'])

    for expense in data['expenses']:
        rows.append([
            expense['date_incurred'],
            expense['description'],
            EXPENSE_CATEGORIES.get(expense['category'], expense['category']),
            expense['amount'],
        ])

    rows.extend([[], ['Caixa vinculado a contas'], *data['cash_flow']])
    return csv_response(f'infinance-relatorio-{month}.csv', rows)


@app.route('/export/monthly.xlsx')
def export_monthly_xlsx():
    month = parse_month_or_default(request.args.get('month', ''))
    data = build_monthly_report_data(month)

    summary_rows = [
        ['Indicador', 'Valor'],
        ['Mês', month],
        ['Receita Bruta', data['income_totals']['gross_total']],
        ['Impostos Estimados', data['income_totals']['total_tax_total']],
        ['Receita Líquida', data['income_totals']['net_total']],
        ['Despesas', data['expense_total']],
        ['Resultado Operacional', data['profit_after_expenses']],
    ]

    income_rows = [['Data', 'Cliente', 'Serviço', 'Canal', 'Bruto', 'Imposto', 'Líquido']]
    for item in data['transactions']:
        income_rows.append([
            item['date_received'],
            item['client_name'],
            item['service_name'],
            item['channel'],
            item['calc']['gross'],
            item['calc']['total_tax'],
            item['calc']['net'],
        ])

    expense_rows = [['Data', 'Descrição', 'Categoria', 'Valor']]
    for expense in data['expenses']:
        expense_rows.append([
            expense['date_incurred'],
            expense['description'],
            EXPENSE_CATEGORIES.get(expense['category'], expense['category']),
            expense['amount'],
        ])

    response = xlsx_response(
        f'infinance-relatorio-{month}.xlsx',
        [
            ('Resumo', summary_rows),
            ('Entradas', income_rows),
            ('Despesas', expense_rows),
            ('Caixa', [['Indicador', 'Valor'], *data['cash_flow']]),
        ],
    )
    return response or redirect(url_for('monthly_report', month=month))


def transactions_text_lines(month: str | None = None) -> list[str]:
    transactions = get_transactions_filtered(month)
    lines = [
        'INFINANCE - RELATÓRIO DE ENTRADAS',
        f'Gerado em: {datetime.now().strftime("%Y-%m-%d %H:%M:%S")}',
        f'Período: {month if month else "Todos"}',
        f'Total de registros: {len(transactions)}',
        '',
    ]
    for item in transactions:
        lines.append(
            f'[{item["id"]}] {item["date_received"]} | {item["client_name"]} | {item["service_name"]} | '
            f'Canal: {item["channel"]} | Bruto: {format_brl_plain(item["calc"]["gross"])} | '
            f'Imposto: {format_brl_plain(item["calc"]["total_tax"])} | Líquido: {format_brl_plain(item["calc"]["net"])}'
        )
    if not transactions:
        lines.append('Sem entradas para exportar.')
    return lines


def expenses_text_lines(month: str | None = None) -> list[str]:
    expenses_rows = get_expenses_filtered(month)
    lines = [
        'INFINANCE - RELATÓRIO DE DESPESAS',
        f'Gerado em: {datetime.now().strftime("%Y-%m-%d %H:%M:%S")}',
        f'Período: {month if month else "Todos"}',
        f'Total de registros: {len(expenses_rows)}',
        '',
    ]
    for item in expenses_rows:
        lines.append(
            f'[{item["id"]}] {item["date_incurred"]} | {item["description"]} | '
            f'Categoria: {EXPENSE_CATEGORIES.get(item["category"], item["category"])} | '
            f'Valor: {format_brl_plain(item["amount"])} | Fixa: {"Sim" if item["is_fixed"] else "Não"}'
        )
    if not expenses_rows:
        lines.append('Sem despesas para exportar.')
    return lines


def monthly_text_lines(month: str, report_data: dict[str, Any], company: sqlite3.Row) -> list[str]:
    lines = [
        'INFINANCE - RELATÓRIO MENSAL INTELIGENTE',
        f'Mês de referência: {month}',
        f'Empresa: {company["company_name"]}',
        f'Funcionários: {company["employees_count"]}',
        '',
        f'Receita bruta: {format_brl_plain(report_data["income_totals"]["gross_total"])}',
        f'Impostos estimados: {format_brl_plain(report_data["income_totals"]["total_tax_total"])}',
        f'Receita líquida: {format_brl_plain(report_data["income_totals"]["net_total"])}',
        f'Despesas: {format_brl_plain(report_data["expense_total"])}',
        f'Resultado operacional: {format_brl_plain(report_data["profit_after_expenses"])}',
        '',
        'INSIGHTS AUTOMÁTICOS:',
    ]
    for insight in report_data.get('insights', []):
        lines.append(f'- {insight}')

    lines.extend(['', 'ENTRADAS DO PERÍODO:'])
    if report_data['transactions']:
        for item in report_data['transactions']:
            lines.append(
                f'{item["date_received"]} | {item["client_name"]} | {item["service_name"]} | '
                f'Líquido: {format_brl_plain(item["calc"]["net"])}'
            )
    else:
        lines.append('Sem entradas no período.')

    lines.extend(['', 'DESPESAS DO PERÍODO:'])
    if report_data['expenses']:
        for item in report_data['expenses']:
            lines.append(
                f'{item["date_incurred"]} | {item["description"]} | '
                f'{EXPENSE_CATEGORIES.get(item["category"], item["category"])} | {format_brl_plain(item["amount"])}'
            )
    else:
        lines.append('Sem despesas no período.')

    lines.extend(['', 'CAIXA VINCULADO A CONTAS:'])
    lines.extend(f'{label}: {format_brl_plain(value)}' for label, value in report_data['cash_flow'])
    return lines


@app.route('/export/transactions.txt')
def export_transactions_txt():
    month = parse_month_or_none(request.args.get('month', ''))
    suffix = f'-{month}' if month else ''
    return txt_response(f'infinance-entradas{suffix}.txt', transactions_text_lines(month))


@app.route('/export/transactions.pdf')
def export_transactions_pdf():
    month = parse_month_or_none(request.args.get('month', ''))
    suffix = f'-{month}' if month else ''
    response = pdf_response(f'infinance-entradas{suffix}.pdf', transactions_text_lines(month))
    return response or redirect(url_for('transactions', month=month) if month else url_for('transactions'))


@app.route('/export/expenses.txt')
def export_expenses_txt():
    month = parse_month_or_none(request.args.get('month', ''))
    suffix = f'-{month}' if month else ''
    return txt_response(f'infinance-despesas{suffix}.txt', expenses_text_lines(month))


@app.route('/export/expenses.pdf')
def export_expenses_pdf():
    month = parse_month_or_none(request.args.get('month', ''))
    suffix = f'-{month}' if month else ''
    response = pdf_response(f'infinance-despesas{suffix}.pdf', expenses_text_lines(month))
    return response or redirect(url_for('expenses', month=month) if month else url_for('expenses'))


@app.route('/export/monthly.txt')
def export_monthly_txt():
    month = parse_month_or_default(request.args.get('month', ''))
    report_data = build_monthly_report_data(month)
    company = get_company_settings()
    lines = monthly_text_lines(month, report_data, company)
    return txt_response(f'infinance-relatorio-{month}.txt', lines)


@app.route('/export/monthly.pdf')
def export_monthly_pdf():
    month = parse_month_or_default(request.args.get('month', ''))
    report_data = build_monthly_report_data(month)
    company = get_company_settings()
    lines = monthly_text_lines(month, report_data, company)
    response = pdf_response(f'infinance-relatorio-{month}.pdf', lines)
    return response or redirect(url_for('monthly_report', month=month))


@app.template_filter('currency')
def currency(value: Any) -> str:
    try:
        number = value if isinstance(value, Decimal) else float(value)
    except (TypeError, ValueError):
        number = 0.0
    formatted = f'{number:,.2f}'
    return 'R$ ' + formatted.replace(',', 'X').replace('.', ',').replace('X', '.')


@app.template_filter('percent')
def percent(value: Any) -> str:
    try:
        number = float(value) * 100
    except (TypeError, ValueError):
        number = 0.0
    return f'{number:.2f}%'.replace('.', ',')


def bootstrap_database() -> None:
    if _BOOTSTRAP_ONCE.is_set():
        return

    with _BOOTSTRAP_LOCK:
        if _BOOTSTRAP_ONCE.is_set():
            return
        with app.app_context():
            with get_db():
                init_db()
        _BOOTSTRAP_ONCE.set()


def create_workspace(db, user_id, name, kind):
    identifier = uuid4().hex
    path = workspace_store.workspace_path(app.config['DATABASE'], identifier)
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    descriptor = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    os.close(descriptor)
    try:
        with closing(connect_db(path, existing=True)) as workspace_db, workspace_db:
            init_db(workspace_db, primary=False)
            workspace_db.execute('UPDATE company_settings SET company_name = ? WHERE id = 1', (name,))
        with db:
            db.execute(
                'INSERT INTO workspaces (id, name, kind, owner_id) VALUES (?, ?, ?, ?)',
                (identifier, name, kind, user_id),
            )
    except Exception:
        path.unlink(missing_ok=True)
        raise
    return identifier


def connect_workspace_db(workspace_id):
    path = workspace_store.workspace_path(app.config['DATABASE'], workspace_id)
    try:
        db = connect_db(path, existing=True)
    except sqlite3.OperationalError:
        abort(503, description='A base deste espaço está indisponível.')
    try:
        if db.execute('PRAGMA user_version').fetchone()[0] != SCHEMA_VERSION:
            with db:
                init_db(db, primary=False)
    except BaseException:
        db.close()
        raise
    return db


def open_finance_db(workspace_id):
    return closing(connect_workspace_db(workspace_id))


def account_balances(db, cutoff, *, workspace_id=None):
    workspace = g.get('active_workspace')
    if workspace_id is None and workspace:
        workspace_id = workspace['id']
    rows = [dict(row) for row in cash.balances(db, cutoff)]
    if workspace_id is not None:
        adjustments = workspace_store.transfer_adjustments(get_primary_db(), workspace_id, cutoff)
        for row in rows:
            row['balance_cents'] += adjustments.get(row['id'], 0)
    return rows


@app.url_value_preprocessor
def read_workspace_from_url(endpoint, values):
    if endpoint in WORKSPACE_ENDPOINTS and values:
        workspace_id = values.pop('workspace_id', None)
        if workspace_id and not re.fullmatch(r'[0-9a-f]{32}', workspace_id):
            abort(404)
        g.requested_workspace = workspace_id


@app.url_defaults
def add_workspace_to_links(endpoint, values):
    if endpoint in WORKSPACE_ENDPOINTS and g.get('active_workspace'):
        values.setdefault('workspace_id', g.active_workspace['id'])


workspace_store.register_routes(app, get_primary_db, get_current_user, create_workspace, open_finance_db, account_balances)
app.add_template_filter(reais, 'reais')
cash.register_routes(app, get_db, EXPENSE_CATEGORIES, parse_month_or_default, month_to_date_range, account_balances)
commitment_store.register_routes(app, get_db, EXPENSE_CATEGORIES, cash.accounts, account_balances)
recurrences.register_routes(app, get_db, EXPENSE_CATEGORIES)
cards.register_routes(app, get_db, EXPENSE_CATEGORIES, parse_month_or_default, month_to_date_range, cash.accounts)
statement_import.register_routes(app, get_db, cash.accounts)
assets.register_routes(app, get_db, account_balances)
investments.register_routes(app, get_db, cash.accounts)
agreements.register_routes(app, get_db, parse_month_or_default, month_to_date_range)
alerts.register_routes(app, get_db, get_current_user, EXPENSE_CATEGORIES, parse_month_or_default,
                       month_to_date_range, account_balances)
tax_register.register_routes(app, get_db, parse_month_or_none)
payroll.register_routes(app, parse_month_or_none)
crisis.register_routes(app, get_db)
search.register_routes(app, get_db)
for financial_rule in list(app.url_map.iter_rules()):
    if financial_rule.endpoint not in UNSCOPED_ENDPOINTS:
        WORKSPACE_ENDPOINTS.add(financial_rule.endpoint)
        app.add_url_rule(
            '/w/<workspace_id>' + financial_rule.rule,
            endpoint=financial_rule.endpoint,
            view_func=app.view_functions[financial_rule.endpoint],
            methods=financial_rule.methods,
        )


bootstrap_database()


def is_loopback_host(host: str) -> bool:
    clean_host = (host or '').strip().lower()
    return clean_host in {'127.0.0.1', 'localhost', '::1'}


def supports_ansi() -> bool:
    disabled = (os.getenv('NO_COLOR') or '').strip()
    if disabled:
        return False
    explicit_disable = (os.getenv('INFINANCE_NO_ANSI') or '').strip().lower()
    if explicit_disable in {'1', 'true', 'yes', 'on'}:
        return False
    term = (os.getenv('TERM') or '').strip().lower()
    if term == 'dumb':
        return False
    return bool(getattr(sys.stdout, 'isatty', lambda: False)())


def resolve_banner_style() -> str:
    requested = (os.getenv('INFINANCE_BANNER_STYLE') or 'neon').strip().lower()
    if requested in {'neon', 'metal'}:
        return requested
    return 'neon'


def print_startup_banner(host: str, port: int, mode_label: str, style: str = 'neon') -> None:
    title_lines = [
        '██╗███╗   ██╗███████╗██╗███╗   ██╗ █████╗ ███╗   ██╗ ██████╗███████╗',
        '██║████╗  ██║██╔════╝██║████╗  ██║██╔══██╗████╗  ██║██╔════╝██╔════╝',
        '██║██╔██╗ ██║█████╗  ██║██╔██╗ ██║███████║██╔██╗ ██║██║     █████╗  ',
        '██║██║╚██╗██║██╔══╝  ██║██║╚██╗██║██╔══██║██║╚██╗██║██║     ██╔══╝  ',
        '██║██║ ╚████║██║     ██║██║ ╚████║██║  ██║██║ ╚████║╚██████╗███████╗',
        '╚═╝╚═╝  ╚═══╝╚═╝     ╚═╝╚═╝  ╚═══╝╚═╝  ╚═╝╚═╝  ╚═══╝ ╚═════╝╚══════╝',
    ]
    style_name = style if style in {'neon', 'metal'} else 'neon'
    subtitle = (
        'Sistema Financeiro e Fiscal // Pixel Neon'
        if style_name == 'neon'
        else 'Sistema Financeiro e Fiscal // Retro Metal'
    )
    style_badge = f'Estilo: {style_name.upper()}'
    launch_url = f'http://{host}:{port}/'
    info_left = f'Modo: {mode_label}'
    info_right = f'URL: {launch_url}'
    width = max(
        len(max(title_lines, key=len)),
        len(subtitle) + 2,
        len(style_badge) + 2,
        len(info_left) + len(info_right) + 5,
    )
    width = max(width, 78)

    ansi = supports_ansi()
    c_reset = '\033[0m' if ansi else ''
    if style_name == 'metal':
        c_border = '\033[37m' if ansi else ''
        c_title = '\033[97m' if ansi else ''
        c_sub = '\033[37m' if ansi else ''
        c_meta = '\033[90m' if ansi else ''
        c_shadow = '\033[90m' if ansi else ''
        shadow_char = '▓'
    else:
        # Neon theme: white solid text with green contour/shadow.
        c_border = '\033[92m' if ansi else ''
        c_title = '\033[97m' if ansi else ''
        c_sub = '\033[92m' if ansi else ''
        c_meta = '\033[90m' if ansi else ''
        c_shadow = '\033[32m' if ansi else ''
        shadow_char = '░'

    def pad(text: str) -> str:
        return text + (' ' * (width - len(text)))

    print()
    print(f"{c_border}╔{'═' * (width + 2)}╗{c_reset}")
    for line in title_lines:
        print(f"{c_border}║{c_reset} {c_title}{pad(line)}{c_reset} {c_border}║{c_shadow}{shadow_char}{c_reset}")
    print(f"{c_border}║{c_reset} {c_sub}{pad(subtitle)}{c_reset} {c_border}║{c_shadow}{shadow_char}{c_reset}")
    print(f"{c_border}║{c_reset} {c_sub}{pad(style_badge)}{c_reset} {c_border}║{c_shadow}{shadow_char}{c_reset}")
    print(f"{c_border}║{c_reset} {c_meta}{pad(f'{info_left}   {info_right}')}{c_reset} {c_border}║{c_shadow}{shadow_char}{c_reset}")
    print(f"{c_border}╚{'═' * (width + 2)}╝{c_shadow}{shadow_char}{c_reset}")
    print(f"{c_shadow} {shadow_char * (width + 4)}{c_reset}")
    print()


if __name__ == '__main__':
    host = os.getenv('INFINANCE_HOST', '127.0.0.1')
    allow_remote_raw = os.getenv('INFINANCE_ALLOW_REMOTE', '0').strip().lower()
    allow_remote = allow_remote_raw in {'1', 'true', 'yes', 'on'}
    if not allow_remote and not is_loopback_host(host):
        print('[WARN] INFINANCE_HOST externo bloqueado por seguranca. Usando 127.0.0.1.')
        print('[WARN] Defina INFINANCE_ALLOW_REMOTE=1 para liberar acesso remoto conscientemente.')
        host = '127.0.0.1'
    if is_loopback_host(host):
        app.config.update(
            TRUSTED_HOSTS=['127.0.0.1', 'localhost', '[::1]'], SESSION_COOKIE_SECURE=False,
            ALLOW_LOCAL_SETUP=not allow_remote,
        )
    elif not app.config['SESSION_COOKIE_SECURE']:
        raise SystemExit('Para acesso remoto, use HTTPS em um proxy reverso e cookies Secure.')

    debug_raw = os.getenv('INFINANCE_DEBUG', '0').strip().lower()
    debug_requested = debug_raw in {'1', 'true', 'yes', 'on'}
    if debug_requested:
        print('[WARN] INFINANCE_DEBUG solicitado, mas o modo debug foi desabilitado por seguranca.')

    try:
        port = int(os.getenv('INFINANCE_PORT', os.getenv('PORT', '5000')))
    except ValueError:
        port = 5000

    try:
        waitress_threads = int((os.getenv('INFINANCE_WAITRESS_THREADS') or '8').strip())
    except ValueError:
        waitress_threads = 8
    waitress_threads = max(waitress_threads, 4)
    if create_waitress_server is not None:
        # Reduz ruído no terminal (ex.: "Task queue depth is 1") sem afetar logs de erro.
        logging.getLogger('waitress.queue').setLevel(logging.ERROR)
        server = create_waitress_server(app, host=host, port=port, threads=waitress_threads)
        bound_port = int(server.effective_port)
        display_host = '[::1]' if host == '::1' else host
        print_startup_banner(display_host, bound_port, 'PRODUÇÃO (Waitress)', resolve_banner_style())
        if is_loopback_host(host) and os.getenv('INFINANCE_OPEN_BROWSER') == '1':
            threading.Thread(
                target=webbrowser.open, args=(f'http://{display_host}:{bound_port}/',), daemon=True,
            ).start()
        with email_reminder_worker():
            server.run()
    else:
        print('[WARN] Waitress não encontrada. Usando servidor de desenvolvimento do Flask.')
        with email_reminder_worker():
            app.run(host=host, port=port, debug=False)


