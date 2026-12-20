from datetime import date, timedelta
from decimal import Decimal, ROUND_HALF_UP
from uuid import UUID, uuid4

from flask import abort, flash, redirect, render_template, request, url_for

from core.money import reais, to_cents


ACCOUNT_KINDS = {'bank': 'Conta bancária', 'wallet': 'Dinheiro', 'reserve': 'Reserva'}


def install_schema(db):
    db.execute('''
        CREATE TABLE IF NOT EXISTS cash_accounts (
            id INTEGER PRIMARY KEY,
            name TEXT NOT NULL COLLATE NOCASE UNIQUE,
            kind TEXT NOT NULL CHECK (kind IN ('bank', 'wallet', 'reserve')),
            opening_cents INTEGER NOT NULL CHECK (typeof(opening_cents) = 'integer'),
            opened_on TEXT NOT NULL
        )
    ''')
    db.execute('''
        CREATE TABLE IF NOT EXISTS cash_transfers (
            id INTEGER PRIMARY KEY,
            source_id INTEGER NOT NULL REFERENCES cash_accounts(id),
            destination_id INTEGER NOT NULL REFERENCES cash_accounts(id),
            amount_cents INTEGER NOT NULL CHECK (typeof(amount_cents) = 'integer' AND amount_cents > 0),
            occurred_on TEXT NOT NULL,
            memo TEXT NOT NULL,
            request_id TEXT NOT NULL UNIQUE,
            reverses_id INTEGER UNIQUE REFERENCES cash_transfers(id),
            CHECK (source_id <> destination_id)
        )
    ''')
    db.execute('CREATE INDEX IF NOT EXISTS idx_transfer_source ON cash_transfers(source_id, occurred_on)')
    db.execute('CREATE INDEX IF NOT EXISTS idx_transfer_destination ON cash_transfers(destination_id, occurred_on)')
    db.execute('''
        CREATE TABLE IF NOT EXISTS expense_budgets (
            month TEXT NOT NULL,
            category TEXT NOT NULL,
            limit_cents INTEGER NOT NULL CHECK (typeof(limit_cents) = 'integer' AND limit_cents >= 0),
            PRIMARY KEY (month, category)
        )
    ''')


def accounts(db):
    return db.execute('SELECT * FROM cash_accounts ORDER BY name, id').fetchall()


def assigned_account(db, raw, event_date):
    if not raw:
        return None
    if not raw.isascii() or not raw.isdigit() or len(raw) > 18:
        raise ValueError('Selecione uma conta válida.')
    account = db.execute('SELECT id, opened_on FROM cash_accounts WHERE id = ?', (int(raw),)).fetchone()
    if account is None or event_date < account['opened_on']:
        raise ValueError('Selecione uma conta aberta na data informada.')
    return account['id']


def dated_value(field, *, latest=None):
    raw = request.form.get(field, '')
    try:
        value = date.fromisoformat(raw)
    except ValueError:
        raise ValueError('Informe uma data válida.') from None
    if value.isoformat() != raw or (latest is not None and value > latest):
        raise ValueError('Informe uma data válida para a operação.')
    return value.isoformat()


def balances(db, cutoff):
    return db.execute('''
        WITH changes AS (
            SELECT cash_account_id AS account_id, amount_cents AS cents
            FROM transactions WHERE status = 'recebido' AND cash_account_id IS NOT NULL AND date_received <= ?
            UNION ALL
            SELECT cash_account_id, -amount_cents FROM expenses
            WHERE cash_account_id IS NOT NULL AND date_incurred <= ?
            UNION ALL
            SELECT source_id, -amount_cents FROM cash_transfers WHERE occurred_on <= ?
            UNION ALL
            SELECT destination_id, amount_cents FROM cash_transfers WHERE occurred_on <= ?
            UNION ALL
            SELECT p.cash_account_id, CASE c.kind WHEN 'receivable' THEN p.amount_cents ELSE -p.amount_cents END
            FROM commitment_payments p JOIN commitments c ON c.id = p.commitment_id
            WHERE p.paid_on <= ? AND (p.reversed_on IS NULL OR p.reversed_on > ?)
            UNION ALL
            SELECT account_id, CASE kind WHEN 'withdraw' THEN amount_cents ELSE -amount_cents END - fees_cents - taxes_cents
            FROM portfolio_movements WHERE occurred_on <= ?
        ), totals AS (SELECT account_id, SUM(cents) AS cents FROM changes GROUP BY account_id)
        SELECT a.*, a.opening_cents + COALESCE(t.cents, 0) AS balance_cents
        FROM cash_accounts a LEFT JOIN totals t ON t.account_id = a.id
        WHERE a.opened_on <= ? ORDER BY a.name, a.id
    ''', (cutoff,) * 8).fetchall()


def month_flow(db, start, end, cutoff):
    totals = db.execute('''
        WITH posted AS (
            SELECT 'receivable' AS kind, 'operational' AS nature, date_received AS posted_on, amount_cents AS cents
            FROM transactions WHERE status = 'recebido' AND cash_account_id IS NOT NULL
            UNION ALL
            SELECT 'payable', 'operational', date_incurred, amount_cents
            FROM expenses WHERE cash_account_id IS NOT NULL
            UNION ALL
            SELECT c.kind, c.nature, p.paid_on, p.amount_cents
            FROM commitment_payments p JOIN commitments c ON c.id = p.commitment_id
            UNION ALL
            SELECT c.kind, c.nature, p.reversed_on, -p.amount_cents
            FROM commitment_payments p JOIN commitments c ON c.id = p.commitment_id WHERE p.reversed_on IS NOT NULL
        )
        SELECT
            COALESCE(SUM(CASE WHEN kind='receivable' AND nature='operational' THEN cents ELSE 0 END), 0) AS received,
            COALESCE(SUM(CASE WHEN kind='payable' AND nature='operational' THEN cents ELSE 0 END), 0) AS paid,
            COALESCE(SUM(CASE WHEN kind='receivable' AND nature='principal' THEN cents ELSE 0 END), 0) AS loan_received,
            COALESCE(SUM(CASE WHEN kind='payable' AND nature='principal' THEN cents ELSE 0 END), 0) AS loan_paid
        FROM posted WHERE posted_on >= ? AND posted_on < ? AND posted_on <= ?
    ''', (start, end, cutoff)).fetchone()
    return [
        ('Recebimentos operacionais', reais(totals['received'])),
        ('Pagamentos operacionais', reais(totals['paid'])),
        ('Caixa operacional líquido', reais(totals['received'] - totals['paid'])),
        ('Principal de empréstimos recebido', reais(totals['loan_received'])),
        ('Amortização de principal', reais(totals['loan_paid'])),
    ]


def category_spending(db, start, end):
    return dict(db.execute('''
        WITH posted AS (
            SELECT category, amount_cents FROM expenses WHERE date_incurred >= ? AND date_incurred < ?
            UNION ALL
            SELECT c.category, p.amount_cents FROM commitments c
            JOIN commitment_payments p ON p.commitment_id = c.id
            WHERE c.kind = 'payable' AND c.nature = 'operational' AND p.paid_on >= ? AND p.paid_on < ?
            UNION ALL
            SELECT c.category, -p.amount_cents FROM commitments c
            JOIN commitment_payments p ON p.commitment_id = c.id
            WHERE c.kind = 'payable' AND c.nature = 'operational' AND p.reversed_on >= ? AND p.reversed_on < ?
        )
        SELECT category, SUM(amount_cents) FROM posted GROUP BY category
    ''', (start, end) * 3))


def budget_history(db, month, current_month, month_range):
    first = date.fromisoformat(min(month, current_month) + '-01')
    periods = {}
    for _ in range(3):
        if first == date.min:
            break
        previous = first - timedelta(days=1)
        key = previous.isoformat()[:7]
        periods[key] = category_spending(db, *month_range(key))
        first = previous.replace(day=1)
    return periods


def request_key():
    request_id = request.form.get('request_id', '')
    try:
        if UUID(request_id).hex != request_id:
            raise ValueError
    except ValueError:
        raise ValueError('Reabra a página antes de registrar a operação.') from None
    return request_id


def transfer(db):
    today = date.today()
    occurred_on = dated_value('occurred_on', latest=today)
    source = assigned_account(db, request.form.get('source_id'), occurred_on)
    destination = assigned_account(db, request.form.get('destination_id'), occurred_on)
    amount = to_cents(request.form.get('amount', ''))
    request_id = request_key()
    if not source or not destination or source == destination or amount <= 0:
        raise ValueError('Selecione duas contas diferentes e informe um valor positivo.')
    db.execute('''
        INSERT INTO cash_transfers (source_id, destination_id, amount_cents, occurred_on, memo, request_id)
        VALUES (?, ?, ?, ?, ?, ?) ON CONFLICT (request_id) DO NOTHING
    ''', (source, destination, amount, occurred_on, request.form.get('memo', '').strip()[:160], request_id))


def register_routes(app, get_db, categories, parse_month, month_range, account_balances):
    @app.route('/contas', methods=['GET', 'POST'])
    def cash_accounts():
        db = get_db()
        today = date.today()
        if request.method == 'POST':
            try:
                with db:
                    action = request.form.get('action')
                    if action == 'transfer':
                        transfer(db)
                    elif action == 'account':
                        name = request.form.get('name', '').strip()
                        kind = request.form.get('kind')
                        if not name or len(name) > 80 or kind not in ACCOUNT_KINDS:
                            raise ValueError('Informe um nome e um tipo de conta.')
                        if db.execute('SELECT 1 FROM cash_accounts WHERE name = ?', (name,)).fetchone():
                            raise ValueError('Já existe uma conta com esse nome.')
                        db.execute('''
                            INSERT INTO cash_accounts (name, kind, opening_cents, opened_on)
                            VALUES (?, ?, ?, ?) ON CONFLICT (name) DO NOTHING
                        ''', (name, kind, to_cents(request.form.get('opening', '0'), signed=True),
                              dated_value('opened_on', latest=today)))
                    else:
                        abort(400)
                flash('Registro salvo.', 'success')
            except ValueError as exc:
                flash(str(exc), 'error')
            return redirect(url_for('cash_accounts'))
        rows = account_balances(db, today.isoformat())
        transfers = db.execute('''
            SELECT t.*, a.name AS origin, b.name AS destination,
                   EXISTS (SELECT 1 FROM cash_transfers r WHERE r.reverses_id = t.id) AS reversed
            FROM cash_transfers t JOIN cash_accounts a ON a.id = t.source_id
            JOIN cash_accounts b ON b.id = t.destination_id
            ORDER BY t.occurred_on DESC, t.id DESC LIMIT 100
        ''').fetchall()
        return render_template(
            'cash_accounts.html', accounts=rows, kinds=ACCOUNT_KINDS, transfers=transfers,
            today=today.isoformat(), request_id=uuid4().hex,
            balance=reais(sum(row['balance_cents'] for row in rows)),
        )

    @app.post('/contas/transferencias/<int:transfer_id>/estornar')
    def reverse_transfer(transfer_id):
        if not 1 <= transfer_id <= 2**63 - 1:
            abort(404)
        db = get_db()
        with db:
            result = db.execute('''
                INSERT INTO cash_transfers
                    (source_id, destination_id, amount_cents, occurred_on, memo, request_id, reverses_id)
                SELECT destination_id, source_id, amount_cents, max(occurred_on, ?), 'Estorno', ?, id
                FROM cash_transfers WHERE id = ? AND reverses_id IS NULL
                ON CONFLICT (reverses_id) DO NOTHING
            ''', (date.today().isoformat(), uuid4().hex, transfer_id))
        if result.rowcount:
            flash('Estorno registrado.', 'success')
        else:
            flash('Transferência indisponível para estorno.', 'error')
        return redirect(url_for('cash_accounts'))

    @app.route('/orcamento', methods=['GET', 'POST'])
    def expense_budget():
        db = get_db()
        month = parse_month(request.values.get('month', ''))
        if request.method == 'POST':
            category = request.form.get('category')
            try:
                if category not in categories:
                    raise ValueError('Selecione uma categoria.')
                limit = to_cents(request.form.get('limit', ''))
                with db:
                    db.execute('''
                        INSERT INTO expense_budgets (month, category, limit_cents) VALUES (?, ?, ?)
                        ON CONFLICT (month, category) DO UPDATE SET limit_cents = excluded.limit_cents
                    ''', (month, category, limit))
                flash('Orçamento atualizado.', 'success')
            except ValueError as exc:
                flash(str(exc), 'error')
            return redirect(url_for('expense_budget', month=month))
        start, end = month_range(month)
        actual = category_spending(db, start, end)
        plans = dict(db.execute('SELECT category, limit_cents FROM expense_budgets WHERE month = ?', (month,)))
        current_month = date.today().isoformat()[:7]
        history = budget_history(db, month, current_month, month_range)
        averages = {}
        for category in categories:
            recorded = [spending[category] for spending in history.values() if category in spending]
            if recorded:
                average = (Decimal(sum(recorded)) / len(recorded)).to_integral_value(rounding=ROUND_HALF_UP)
                averages[category] = (int(average), len(recorded))
        return render_template(
            'expense_budget.html', month=month, categories=categories, actual=actual, plans=plans,
            history_months=sorted(history), averages=averages, current_month=current_month,
            over_limit=sum(actual.get(category, 0) > limit for category, limit in plans.items()),
        )
