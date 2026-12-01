from datetime import date
from uuid import uuid4

from flask import abort, flash, redirect, render_template, request, url_for

from core.cash import dated_value, request_key
from core.commitments import KINDS, plus_months
from core.money import to_cents


INTERVALS = {1: 'Todo mês', 2: 'A cada 2 meses', 3: 'A cada 3 meses', 6: 'A cada 6 meses', 12: 'Todo ano'}


def install_schema(db):
    db.execute('''
        CREATE TABLE IF NOT EXISTS recurrence_rules (
            id INTEGER PRIMARY KEY,
            label TEXT NOT NULL,
            kind TEXT NOT NULL CHECK (kind IN ('payable', 'receivable')),
            category TEXT NOT NULL,
            amount_cents INTEGER NOT NULL CHECK (typeof(amount_cents) = 'integer' AND amount_cents > 0),
            interval_months INTEGER NOT NULL CHECK (interval_months IN (1, 2, 3, 6, 12)),
            first_due_on TEXT NOT NULL,
            end_on TEXT,
            stopped_on TEXT,
            next_on TEXT,
            next_index INTEGER NOT NULL DEFAULT 1 CHECK (next_index > 0),
            request_key TEXT NOT NULL UNIQUE
        )
    ''')
    db.execute('CREATE INDEX IF NOT EXISTS idx_recurrence_next ON recurrence_rules(next_on)')


def advance(db, today):
    """Fill the existing twelve-month projection, keeping the original day of month."""
    horizon = plus_months(today.replace(day=1), 12).isoformat()
    if not db.execute('SELECT 1 FROM recurrence_rules WHERE next_on < ? LIMIT 1', (horizon,)).fetchone():
        return
    with db:
        db.execute('BEGIN IMMEDIATE')
        for rule in db.execute('SELECT * FROM recurrence_rules WHERE next_on < ?', (horizon,)).fetchall():
            anchor = date.fromisoformat(rule['first_due_on'])
            index, due = rule['next_index'], rule['next_on']
            while due is not None and due < horizon:
                db.execute('''
                    INSERT INTO commitments (label, kind, nature, category, competence, due_on, amount_cents,
                                             series_key, installment, installments)
                    VALUES (?, ?, 'operational', ?, ?, ?, ?, ?, ?, 1)
                    ON CONFLICT (series_key, installment) DO NOTHING
                ''', (rule['label'], rule['kind'], rule['category'], due, due, rule['amount_cents'],
                      f'recurrence:{rule["id"]}', index))
                try:
                    due = plus_months(anchor, index * rule['interval_months']).isoformat()
                except ValueError:
                    due = None
                index += 1
                if due and rule['end_on'] and due > rule['end_on']:
                    due = None
            db.execute('UPDATE recurrence_rules SET next_on = ?, next_index = ? WHERE id = ?',
                       (due, index, rule['id']))


def add_rule(db, categories, today):
    label = request.form.get('label', '').strip()
    kind = request.form.get('kind')
    category = request.form.get('category')
    interval = request.form.get('interval', type=int)
    amount = to_cents(request.form.get('amount', ''))
    first = dated_value('first_due_on')
    end = dated_value('end_on') if request.form.get('end_on') else None
    if not 1 <= len(label) <= 120 or kind not in KINDS or category not in categories or interval not in INTERVALS or amount <= 0:
        raise ValueError('Confira a descrição, tipo, valor e frequência da recorrência.')
    if first < today or (end and end < first):
        raise ValueError('O início deve ocorrer a partir de hoje e o fim deve ser posterior ou igual ao início.')
    db.execute('''
        INSERT INTO recurrence_rules
            (label, kind, category, interval_months, amount_cents, first_due_on, end_on, next_on, request_key)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?) ON CONFLICT (request_key) DO NOTHING
    ''', (label, kind, category, interval, amount, first, end, first, request_key()))


def stop_rule(db, rule_id, today):
    if not 1 <= rule_id <= 2**63 - 1:
        abort(404)
    db.execute('BEGIN IMMEDIATE')
    cursor = db.execute('UPDATE recurrence_rules SET next_on = NULL, stopped_on = ? WHERE id = ? AND stopped_on IS NULL',
                        (today, rule_id))
    if not cursor.rowcount:
        return
    db.execute('''
        INSERT INTO commitment_cancellations (commitment_id, canceled_on, reason)
        SELECT c.id, ?, 'Recorrência encerrada' FROM commitments c
        WHERE c.series_key = ? AND c.due_on > ?
          AND NOT EXISTS (SELECT 1 FROM commitment_payments p WHERE p.commitment_id = c.id)
        ON CONFLICT (commitment_id) DO NOTHING
    ''', (today, f'recurrence:{rule_id}', today))


def register_routes(app, get_db, categories):
    @app.route('/compromissos/recorrencias', methods=['GET', 'POST'])
    def recurrence_list():
        db = get_db()
        today = date.today().isoformat()
        if request.method == 'POST':
            try:
                with db:
                    add_rule(db, categories, today)
                flash('Recorrência cadastrada.', 'success')
            except ValueError as exc:
                flash(str(exc), 'error')
            return redirect(url_for('recurrence_list'))
        rules = db.execute('SELECT * FROM recurrence_rules ORDER BY id DESC').fetchall()
        return render_template('recurrences.html', rules=rules, today=today, intervals=INTERVALS, kinds=KINDS,
                               categories=categories, request_id=uuid4().hex)

    @app.post('/compromissos/recorrencias/<int:rule_id>/encerrar')
    def recurrence_stop(rule_id):
        db = get_db()
        today = date.today()
        advance(db, today)
        with db:
            stop_rule(db, rule_id, today.isoformat())
        return redirect(url_for('recurrence_list'))
