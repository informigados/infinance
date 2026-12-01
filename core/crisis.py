"""Financial recovery scenarios and actions stored by workspace."""

from datetime import date
from uuid import uuid4

from flask import abort, flash, redirect, render_template, request, url_for

from core.cash import dated_value, request_key
from core.money import to_cents


FIELDS = {
    'revenue': 'Receita esperada', 'essentials': 'Despesas essenciais',
    'taxes': 'Tributos e obrigações legais', 'installments': 'Parcelas de dívida',
    'lost_revenue': 'Perda ou atraso de receita', 'extra_cost': 'Aumento de despesas',
    'reductions': 'Cortes planejados', 'extra_revenue': 'Receita adicional planejada',
}


def install_schema(db):
    db.execute('''
        CREATE TABLE IF NOT EXISTS crisis_plans (
            id INTEGER PRIMARY KEY,
            name TEXT NOT NULL,
            due_on TEXT NOT NULL,
            notes TEXT NOT NULL,
            revenue INTEGER NOT NULL CHECK (revenue >= 0),
            essentials INTEGER NOT NULL CHECK (essentials >= 0),
            taxes INTEGER NOT NULL CHECK (taxes >= 0),
            installments INTEGER NOT NULL CHECK (installments >= 0),
            lost_revenue INTEGER NOT NULL CHECK (lost_revenue >= 0),
            extra_cost INTEGER NOT NULL CHECK (extra_cost >= 0),
            reductions INTEGER NOT NULL CHECK (reductions >= 0),
            extra_revenue INTEGER NOT NULL CHECK (extra_revenue >= 0),
            completed_on TEXT,
            request_key TEXT UNIQUE NOT NULL
        )
    ''')


def register_routes(app, get_db):
    @app.route('/planning/plano-de-crise', methods=['GET', 'POST'])
    def crisis_plans():
        db = get_db()
        today = date.today().isoformat()
        if request.method == 'POST':
            try:
                name = request.form.get('name', '').strip()
                notes = request.form.get('notes', '').strip()
                due = dated_value('due_on')
                if not 1 <= len(name) <= 100 or not 1 <= len(notes) <= 700:
                    raise ValueError('Informe um nome e descreva as ações em até 700 caracteres.')
                if due < today:
                    raise ValueError('Informe um prazo a partir de hoje.')
                amounts = {name: to_cents(request.form.get(name, '') or '0') for name in FIELDS}
                if amounts['lost_revenue'] > amounts['revenue'] or amounts['reductions'] > amounts['essentials'] + amounts['extra_cost']:
                    raise ValueError('Confira as perdas e os cortes em relação à receita e às despesas.')
                with db:
                    db.execute('''
                        INSERT INTO crisis_plans
                            (name, due_on, notes, revenue, essentials, taxes, installments, lost_revenue,
                             extra_cost, reductions, extra_revenue, request_key)
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?) ON CONFLICT (request_key) DO NOTHING
                    ''', (name, due, notes, *amounts.values(), request_key()))
                flash('Plano salvo neste espaço.', 'success')
            except ValueError as exc:
                flash(str(exc), 'error')
            return redirect(url_for('crisis_plans'))
        plans = db.execute('''
            SELECT *, revenue - essentials - taxes - installments AS base,
                   revenue - essentials - taxes - installments - lost_revenue - extra_cost AS stress,
                   revenue - essentials - taxes - installments - lost_revenue - extra_cost + reductions + extra_revenue AS adjusted
            FROM crisis_plans ORDER BY completed_on IS NOT NULL, due_on, id DESC
        ''').fetchall()
        return render_template('crisis_plans.html', plans=plans, fields=FIELDS, today=today, key=uuid4().hex)

    @app.post('/planning/plano-de-crise/<int:plan_id>/concluir')
    def finish_crisis_plan(plan_id):
        if not 1 <= plan_id <= 2**63 - 1:
            abort(404)
        db = get_db()
        with db:
            if not db.execute('''
                UPDATE crisis_plans SET completed_on = COALESCE(completed_on, ?) WHERE id = ?
            ''', (date.today().isoformat(), plan_id)).rowcount:
                abort(404)
        return redirect(url_for('crisis_plans'))
