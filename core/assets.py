from datetime import date

from flask import abort, flash, redirect, render_template, request, url_for

from core.cash import assigned_account, dated_value
from core.investments import positions
from core.money import reais, to_cents


KINDS = {'asset': 'Ativo fora das contas', 'liability': 'Passivo patrimonial'}


def install_schema(db):
    db.execute('''
        CREATE TABLE IF NOT EXISTS reserve_goals (
            cash_account_id INTEGER PRIMARY KEY REFERENCES cash_accounts(id),
            name TEXT NOT NULL,
            target_cents INTEGER NOT NULL CHECK (typeof(target_cents) = 'integer' AND target_cents > 0),
            target_date TEXT
        )
    ''')
    db.execute('''
        CREATE TABLE IF NOT EXISTS holdings (
            id INTEGER PRIMARY KEY,
            name TEXT NOT NULL COLLATE NOCASE,
            kind TEXT NOT NULL CHECK (kind IN ('asset', 'liability')),
            UNIQUE (name, kind)
        )
    ''')
    db.execute('''
        CREATE TABLE IF NOT EXISTS holding_valuations (
            holding_id INTEGER NOT NULL REFERENCES holdings(id),
            valued_on TEXT NOT NULL,
            value_cents INTEGER NOT NULL CHECK (typeof(value_cents) = 'integer' AND value_cents >= 0),
            PRIMARY KEY (holding_id, valued_on)
        )
    ''')


def register_routes(app, get_db, account_balances):
    @app.route('/patrimonio', methods=['GET', 'POST'])
    def assets():
        db = get_db()
        today = date.today()
        if request.method == 'POST':
            try:
                with db:
                    action = request.form.get('action')
                    if action == 'goal':
                        name = request.form.get('name', '').strip()
                        account_id = assigned_account(db, request.form.get('cash_account_id'), today.isoformat())
                        found = db.execute("SELECT 1 FROM cash_accounts WHERE id = ? AND kind = 'reserve'", (account_id,)).fetchone()
                        amount = to_cents(request.form.get('amount', ''))
                        target_date = dated_value('target_date') if request.form.get('target_date') else None
                        if not found or not 1 <= len(name) <= 100 or amount <= 0:
                            raise ValueError('Selecione uma reserva e informe nome e objetivo positivo.')
                        db.execute('''
                            INSERT INTO reserve_goals (cash_account_id, name, target_cents, target_date)
                            VALUES (?, ?, ?, ?) ON CONFLICT (cash_account_id) DO UPDATE
                            SET name = excluded.name, target_cents = excluded.target_cents, target_date = excluded.target_date
                        ''', (account_id, name, amount, target_date))
                    elif action == 'valuation':
                        name = request.form.get('name', '').strip()
                        kind = request.form.get('kind')
                        if not 1 <= len(name) <= 100 or kind not in KINDS:
                            raise ValueError('Informe o nome e o tipo de patrimônio.')
                        amount = to_cents(request.form.get('amount', ''))
                        valued_on = dated_value('valued_on', latest=today)
                        db.execute('INSERT INTO holdings (name, kind) VALUES (?, ?) ON CONFLICT (name, kind) DO NOTHING',
                                   (name, kind))
                        db.execute('''
                            INSERT INTO holding_valuations (holding_id, valued_on, value_cents)
                            SELECT id, ?, ? FROM holdings WHERE name = ? AND kind = ?
                            ON CONFLICT (holding_id, valued_on) DO UPDATE SET value_cents = excluded.value_cents
                        ''', (valued_on, amount, name, kind))
                    else:
                        abort(400)
                flash('Patrimônio atualizado.', 'success')
            except ValueError as exc:
                flash(str(exc), 'error')
            return redirect(url_for('assets'))
        accounts = account_balances(db, today.isoformat())
        reserves = {a['id']: a for a in accounts if a['kind'] == 'reserve'}
        goals = db.execute('SELECT * FROM reserve_goals ORDER BY name').fetchall()
        holdings = db.execute('''
            SELECT h.name, h.kind, v.value_cents, v.valued_on
            FROM holdings h JOIN holding_valuations v ON v.holding_id = h.id
            WHERE v.valued_on = (SELECT MAX(valued_on) FROM holding_valuations WHERE holding_id = h.id)
            ORDER BY h.kind, h.name
        ''').fetchall()
        cash_cents = sum(a['balance_cents'] for a in accounts)
        external_assets = sum(r['value_cents'] for r in holdings if r['kind'] == 'asset')
        external_liabilities = sum(r['value_cents'] for r in holdings if r['kind'] == 'liability')
        portfolios = sum(row['estimated'] for row in positions(db))
        return render_template(
            'assets.html', kinds=KINDS, today=today.isoformat(), cash_balance=reais(cash_cents),
            net_worth=reais(cash_cents + external_assets + portfolios - external_liabilities), portfolio_value=reais(portfolios),
            external_assets=reais(external_assets), external_liabilities=reais(external_liabilities),
            reserves=reserves, goals=goals, holdings=holdings,
        )
