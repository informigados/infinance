from datetime import date
from uuid import uuid4

from flask import abort, flash, redirect, render_template, request, url_for

from core.cash import assigned_account, dated_value, request_key
from core.money import to_cents


def install_schema(db):
    db.execute('''
        CREATE TABLE IF NOT EXISTS portfolios (
            id INTEGER PRIMARY KEY,
            name TEXT NOT NULL UNIQUE COLLATE NOCASE,
            liquid_on TEXT
        )
    ''')
    db.execute('''
        CREATE TABLE IF NOT EXISTS portfolio_movements (
            id INTEGER PRIMARY KEY,
            portfolio_id INTEGER NOT NULL REFERENCES portfolios(id),
            account_id INTEGER NOT NULL REFERENCES cash_accounts(id),
            occurred_on TEXT NOT NULL,
            kind TEXT NOT NULL CHECK (kind IN ('deposit', 'withdraw')),
            amount_cents INTEGER NOT NULL CHECK (amount_cents > 0),
            fees_cents INTEGER NOT NULL CHECK (fees_cents >= 0),
            taxes_cents INTEGER NOT NULL CHECK (taxes_cents >= 0),
            request_key TEXT NOT NULL UNIQUE
        )
    ''')
    db.execute('''
        CREATE TABLE IF NOT EXISTS portfolio_marks (
            id INTEGER PRIMARY KEY,
            portfolio_id INTEGER NOT NULL REFERENCES portfolios(id),
            valued_on TEXT NOT NULL,
            value_cents INTEGER NOT NULL CHECK (value_cents >= 0),
            movement_cutoff INTEGER NOT NULL,
            request_key TEXT NOT NULL UNIQUE
        )
    ''')
    db.execute('CREATE INDEX IF NOT EXISTS idx_portfolio_account ON portfolio_movements(account_id, occurred_on)')
    db.execute('CREATE INDEX IF NOT EXISTS idx_portfolio_moves ON portfolio_movements(portfolio_id, id)')
    db.execute('CREATE INDEX IF NOT EXISTS idx_portfolio_marks ON portfolio_marks(portfolio_id, id)')


def positions(db):
    return db.execute('''
        SELECT p.*, v.valued_on, v.value_cents,
            COALESCE(SUM(CASE WHEN m.kind='deposit' THEN m.amount_cents ELSE -m.amount_cents END), 0) AS principal,
            COALESCE(SUM(m.fees_cents + m.taxes_cents), 0) AS charges,
            COALESCE(v.value_cents, 0) + COALESCE(SUM(CASE
                WHEN m.id > COALESCE(v.movement_cutoff, 0) AND m.kind='deposit' THEN m.amount_cents
                WHEN m.id > COALESCE(v.movement_cutoff, 0) AND m.kind='withdraw' THEN -m.amount_cents END), 0) AS estimated
        FROM portfolios p LEFT JOIN portfolio_marks v ON v.id = (
            SELECT MAX(id) FROM portfolio_marks WHERE portfolio_id = p.id
        )
        LEFT JOIN portfolio_movements m ON m.portfolio_id = p.id
        GROUP BY p.id ORDER BY p.name, p.id
    ''').fetchall()


def register_routes(app, get_db, accounts):
    @app.route('/patrimonio/carteiras', methods=['GET', 'POST'])
    def investment_portfolios():
        db = get_db()
        today = date.today()
        if request.method == 'POST':
            try:
                name = request.form.get('name', '').strip()
                if not 1 <= len(name) <= 100:
                    raise ValueError('Informe o nome da carteira.')
                liquid_on = dated_value('liquid_on') if request.form.get('liquid_on') else None
                with db:
                    db.execute('INSERT INTO portfolios (name, liquid_on) VALUES (?, ?) ON CONFLICT (name) DO NOTHING',
                               (name, liquid_on))
                flash('Carteira cadastrada.', 'success')
            except ValueError as exc:
                flash(str(exc), 'error')
            return redirect(url_for('investment_portfolios'))
        return render_template('investment_portfolios.html', entries=positions(db), position=None, today=today.isoformat())

    @app.route('/patrimonio/carteiras/<int:portfolio_id>', methods=['GET', 'POST'])
    def investment_portfolio(portfolio_id):
        if not 1 <= portfolio_id <= 2**63 - 1:
            abort(404)
        db = get_db()
        position = next((row for row in positions(db) if row['id'] == portfolio_id), None)
        if position is None:
            abort(404)
        today = date.today()
        if request.method == 'POST':
            try:
                action = request.form.get('action')
                amount = to_cents(request.form.get('amount', ''))
                key = request_key()
                with db:
                    db.execute('BEGIN IMMEDIATE')
                    if action == 'mark':
                        db.execute('''
                            INSERT INTO portfolio_marks (portfolio_id, valued_on, value_cents, movement_cutoff, request_key)
                            SELECT ?, ?, ?, COALESCE(MAX(id), 0), ? FROM portfolio_movements WHERE portfolio_id = ?
                            ON CONFLICT (request_key) DO NOTHING
                        ''', (portfolio_id, today.isoformat(), amount, key, portfolio_id))
                    elif action in {'deposit', 'withdraw'}:
                        position = next(row for row in positions(db) if row['id'] == portfolio_id)
                        occurred = dated_value('occurred_on', latest=today)
                        account = assigned_account(db, request.form.get('account_id'), occurred)
                        fees = to_cents(request.form.get('fees', '') or '0')
                        taxes = to_cents(request.form.get('taxes', '') or '0')
                        if not account or not amount or (action == 'withdraw' and fees + taxes > amount):
                            raise ValueError('Confira a conta, o valor bruto e os custos da movimentação.')
                        if position['valued_on'] and occurred < position['valued_on']:
                            raise ValueError('Registre apenas movimentações a partir da avaliação mais recente.')
                        duplicate = db.execute('SELECT 1 FROM portfolio_movements WHERE request_key = ?', (key,)).fetchone()
                        if action == 'withdraw' and amount > position['estimated'] and not duplicate:
                            raise ValueError('O resgate excede o saldo estimado. Atualize a avaliação antes de registrar.')
                        db.execute('''
                            INSERT INTO portfolio_movements
                                (portfolio_id, account_id, occurred_on, kind, amount_cents, fees_cents, taxes_cents, request_key)
                            VALUES (?, ?, ?, ?, ?, ?, ?, ?) ON CONFLICT (request_key) DO NOTHING
                        ''', (portfolio_id, account, occurred, action, amount, fees, taxes, key))
                    else:
                        abort(400)
                flash('Carteira atualizada.', 'success')
            except ValueError as exc:
                flash(str(exc), 'error')
            return redirect(url_for('investment_portfolio', portfolio_id=portfolio_id))
        movements = db.execute('''
            SELECT m.*, a.name AS account FROM portfolio_movements m JOIN cash_accounts a ON a.id = m.account_id
            WHERE m.portfolio_id = ? ORDER BY m.occurred_on DESC, m.id DESC LIMIT 100
        ''', (portfolio_id,)).fetchall()
        return render_template('investment_portfolios.html', position=position, movements=movements, accounts=accounts(db),
                               today=today.isoformat(), mark_key=uuid4().hex, movement_key=uuid4().hex)
