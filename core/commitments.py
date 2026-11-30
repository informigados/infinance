from calendar import monthrange
from collections import defaultdict
from datetime import date, timedelta
from uuid import uuid4

from flask import abort, flash, redirect, render_template, request, url_for

from core.cash import assigned_account, dated_value, request_key
from core.money import reais, to_cents


KINDS = {'payable': 'A pagar', 'receivable': 'A receber'}
NATURES = {'operational': 'Operacional', 'principal': 'Principal de empréstimo'}


def install_schema(db):
    db.execute('''
        CREATE TABLE IF NOT EXISTS commitments (
            id INTEGER PRIMARY KEY,
            label TEXT NOT NULL,
            kind TEXT NOT NULL CHECK (kind IN ('payable', 'receivable')),
            nature TEXT NOT NULL CHECK (nature IN ('operational', 'principal')),
            category TEXT NOT NULL,
            competence TEXT NOT NULL,
            due_on TEXT NOT NULL,
            amount_cents INTEGER NOT NULL CHECK (typeof(amount_cents) = 'integer' AND amount_cents > 0),
            series_key TEXT NOT NULL,
            installment INTEGER NOT NULL,
            installments INTEGER NOT NULL,
            card_purchase_id INTEGER REFERENCES card_purchases(id),
            UNIQUE (series_key, installment)
        )
    ''')
    db.execute('CREATE INDEX IF NOT EXISTS idx_commitments_due ON commitments(due_on, id)')
    db.execute('''
        CREATE TABLE IF NOT EXISTS commitment_cancellations (
            commitment_id INTEGER PRIMARY KEY REFERENCES commitments(id),
            canceled_on TEXT NOT NULL,
            reason TEXT NOT NULL
        )
    ''')
    db.execute('''
        CREATE TABLE IF NOT EXISTS commitment_payments (
            id INTEGER PRIMARY KEY,
            commitment_id INTEGER NOT NULL REFERENCES commitments(id),
            cash_account_id INTEGER NOT NULL REFERENCES cash_accounts(id),
            paid_on TEXT NOT NULL,
            amount_cents INTEGER NOT NULL CHECK (typeof(amount_cents) = 'integer' AND amount_cents > 0),
            request_key TEXT NOT NULL UNIQUE,
            reversed_on TEXT CHECK (reversed_on IS NULL OR reversed_on >= paid_on)
        )
    ''')
    db.execute('CREATE INDEX IF NOT EXISTS idx_commitment_payments ON commitment_payments(commitment_id)')
    db.execute('CREATE INDEX IF NOT EXISTS idx_commitment_payment_cash ON commitment_payments(cash_account_id, paid_on)')


def plus_months(anchor, months):
    year_offset, zero_based_month = divmod(anchor.month - 1 + months, 12)
    year = anchor.year + year_offset
    month = zero_based_month + 1
    return date(year, month, min(anchor.day, monthrange(year, month)[1]))


def create_series(db, categories):
    kind = request.form.get('kind')
    nature = request.form.get('nature')
    category = request.form.get('category', 'outros')
    label = request.form.get('label', '').strip()
    count = request.form.get('installments', type=int)
    cents = to_cents(request.form.get('amount', ''))
    if (
        kind not in KINDS or nature not in NATURES or category not in categories
        or not 1 <= len(label) <= 120 or count not in range(1, 37) or cents <= 0
    ):
        raise ValueError('Informe a descrição, os valores e a quantidade de vencimentos.')
    competence = date.fromisoformat(dated_value('competence'))
    due_on = date.fromisoformat(dated_value('due_on'))
    key = request_key()
    db.execute('BEGIN IMMEDIATE')
    if db.execute('SELECT 1 FROM commitments WHERE series_key = ?', (key,)).fetchone():
        return
    try:
        dates = [(plus_months(competence, i).isoformat(), plus_months(due_on, i).isoformat()) for i in range(count)]
    except ValueError:
        raise ValueError('O último vencimento está fora da faixa de datas.') from None
    db.executemany('''
        INSERT INTO commitments (label, kind, nature, category, competence, due_on, amount_cents,
                                 series_key, installment, installments)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT (series_key, installment) DO NOTHING
    ''', (
        (label, kind, nature, category, occurred, due, cents, key, index, count)
        for index, (occurred, due) in enumerate(dates, start=1)
    ))


def payment_record(db, commitment_id):
    paid_on = dated_value('paid_on', latest=date.today())
    account_id = assigned_account(db, request.form.get('cash_account_id'), paid_on)
    cents = to_cents(request.form.get('amount', ''))
    key = request_key()
    if not account_id or cents <= 0:
        raise ValueError('Selecione a conta e informe um valor positivo.')
    db.execute('BEGIN IMMEDIATE')
    existing = db.execute(
        'SELECT commitment_id, cash_account_id, amount_cents, paid_on FROM commitment_payments WHERE request_key = ?',
        (key,),
    ).fetchone()
    if existing is not None:
        if tuple(existing) != (commitment_id, account_id, cents, paid_on):
            raise ValueError('Reabra o compromisso para registrar outro pagamento.')
        return
    pending = db.execute('''
        SELECT c.amount_cents - COALESCE(SUM(p.amount_cents), 0) AS remaining_cents
        FROM commitments c LEFT JOIN commitment_payments p ON p.commitment_id = c.id AND p.reversed_on IS NULL
        WHERE c.id = ? AND NOT EXISTS (
            SELECT 1 FROM card_purchases WHERE id = c.card_purchase_id AND voided_on IS NOT NULL
        ) AND NOT EXISTS (
            SELECT 1 FROM commitment_cancellations WHERE commitment_id = c.id
        ) GROUP BY c.id
    ''', (commitment_id,)).fetchone()
    if pending is None:
        abort(404)
    if cents > pending['remaining_cents']:
        raise ValueError('O pagamento excede o valor em aberto.')
    db.execute('''
        INSERT INTO commitment_payments (commitment_id, cash_account_id, amount_cents, paid_on, request_key)
        VALUES (?, ?, ?, ?, ?)
    ''', (commitment_id, account_id, cents, paid_on, key))


def rows_for(db, *, pending_only=False):
    return db.execute('''
        SELECT c.*, c.amount_cents - COALESCE(p.paid, 0) AS remaining_cents,
               purchase.voided_on, canceled.canceled_on
        FROM commitments c LEFT JOIN (
            SELECT commitment_id, SUM(amount_cents) AS paid FROM commitment_payments
            WHERE reversed_on IS NULL GROUP BY commitment_id
        ) p ON p.commitment_id = c.id
        LEFT JOIN card_purchases purchase ON purchase.id = c.card_purchase_id
        LEFT JOIN commitment_cancellations canceled ON canceled.commitment_id = c.id
    ''' + (' WHERE purchase.voided_on IS NULL AND canceled.canceled_on IS NULL AND c.amount_cents > COALESCE(p.paid, 0)' if pending_only else '') + '''
        ORDER BY c.due_on, c.id
    ''').fetchall()


def forecast_cents(items, start, opening, period):
    buckets = defaultdict(int)
    for item in items:
        due = max(date.fromisoformat(item['due_on']), start)
        if period == 'weeks':
            offset = (due - start).days // 7
        else:
            offset = (due.year - start.year) * 12 + due.month - start.month
        buckets[offset] += item['remaining_cents'] if item['kind'] == 'receivable' else -item['remaining_cents']
    results = []
    for index in range(13 if period == 'weeks' else 12):
        since = start + timedelta(weeks=index) if period == 'weeks' else plus_months(start.replace(day=1), index)
        opening += buckets[index]
        results.append((since.isoformat() if period == 'weeks' else since.isoformat()[:7], buckets[index], opening))
    return results


def forecast(items, start, opening, period):
    return [(period, reais(net), reais(balance)) for period, net, balance in forecast_cents(items, start, opening, period)]


def register_routes(app, get_db, categories, accounts, account_balances):
    @app.route('/compromissos', methods=['GET', 'POST'])
    def commitments():
        db = get_db()
        today = date.today()
        if request.method == 'POST':
            try:
                with db:
                    create_series(db, categories)
                flash('Compromisso registrado.', 'success')
            except ValueError as exc:
                flash(str(exc), 'error')
            return redirect(url_for('commitments'))
        pending = rows_for(db, pending_only=True)
        show_all = request.args.get('status') == 'all'
        opening = sum(row['balance_cents'] for row in account_balances(db, today.isoformat()))
        period = 'months' if request.args.get('period') == 'months' else 'weeks'
        return render_template(
            'commitments.html', items=rows_for(db) if show_all else pending, kinds=KINDS, natures=NATURES, categories=categories,
            projection=forecast(pending, today, opening, period), period=period,
            today=today.isoformat(), request_id=uuid4().hex, opening=reais(opening), show_all=show_all,
        )

    @app.route('/compromissos/<int:commitment_id>', methods=['GET', 'POST'])
    def commitment_detail(commitment_id):
        if not 1 <= commitment_id <= 2**63 - 1:
            abort(404)
        db = get_db()
        if request.method == 'POST':
            try:
                with db:
                    payment_record(db, commitment_id)
                flash('Liquidação registrada.', 'success')
            except ValueError as exc:
                flash(str(exc), 'error')
            return redirect(url_for('commitment_detail', commitment_id=commitment_id))
        item = db.execute('''
            SELECT c.*, p.voided_on, x.canceled_on FROM commitments c
            LEFT JOIN card_purchases p ON p.id = c.card_purchase_id
            LEFT JOIN commitment_cancellations x ON x.commitment_id = c.id
            WHERE c.id = ?
        ''', (commitment_id,)).fetchone()
        if item is None:
            abort(404)
        payments = db.execute('''
            SELECT p.*, a.name AS account FROM commitment_payments p JOIN cash_accounts a ON a.id = p.cash_account_id
            WHERE p.commitment_id = ? ORDER BY p.paid_on, p.id
        ''', (commitment_id,)).fetchall()
        remaining = 0 if item['voided_on'] or item['canceled_on'] else item['amount_cents'] - sum(
            row['amount_cents'] for row in payments if row['reversed_on'] is None
        )
        return render_template(
            'commitment_detail.html', item=item, payments=payments, remaining=remaining,
            accounts=accounts(db), today=date.today().isoformat(), request_id=uuid4().hex,
        )

    @app.post('/compromissos/<int:commitment_id>/pagamentos/<int:payment_id>/estornar')
    def reverse_commitment_payment(commitment_id, payment_id):
        if not (1 <= commitment_id <= 2**63 - 1 and 1 <= payment_id <= 2**63 - 1):
            abort(404)
        db = get_db()
        with db:
            result = db.execute('''
                UPDATE commitment_payments SET reversed_on = max(paid_on, ?)
                WHERE commitment_id = ? AND id = ? AND reversed_on IS NULL
            ''', (date.today().isoformat(), commitment_id, payment_id))
        if result.rowcount:
            flash('Liquidação estornada.', 'success')
        return redirect(url_for('commitment_detail', commitment_id=commitment_id))
