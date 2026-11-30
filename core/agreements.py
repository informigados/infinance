from datetime import date
from uuid import uuid4

from flask import abort, flash, redirect, render_template, request, url_for

from core.cash import dated_value, request_key
from core.commitments import plus_months
from core.money import to_cents


def install_schema(db):
    db.execute('''
        CREATE TABLE IF NOT EXISTS commercial_contracts (
            id INTEGER PRIMARY KEY,
            name TEXT NOT NULL,
            client_name TEXT NOT NULL,
            scope TEXT NOT NULL DEFAULT '',
            first_due_on TEXT NOT NULL,
            months INTEGER NOT NULL CHECK (months BETWEEN 1 AND 36),
            monthly_cents INTEGER NOT NULL CHECK (typeof(monthly_cents) = 'integer' AND monthly_cents > 0),
            state TEXT NOT NULL DEFAULT 'proposal' CHECK (state IN ('proposal', 'active', 'ended')),
            request_key TEXT NOT NULL UNIQUE
        )
    ''')
    db.execute('''
        CREATE TABLE IF NOT EXISTS contract_commitments (
            commitment_id INTEGER PRIMARY KEY REFERENCES commitments(id),
            contract_id INTEGER NOT NULL REFERENCES commercial_contracts(id)
        )
    ''')
    db.execute('CREATE INDEX IF NOT EXISTS idx_contract_commitments ON contract_commitments(contract_id)')
    db.execute('''
        CREATE TABLE IF NOT EXISTS debts (
            id INTEGER PRIMARY KEY,
            creditor TEXT NOT NULL,
            label TEXT NOT NULL,
            original_cents INTEGER NOT NULL CHECK (typeof(original_cents) = 'integer' AND original_cents > 0),
            payoff_cents INTEGER CHECK (payoff_cents IS NULL OR (typeof(payoff_cents) = 'integer' AND payoff_cents >= 0)),
            payoff_date TEXT,
            annual_cet TEXT,
            notes TEXT NOT NULL DEFAULT '',
            request_key TEXT NOT NULL UNIQUE
        )
    ''')
    db.execute('''
        CREATE TABLE IF NOT EXISTS debt_commitments (
            commitment_id INTEGER PRIMARY KEY REFERENCES commitments(id),
            debt_id INTEGER NOT NULL REFERENCES debts(id)
        )
    ''')
    db.execute('CREATE INDEX IF NOT EXISTS idx_debt_commitments ON debt_commitments(debt_id)')


def get_record(db, table, identifier):
    if not 1 <= identifier <= 2**63 - 1:
        abort(404)
    if table == 'commercial_contracts':
        query = 'SELECT * FROM commercial_contracts WHERE id = ?'
    elif table == 'debts':
        query = 'SELECT * FROM debts WHERE id = ?'
    else:
        raise ValueError('Tipo de registro inválido.')
    row = db.execute(query, (identifier,)).fetchone()
    if row is None:
        abort(404)
    return row


def insert_commitment(db, label, kind, nature, category, competence, due_on, cents, key, index=1, count=1):
    return db.execute('''
        INSERT INTO commitments (label, kind, nature, category, competence, due_on, amount_cents,
                                 series_key, installment, installments)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    ''', (label, kind, nature, category, competence, due_on, cents, key, index, count)).lastrowid


def contract_transition(db, contract_id, action, today):
    db.execute('BEGIN IMMEDIATE')
    item = get_record(db, 'commercial_contracts', contract_id)
    if action == 'activate' and item['state'] == 'proposal':
        start = date.fromisoformat(item['first_due_on'])
        count = item['months']
        for index in range(count):
            try:
                due = plus_months(start, index).isoformat()
            except ValueError:
                raise ValueError('Corrija o período da proposta antes de ativá-la.') from None
            commitment_id = insert_commitment(
                db, f'{item["client_name"]} · {item["name"]}', 'receivable',
                'operational', 'outros', due, due, item['monthly_cents'], f'contract:{contract_id}', index + 1, count,
            )
            db.execute('INSERT INTO contract_commitments VALUES (?, ?)', (commitment_id, contract_id))
        db.execute("UPDATE commercial_contracts SET state = 'active' WHERE id = ?", (contract_id,))
        return 'Contrato ativado. Os recebíveis entraram na projeção.'
    if action == 'end' and item['state'] in {'proposal', 'active'}:
        db.execute('''
            INSERT INTO commitment_cancellations (commitment_id, canceled_on, reason)
            SELECT c.id, ?, 'Encerramento de contrato'
            FROM commitments c JOIN contract_commitments cc ON cc.commitment_id = c.id
            WHERE cc.contract_id = ? AND c.due_on > ? AND NOT EXISTS (
                SELECT 1 FROM commitment_payments p WHERE p.commitment_id = c.id AND p.reversed_on IS NULL
            ) ON CONFLICT (commitment_id) DO NOTHING
        ''', (today, contract_id, today))
        db.execute("UPDATE commercial_contracts SET state = 'ended' WHERE id = ?", (contract_id,))
        return 'Contrato encerrado. Recebíveis futuros sem liquidação saíram da projeção.'
    raise ValueError('O contrato já passou por esta etapa.')


def debt_update(db, debt, action):
    if action == 'payoff':
        raw = request.form.get('payoff', '').strip()
        value = to_cents(raw) if raw else None
        when = dated_value('payoff_date') if raw else None
        db.execute('UPDATE debts SET payoff_cents = ?, payoff_date = ? WHERE id = ?', (value, when, debt['id']))
        return
    if action != 'installment':
        abort(400)
    amount = to_cents(request.form.get('amount', ''))
    nature = request.form.get('nature')
    if amount <= 0 or nature not in {'principal', 'operational'}:
        raise ValueError('Informe valor positivo e selecione principal ou encargos.')
    due = dated_value('due_on')
    competence = dated_value('competence')
    key = 'debt:' + request_key()
    db.execute('BEGIN IMMEDIATE')
    if db.execute('SELECT 1 FROM commitments WHERE series_key = ?', (key,)).fetchone():
        return
    commitment_id = insert_commitment(
        db, f'{debt["creditor"]} · {debt["label"]}', 'payable', nature, 'financeiro',
        competence, due, amount, key,
    )
    db.execute('INSERT INTO debt_commitments VALUES (?, ?)', (commitment_id, debt['id']))


def register_routes(app, get_db, parse_month, month_range):
    @app.route('/contratos', methods=['GET', 'POST'])
    def contracts():
        db = get_db()
        if request.method == 'POST':
            try:
                name = request.form.get('name', '').strip()
                client = request.form.get('client', '').strip()
                scope = request.form.get('scope', '').strip()
                months = request.form.get('months', type=int)
                price = to_cents(request.form.get('price', ''))
                due_on = dated_value('due_on')
                if not 1 <= len(name) <= 80 or not 1 <= len(client) <= 100 or len(scope) > 500 or months not in range(1, 37) or not price:
                    raise ValueError('Preencha cliente, nome, prazo e valor da proposta.')
                try:
                    plus_months(date.fromisoformat(due_on), months - 1)
                except ValueError:
                    raise ValueError('A última data do contrato está fora da faixa.') from None
                with db:
                    db.execute('''
                        INSERT INTO commercial_contracts (name, client_name, scope, first_due_on, months, monthly_cents, request_key)
                        VALUES (?, ?, ?, ?, ?, ?, ?) ON CONFLICT (request_key) DO NOTHING
                    ''', (name, client, scope, due_on, months, price, request_key()))
                flash('Proposta salva.', 'success')
            except ValueError as exc:
                flash(str(exc), 'error')
            return redirect(url_for('contracts'))
        month = parse_month(request.args.get('month', ''))
        start, end = month_range(month)
        entries = db.execute('SELECT * FROM commercial_contracts ORDER BY id DESC').fetchall()
        booked = db.execute('''
            SELECT COALESCE(SUM(c.amount_cents), 0) FROM contract_commitments cc JOIN commitments c ON c.id=cc.commitment_id
            WHERE c.due_on >= ? AND c.due_on < ? AND NOT EXISTS (
                SELECT 1 FROM commitment_cancellations x WHERE x.commitment_id = c.id
            )
        ''', (start, end)).fetchone()[0]
        received = db.execute('''
            SELECT COALESCE(SUM(
                CASE WHEN p.paid_on >= ? AND p.paid_on < ? THEN p.amount_cents ELSE 0 END -
                CASE WHEN p.reversed_on >= ? AND p.reversed_on < ? THEN p.amount_cents ELSE 0 END
            ), 0)
            FROM contract_commitments cc JOIN commitment_payments p ON p.commitment_id = cc.commitment_id
        ''', (start, end, start, end)).fetchone()[0]
        return render_template('contracts.html', entries=entries, booked=booked, received=received,
                               month=month, today=date.today().isoformat(), request_id=uuid4().hex)

    @app.route('/contratos/<int:contract_id>', methods=['GET', 'POST'])
    def contract_detail(contract_id):
        db = get_db()
        contract = get_record(db, 'commercial_contracts', contract_id)
        if request.method == 'POST':
            try:
                with db:
                    message = contract_transition(db, contract_id, request.form.get('action'), date.today().isoformat())
                flash(message, 'success')
            except ValueError as exc:
                flash(str(exc), 'error')
            return redirect(url_for('contract_detail', contract_id=contract_id))
        rows = db.execute('''
            SELECT c.id, c.due_on, c.amount_cents, x.canceled_on
            FROM contract_commitments cc JOIN commitments c ON c.id = cc.commitment_id
            LEFT JOIN commitment_cancellations x ON x.commitment_id = c.id
            WHERE cc.contract_id = ? ORDER BY c.due_on, c.id
        ''', (contract_id,)).fetchall()
        return render_template('contract_detail.html', contract=contract, rows=rows)

    @app.route('/dividas', methods=['GET', 'POST'])
    def debts():
        db = get_db()
        if request.method == 'POST':
            try:
                creditor = request.form.get('creditor', '').strip()
                label = request.form.get('label', '').strip()
                notes = request.form.get('notes', '').strip()
                amount = to_cents(request.form.get('amount', ''))
                raw_cet = request.form.get('annual_cet', '').strip()
                # The same decimal parser bounds the input and preserves two decimal places.
                cet = to_cents(raw_cet) if raw_cet else None
                if not 1 <= len(creditor) <= 100 or not 1 <= len(label) <= 80 or len(notes) > 500 or not amount:
                    raise ValueError('Informe credor, identificação e principal positivo.')
                with db:
                    db.execute('''
                        INSERT INTO debts (creditor, label, original_cents, annual_cet, notes, request_key)
                        VALUES (?, ?, ?, ?, ?, ?) ON CONFLICT (request_key) DO NOTHING
                    ''', (creditor, label, amount, f'{cet // 100},{cet % 100:02d}%' if cet is not None else None,
                          notes, request_key()))
                flash('Dívida cadastrada.', 'success')
            except ValueError as exc:
                flash(str(exc), 'error')
            return redirect(url_for('debts'))
        return render_template('debts.html', debts=db.execute('SELECT * FROM debts ORDER BY id DESC').fetchall(),
                               request_id=uuid4().hex)

    @app.route('/dividas/<int:debt_id>', methods=['GET', 'POST'])
    def debt_detail(debt_id):
        db = get_db()
        debt = get_record(db, 'debts', debt_id)
        if request.method == 'POST':
            try:
                with db:
                    debt_update(db, debt, request.form.get('action'))
                flash('Dívida atualizada.', 'success')
            except ValueError as exc:
                flash(str(exc), 'error')
            return redirect(url_for('debt_detail', debt_id=debt_id))
        rows = db.execute('''
            SELECT c.id, c.nature, c.due_on, c.amount_cents - COALESCE(SUM(p.amount_cents), 0) AS open_cents
            FROM debt_commitments dc JOIN commitments c ON c.id = dc.commitment_id
            LEFT JOIN commitment_payments p ON p.commitment_id = c.id AND p.reversed_on IS NULL
            WHERE dc.debt_id = ? GROUP BY c.id ORDER BY c.due_on, c.id
        ''', (debt_id,)).fetchall()
        return render_template('debt_detail.html', debt=debt, rows=rows, total=sum(row['open_cents'] for row in rows),
                               today=date.today().isoformat(), request_id=uuid4().hex)
