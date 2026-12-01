from datetime import date, timedelta
from uuid import uuid4

from flask import abort, flash, redirect, render_template, request, session, url_for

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
        CREATE TABLE IF NOT EXISTS contract_renewals (
            renewal_id INTEGER PRIMARY KEY REFERENCES commercial_contracts(id),
            previous_id INTEGER NOT NULL REFERENCES commercial_contracts(id)
        )
    ''')
    db.execute('CREATE INDEX IF NOT EXISTS idx_contract_renewals_previous ON contract_renewals(previous_id)')
    db.execute('''
        CREATE TABLE IF NOT EXISTS contract_adjustments (
            id INTEGER PRIMARY KEY,
            contract_id INTEGER NOT NULL REFERENCES commercial_contracts(id),
            effective_on TEXT NOT NULL,
            amount_cents INTEGER NOT NULL CHECK (typeof(amount_cents) = 'integer' AND amount_cents > 0),
            affected_count INTEGER NOT NULL CHECK (affected_count > 0),
            recorded_on TEXT NOT NULL,
            actor_id INTEGER NOT NULL,
            request_key TEXT NOT NULL UNIQUE
        )
    ''')
    db.execute('CREATE INDEX IF NOT EXISTS idx_contract_adjustments ON contract_adjustments(contract_id, id)')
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
    db.execute('''
        CREATE TABLE IF NOT EXISTS debt_agreements (
            id INTEGER PRIMARY KEY,
            debt_id INTEGER NOT NULL REFERENCES debts(id),
            reference TEXT NOT NULL,
            recorded_on TEXT NOT NULL,
            actor_id INTEGER NOT NULL,
            old_cents INTEGER NOT NULL CHECK (old_cents > 0),
            new_cents INTEGER NOT NULL CHECK (new_cents > 0),
            first_due_on TEXT NOT NULL,
            last_due_on TEXT NOT NULL,
            request_key TEXT NOT NULL UNIQUE
        )
    ''')
    db.execute('CREATE INDEX IF NOT EXISTS idx_debt_agreements ON debt_agreements(debt_id, id)')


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


def contract_terms():
    months = request.form.get('months', type=int)
    price = to_cents(request.form.get('price', ''))
    due_on = dated_value('due_on')
    if months not in range(1, 37) or price <= 0:
        raise ValueError('Informe um valor positivo e um prazo de 1 a 36 meses.')
    try:
        plus_months(date.fromisoformat(due_on), months - 1)
    except ValueError:
        raise ValueError('A última data do contrato está fora da faixa.') from None
    return due_on, months, price


def renewal_start(item, today):
    last_due = plus_months(date.fromisoformat(item['first_due_on']), item['months'] - 1)
    if last_due == date.max:
        return None
    return max(today, (last_due + timedelta(days=1)).isoformat())


def selected_client(db):
    raw = request.form.get('client_id', '')
    if not raw:
        return None
    if raw.isascii() and raw.isdigit() and len(raw) <= 19 and 1 <= int(raw) <= 2**63 - 1:
        client = db.execute('SELECT id, name FROM clients WHERE id = ?', (int(raw),)).fetchone()
        if client:
            return client
    raise ValueError('Selecione um cliente cadastrado neste espaço.')


def was_activated(db, item):
    return item['state'] == 'active' or (item['state'] == 'ended' and db.execute(
        'SELECT 1 FROM contract_commitments WHERE contract_id = ?', (item['id'],)
    ).fetchone() is not None)


def contract_renewals(db, contract_id):
    return db.execute('''
        SELECT c.id, c.first_due_on, c.state,
               EXISTS (SELECT 1 FROM contract_commitments cc WHERE cc.contract_id = c.id) AS was_activated
        FROM contract_renewals r JOIN commercial_contracts c ON c.id = r.renewal_id
        WHERE r.previous_id = ? ORDER BY c.id DESC
    ''', (contract_id,)).fetchall()


def renew_contract(db, item, today):
    key = f'renewal:{item["id"]}:{request_key()}'
    existing = db.execute('''
        SELECT c.id FROM commercial_contracts c JOIN contract_renewals r ON r.renewal_id = c.id
        WHERE c.request_key = ? AND r.previous_id = ?
    ''', (key, item['id'])).fetchone()
    if existing:
        return existing['id']
    if not was_activated(db, item):
        raise ValueError('Ative a proposta antes de criar uma renovação.')
    first_allowed = renewal_start(item, today)
    due_on, months, price = contract_terms()
    if first_allowed is None or due_on < first_allowed:
        raise ValueError('A renovação deve começar após o último vencimento e a partir de hoje.')
    if any(row['state'] != 'ended' or row['was_activated'] for row in contract_renewals(db, item['id'])):
        raise ValueError('Já existe uma renovação para este contrato. Continue pelo registro vinculado.')
    renewal_id = db.execute('''
        INSERT INTO commercial_contracts
            (name, client_name, scope, first_due_on, months, monthly_cents, request_key, client_id)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
    ''', (item['name'], item['client_name'], item['scope'], due_on, months, price, key, item['client_id'])).lastrowid
    db.execute('INSERT INTO contract_renewals VALUES (?, ?)', (renewal_id, item['id']))
    return renewal_id


def adjust_contract(db, item, today):
    key = f'{item["id"]}:{request_key()}'
    if db.execute('SELECT 1 FROM contract_adjustments WHERE contract_id = ? AND request_key = ?',
                  (item['id'], key)).fetchone():
        return 'Reajuste já registrado.'
    if item['state'] != 'active':
        raise ValueError('Somente contratos ativados podem ser reajustados.')
    effective_on = dated_value('effective_on')
    amount = to_cents(request.form.get('price', ''))
    if effective_on < today or amount <= 0:
        raise ValueError('Informe um valor positivo e uma vigência a partir de hoje.')
    change = db.execute('''
        UPDATE commitments SET amount_cents = ?
        WHERE id IN (SELECT commitment_id FROM contract_commitments WHERE contract_id = ?)
          AND due_on >= ? AND amount_cents <> ?
          AND NOT EXISTS (SELECT 1 FROM commitment_payments p WHERE p.commitment_id = commitments.id)
          AND NOT EXISTS (SELECT 1 FROM commitment_cancellations x WHERE x.commitment_id = commitments.id)
    ''', (amount, item['id'], effective_on, amount))
    if not change.rowcount:
        raise ValueError('Nenhum recebível elegível tem um valor diferente do informado.')
    db.execute('''
        INSERT INTO contract_adjustments
            (contract_id, effective_on, amount_cents, affected_count, recorded_on, actor_id, request_key)
        VALUES (?, ?, ?, ?, ?, ?, ?)
    ''', (item['id'], effective_on, amount, change.rowcount, today, session['user_id'], key))
    return f'Reajuste aplicado a {change.rowcount} recebível(is).'


def contract_transition(db, item, action, today):
    contract_id = item['id']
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


def debt_schedule(db, debt_id):
    return db.execute('''
        SELECT c.id, c.nature, c.due_on, x.reason AS cancellation_reason,
               CASE WHEN x.commitment_id IS NULL THEN c.amount_cents - COALESCE(SUM(
                   CASE WHEN p.reversed_on IS NULL THEN p.amount_cents ELSE 0 END
               ), 0) ELSE 0 END AS open_cents,
               x.commitment_id IS NULL AND COUNT(p.id) = 0 AS replaceable
        FROM debt_commitments dc JOIN commitments c ON c.id = dc.commitment_id
        LEFT JOIN commitment_payments p ON p.commitment_id = c.id
        LEFT JOIN commitment_cancellations x ON x.commitment_id = c.id
        WHERE dc.debt_id = ? GROUP BY c.id ORDER BY c.due_on, c.id
    ''', (debt_id,)).fetchall()


def renegotiate_debt(db, debt, today):
    key = f'{debt["id"]}:{request_key()}'
    reference = request.form.get('reference', '').strip()
    dates = dated_value('new_due_on')
    count = request.form.get('new_months', type=int)
    principal = to_cents(request.form.get('principal', ''))
    charges = to_cents(request.form.get('charges', ''))
    if dates < today or count not in range(1, 37) or principal + charges <= 0 or not 1 <= len(reference) <= 180:
        raise ValueError('Confira o vencimento, prazo, principal, encargos e referência do acordo.')
    try:
        due_dates = [plus_months(date.fromisoformat(dates), index).isoformat() for index in range(count)]
    except ValueError:
        raise ValueError('A última parcela do acordo está fora da faixa de datas.') from None
    selected = set(request.form.getlist('replaced_id'))
    if not selected:
        raise ValueError('Selecione os vencimentos antigos substituídos pelo acordo.')
    db.execute('BEGIN IMMEDIATE')
    if db.execute('SELECT 1 FROM debt_agreements WHERE request_key = ?', (key,)).fetchone():
        return
    old_rows = [row for row in debt_schedule(db, debt['id']) if row['replaceable'] and str(row['id']) in selected]
    if len(old_rows) != len(selected):
        raise ValueError('Algum vencimento deixou de estar disponível. Confira o cronograma antes de confirmar.')
    agreement_id = db.execute('''
        INSERT INTO debt_agreements (debt_id, reference, recorded_on, actor_id, old_cents, new_cents,
                                     first_due_on, last_due_on, request_key)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
    ''', (debt['id'], reference, today, session['user_id'], sum(row['open_cents'] for row in old_rows),
          count * (principal + charges), due_dates[0], due_dates[-1], key)).lastrowid
    db.executemany('INSERT INTO commitment_cancellations VALUES (?, ?, ?)',
                   ((row['id'], today, f'Substituído pela renegociação #{agreement_id}') for row in old_rows))
    for nature, amount in (('principal', principal), ('operational', charges)):
        if amount:
            for index, due in enumerate(due_dates, start=1):
                commitment_id = insert_commitment(
                    db, f'{debt["creditor"]} · {debt["label"]}', 'payable', nature, 'financeiro',
                    due, due, amount, f'debt-agreement:{agreement_id}:{nature}', index, count,
                )
                db.execute('INSERT INTO debt_commitments VALUES (?, ?)', (commitment_id, debt['id']))


def debt_update(db, debt, action):
    if action == 'renegotiate':
        renegotiate_debt(db, debt, date.today().isoformat())
        return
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
                due_on, months, price = contract_terms()
                with db:
                    db.execute('BEGIN IMMEDIATE')
                    linked = selected_client(db)
                    client = linked['name'] if linked else client
                    if not 1 <= len(name) <= 80 or (linked is None and not 1 <= len(client) <= 100) or len(scope) > 500:
                        raise ValueError('Confira o nome, o cliente e o escopo da proposta.')
                    db.execute('''
                        INSERT INTO commercial_contracts
                            (name, client_name, scope, first_due_on, months, monthly_cents, request_key, client_id)
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?) ON CONFLICT (request_key) DO NOTHING
                    ''', (name, client, scope, due_on, months, price, request_key(), linked['id'] if linked else None))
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
        issued, activated = db.execute('''
            SELECT COUNT(*), COUNT(CASE WHEN EXISTS (
                SELECT 1 FROM contract_commitments cc WHERE cc.contract_id = c.id
            ) THEN 1 END)
            FROM commercial_contracts c
            WHERE NOT EXISTS (SELECT 1 FROM contract_renewals r WHERE r.renewal_id = c.id)
        ''').fetchone()
        clients = db.execute('SELECT id, name FROM clients ORDER BY name, id').fetchall()
        return render_template('contracts.html', entries=entries, booked=booked, received=received,
                               month=month, today=date.today().isoformat(), request_id=uuid4().hex,
                               clients=clients, issued=issued, activated=activated)

    @app.route('/contratos/<int:contract_id>', methods=['GET', 'POST'])
    def contract_detail(contract_id):
        db = get_db()
        today = date.today().isoformat()
        if request.method == 'POST':
            action = request.form.get('action')
            destination = contract_id
            try:
                with db:
                    db.execute('BEGIN IMMEDIATE')
                    contract = get_record(db, 'commercial_contracts', contract_id)
                    if action == 'adjust':
                        message = adjust_contract(db, contract, today)
                    elif action == 'client':
                        linked = selected_client(db)
                        db.execute('UPDATE commercial_contracts SET client_id = ? WHERE id = ?',
                                   (linked['id'] if linked else None, contract_id))
                        message = 'Vínculo com o cadastro de clientes atualizado.'
                    elif action == 'renew':
                        destination = renew_contract(db, contract, today)
                        message = 'Proposta de renovação pronta para revisão e ativação.'
                    else:
                        message = contract_transition(db, contract, action, today)
                flash(message, 'success')
            except ValueError as exc:
                flash(str(exc), 'error')
            return redirect(url_for('contract_detail', contract_id=destination))
        contract = get_record(db, 'commercial_contracts', contract_id)
        rows = db.execute('''
            SELECT c.id, c.due_on, c.amount_cents, x.canceled_on
            FROM contract_commitments cc JOIN commitments c ON c.id = cc.commitment_id
            LEFT JOIN commitment_cancellations x ON x.commitment_id = c.id
            WHERE cc.contract_id = ? ORDER BY c.due_on, c.id
        ''', (contract_id,)).fetchall()
        adjustments = db.execute('SELECT * FROM contract_adjustments WHERE contract_id = ? ORDER BY id DESC',
                                 (contract_id,)).fetchall()
        previous = db.execute('SELECT previous_id FROM contract_renewals WHERE renewal_id = ?',
                              (contract_id,)).fetchone()
        renewals = contract_renewals(db, contract_id)
        can_renew = was_activated(db, contract) and not any(
            row['state'] != 'ended' or row['was_activated'] for row in renewals
        )
        clients = db.execute('SELECT id, name FROM clients ORDER BY name, id').fetchall()
        return render_template('contract_detail.html', contract=contract, rows=rows, adjustments=adjustments,
                               previous=previous, renewals=renewals, today=today,
                               renewal_min=renewal_start(contract, today) if can_renew else None,
                               adjustment_key=uuid4().hex, renewal_key=uuid4().hex, clients=clients)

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
        rows = debt_schedule(db, debt_id)
        renegotiations = db.execute('SELECT * FROM debt_agreements WHERE debt_id = ? ORDER BY id DESC',
                                    (debt_id,)).fetchall()
        return render_template('debt_detail.html', debt=debt, rows=rows, total=sum(row['open_cents'] for row in rows),
                               today=date.today().isoformat(), request_id=uuid4().hex,
                               eligible=[row for row in rows if row['replaceable']],
                               renegotiations=renegotiations, agreement_key=uuid4().hex)
