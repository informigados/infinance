from calendar import monthrange
from collections import defaultdict
from datetime import date
from uuid import uuid4

from flask import abort, flash, redirect, render_template, request, url_for

from core.cash import assigned_account, dated_value, request_key
from core.commitments import plus_months
from core.money import to_cents


def install_schema(db):
    db.execute('''
        CREATE TABLE IF NOT EXISTS credit_cards (
            id INTEGER PRIMARY KEY,
            name TEXT NOT NULL UNIQUE COLLATE NOCASE,
            closing_day INTEGER NOT NULL CHECK (closing_day BETWEEN 1 AND 31),
            due_day INTEGER NOT NULL CHECK (due_day BETWEEN 1 AND 31)
        )
    ''')
    db.execute('''
        CREATE TABLE IF NOT EXISTS card_purchases (
            id INTEGER PRIMARY KEY,
            card_id INTEGER NOT NULL REFERENCES credit_cards(id),
            label TEXT NOT NULL,
            purchased_on TEXT NOT NULL,
            request_key TEXT NOT NULL UNIQUE,
            voided_on TEXT
        )
    ''')
    db.execute('''
        CREATE TABLE IF NOT EXISTS card_invoice_payments (
            request_key TEXT PRIMARY KEY,
            card_id INTEGER NOT NULL REFERENCES credit_cards(id),
            month TEXT NOT NULL,
            paid_on TEXT NOT NULL,
            cash_account_id INTEGER NOT NULL REFERENCES cash_accounts(id),
            amount_cents INTEGER NOT NULL CHECK (amount_cents > 0)
        )
    ''')


def first_invoice_month(purchased, closing_day, due_day):
    closing = date(purchased.year, purchased.month, min(closing_day, monthrange(purchased.year, purchased.month)[1]))
    month_start = closing.replace(day=1)
    return plus_months(month_start, int(purchased > closing) + int(due_day <= closing_day))


def add_card(db):
    name = request.form.get('name', '').strip()
    closing = request.form.get('closing_day', type=int)
    due = request.form.get('due_day', type=int)
    if not 1 <= len(name) <= 80 or closing not in range(1, 32) or due not in range(1, 32):
        raise ValueError('Informe o nome e dias de fechamento e vencimento válidos.')
    cursor = db.execute(
        'INSERT INTO credit_cards (name, closing_day, due_day) VALUES (?, ?, ?) ON CONFLICT (name) DO NOTHING',
        (name, closing, due),
    )
    if not cursor.rowcount:
        raise ValueError('Já existe um cartão com este nome.')


def register_purchase(db, card_id, categories):
    card = db.execute('SELECT * FROM credit_cards WHERE id = ?', (card_id,)).fetchone()
    if card is None:
        abort(404)
    label = request.form.get('label', '').strip()
    category = request.form.get('category', '')
    installments = request.form.get('installments', type=int)
    cents = to_cents(request.form.get('amount', ''))
    purchased = date.fromisoformat(dated_value('purchased_on', latest=date.today()))
    key = request_key()
    if not 1 <= len(label) <= 120 or category not in categories or installments not in range(1, 37) or cents < installments:
        raise ValueError('Informe descrição, categoria, quantidade de parcelas e valor válido.')
    cursor = db.execute('''
        INSERT INTO card_purchases (card_id, label, purchased_on, request_key)
        VALUES (?, ?, ?, ?) ON CONFLICT (request_key) DO NOTHING
    ''', (card_id, label, purchased.isoformat(), key))
    if not cursor.rowcount:
        return
    portion, excess = divmod(cents, installments)
    invoice_month = first_invoice_month(purchased, card['closing_day'], card['due_day'])
    rows = []
    for offset in range(installments):
        period = plus_months(invoice_month, offset)
        due_on = period.replace(day=min(card['due_day'], monthrange(period.year, period.month)[1]))
        rows.append((label, category, purchased.isoformat(), due_on.isoformat(), portion + int(offset < excess),
                     f'card:{key}', offset + 1, installments, cursor.lastrowid))
    db.executemany('''
        INSERT INTO commitments (label, kind, nature, category, competence, due_on, amount_cents,
            series_key, installment, installments, card_purchase_id)
        VALUES (?, 'payable', 'operational', ?, ?, ?, ?, ?, ?, ?, ?)
    ''', rows)


def invoice_rows(db, card_id, start, end):
    return db.execute('''
        SELECT c.*, c.amount_cents - COALESCE(SUM(p.amount_cents), 0) AS remaining
        FROM commitments c JOIN card_purchases purchases ON purchases.id = c.card_purchase_id
        LEFT JOIN commitment_payments p ON p.commitment_id = c.id AND p.reversed_on IS NULL
        WHERE purchases.card_id = ? AND purchases.voided_on IS NULL AND c.due_on >= ? AND c.due_on < ?
        GROUP BY c.id ORDER BY c.due_on, c.id
    ''', (card_id, start, end)).fetchall()


def pay_invoice(db, card_id, month, start, end):
    paid_on = dated_value('paid_on', latest=date.today())
    account = assigned_account(db, request.form.get('cash_account_id'), paid_on)
    cents = to_cents(request.form.get('amount', ''))
    key = request_key()
    if not account or cents <= 0:
        raise ValueError('Selecione a conta e informe um valor positivo.')
    db.execute('BEGIN IMMEDIATE')
    if db.execute('SELECT 1 FROM card_invoice_payments WHERE request_key = ?', (key,)).fetchone():
        return
    invoice = invoice_rows(db, card_id, start, end)
    if cents > sum(row['remaining'] for row in invoice):
        raise ValueError('O pagamento excede o valor em aberto na fatura.')
    db.execute('''
        INSERT INTO card_invoice_payments (request_key, card_id, month, paid_on, cash_account_id, amount_cents)
        VALUES (?, ?, ?, ?, ?, ?)
    ''', (key, card_id, month, paid_on, account, cents))
    for row in invoice:
        allocation = min(cents, row['remaining'])
        if allocation > 0:
            db.execute('''
                INSERT INTO commitment_payments (commitment_id, cash_account_id, paid_on, amount_cents, request_key)
                VALUES (?, ?, ?, ?, ?)
            ''', (row['id'], account, paid_on, allocation, f'{key}:{row["id"]}'))
            cents -= allocation


def register_routes(app, get_db, categories, parse_month, month_range, accounts):
    @app.route('/cartoes', methods=['GET', 'POST'])
    def credit_cards():
        db = get_db()
        if request.method == 'POST':
            try:
                with db:
                    add_card(db)
                flash('Cartão cadastrado.', 'success')
            except ValueError as exc:
                flash(str(exc), 'error')
            return redirect(url_for('credit_cards'))
        return render_template('credit_cards.html', cards=db.execute('SELECT * FROM credit_cards ORDER BY name').fetchall())

    @app.route('/cartoes/<int:card_id>', methods=['GET', 'POST'])
    def card_invoice(card_id):
        if not 1 <= card_id <= 2**63 - 1:
            abort(404)
        db = get_db()
        card = db.execute('SELECT * FROM credit_cards WHERE id = ?', (card_id,)).fetchone()
        if card is None:
            abort(404)
        month = parse_month(request.values.get('month', ''))
        start, end = month_range(month)
        if request.method == 'POST':
            try:
                with db:
                    action = request.form.get('action')
                    if action == 'purchase':
                        register_purchase(db, card_id, categories)
                    elif action == 'payment':
                        pay_invoice(db, card_id, month, start, end)
                    else:
                        abort(400)
                flash('Registro salvo.', 'success')
            except ValueError as exc:
                flash(str(exc), 'error')
            return redirect(url_for('card_invoice', card_id=card_id, month=month))
        rows = invoice_rows(db, card_id, start, end)
        return render_template(
            'card_invoice.html', card=card, month=month, entries=rows,
            accounts=accounts(db), categories=categories, today=date.today().isoformat(),
            balance=sum(row['remaining'] for row in rows), purchase_key=uuid4().hex, payment_key=uuid4().hex,
        )

    @app.post('/cartoes/<int:card_id>/compras/<int:purchase_id>/cancelar')
    def void_card_purchase(card_id, purchase_id):
        if not (1 <= card_id <= 2**63 - 1 and 1 <= purchase_id <= 2**63 - 1):
            abort(404)
        db = get_db()
        with db:
            result = db.execute('''
                UPDATE card_purchases SET voided_on = ?
                WHERE card_id = ? AND id = ? AND voided_on IS NULL AND NOT EXISTS (
                    SELECT 1 FROM commitments c JOIN commitment_payments p ON p.commitment_id = c.id
                    WHERE c.card_purchase_id = card_purchases.id AND p.reversed_on IS NULL
                )
            ''', (date.today().isoformat(), card_id, purchase_id))
        if result.rowcount:
            flash('Compra cancelada e parcelas retiradas da previsão.', 'success')
        else:
            flash('Estorne as liquidações da compra antes de cancelá-la.', 'error')
        return redirect(url_for('card_invoice', card_id=card_id, month=request.form.get('month', '')))
