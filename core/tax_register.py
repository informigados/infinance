"""Registro local da competência e do valor informado pelo PGDAS-D ou contador."""

from datetime import date
from uuid import uuid4

from flask import flash, redirect, render_template, request, session, url_for

from core.agreements import insert_commitment
from core.cash import dated_value, request_key
from core.money import to_cents


PGDAS_SOURCE = 'https://www8.receita.fazenda.gov.br/SimplesNacional/aplicacoes.aspx?id=13'


def install_schema(db):
    db.execute('''
        CREATE TABLE IF NOT EXISTS das_periods (
            competence TEXT PRIMARY KEY,
            commitment_id INTEGER UNIQUE REFERENCES commitments(id)
        )
    ''')
    db.execute('''
        CREATE TABLE IF NOT EXISTS das_revisions (
            id INTEGER PRIMARY KEY,
            competence TEXT NOT NULL REFERENCES das_periods(competence),
            kind TEXT NOT NULL CHECK (kind IN ('estimate', 'declared')),
            amount_cents INTEGER NOT NULL CHECK (typeof(amount_cents) = 'integer' AND amount_cents >= 0),
            due_on TEXT,
            reference TEXT NOT NULL,
            recorded_on TEXT NOT NULL,
            actor_id INTEGER NOT NULL,
            request_key TEXT NOT NULL UNIQUE
        )
    ''')
    db.execute('CREATE INDEX IF NOT EXISTS idx_das_revisions_period ON das_revisions(competence, kind, id)')


def record_revision(db, competence, today):
    kind = request.form.get('kind')
    if kind not in {'estimate', 'declared'}:
        raise ValueError('Selecione previsão ou valor apurado.')
    amount = to_cents(request.form.get('amount', ''))
    reference = request.form.get('reference', '').strip()
    if len(reference) > 180 or (kind == 'declared' and not reference):
        raise ValueError('Informe a referência da apuração em até 180 caracteres.')
    due_on = dated_value('due_on') if kind == 'declared' and amount else None
    if due_on and due_on < competence + '-01':
        raise ValueError('O vencimento deve ocorrer na competência ou depois dela.')
    key = request_key()
    db.execute('BEGIN IMMEDIATE')
    existing = db.execute('SELECT competence, kind, amount_cents, due_on, reference FROM das_revisions WHERE request_key = ?',
                          (key,)).fetchone()
    if existing:
        if tuple(existing) != (competence, kind, amount, due_on, reference):
            raise ValueError('Reabra o controle de DAS para registrar outra revisão.')
        return
    db.execute('INSERT INTO das_periods (competence) VALUES (?) ON CONFLICT (competence) DO NOTHING', (competence,))
    if kind == 'declared':
        update_commitment(db, competence, amount, due_on, today)
    db.execute('''
        INSERT INTO das_revisions
            (competence, kind, amount_cents, due_on, reference, recorded_on, actor_id, request_key)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
    ''', (competence, kind, amount, due_on, reference, today, session['user_id'], key))


def update_commitment(db, competence, amount, due_on, today):
    commitment_id = db.execute('SELECT commitment_id FROM das_periods WHERE competence = ?',
                               (competence,)).fetchone()[0]
    if commitment_id is None:
        if amount:
            commitment_id = insert_commitment(db, f'DAS · {competence}', 'payable', 'operational',
                                              'impostos', competence + '-01', due_on, amount, f'das:{competence}')
            db.execute('UPDATE das_periods SET commitment_id = ? WHERE competence = ?', (commitment_id, competence))
        return
    paid = db.execute('''
        SELECT COALESCE(SUM(amount_cents), 0) FROM commitment_payments
        WHERE commitment_id = ? AND reversed_on IS NULL
    ''', (commitment_id,)).fetchone()[0]
    if amount < paid:
        raise ValueError('O valor apurado ficou abaixo do total liquidado. Confira as baixas e eventuais estornos.')
    if amount:
        db.execute('UPDATE commitments SET amount_cents = ?, due_on = ? WHERE id = ?', (amount, due_on, commitment_id))
        db.execute('DELETE FROM commitment_cancellations WHERE commitment_id = ?', (commitment_id,))
    else:
        db.execute('''
            INSERT INTO commitment_cancellations (commitment_id, canceled_on, reason)
            VALUES (?, ?, 'DAS retificado para zero') ON CONFLICT (commitment_id) DO NOTHING
        ''', (commitment_id, today))


def register_routes(app, get_db, parse_month):
    @app.route('/das/controle', methods=['GET', 'POST'])
    def tax_register():
        db = get_db()
        today = date.today().isoformat()
        fields = request.form if request.method == 'POST' else request.args
        competence = parse_month(fields.get('month', ''))
        if request.method == 'POST':
            try:
                if competence is None:
                    raise ValueError('Informe a competência do DAS.')
                with db:
                    record_revision(db, competence, today)
                flash('Registro de DAS salvo.', 'success')
            except ValueError as exc:
                flash(str(exc), 'error')
            return redirect(url_for('tax_register', month=competence or today[:7]))
        competence = competence or today[:7]
        revisions = db.execute('SELECT * FROM das_revisions WHERE competence = ? ORDER BY id DESC',
                               (competence,)).fetchall()
        estimate = next((row for row in revisions if row['kind'] == 'estimate'), None)
        declared = next((row for row in revisions if row['kind'] == 'declared'), None)
        commitment_id, paid = db.execute('''
            SELECT d.commitment_id, COALESCE(SUM(p.amount_cents), 0) FROM das_periods d
            LEFT JOIN commitment_payments p ON p.commitment_id = d.commitment_id AND p.reversed_on IS NULL
            WHERE d.competence = ?
        ''', (competence,)).fetchone()
        open_cents = declared['amount_cents'] - paid if declared else 0
        return render_template('tax_register.html', month=competence, estimate=estimate, declared=declared,
                               revisions=revisions, commitment_id=commitment_id, paid=paid, open_cents=open_cents,
                               today=today, official_url=PGDAS_SOURCE,
                               estimate_key=uuid4().hex, declared_key=uuid4().hex)
