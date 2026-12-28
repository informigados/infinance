import re
from datetime import date, datetime, timedelta, timezone
from uuid import uuid4

from flask import Response, abort, current_app, flash, redirect, render_template, request, url_for

from core.cash import category_spending
from core.commitments import KINDS, forecast_cents, rows_for


STATES = {'open': 'Em aberto', 'planned': 'Planejado', 'done': 'Concluído', 'ignored': 'Ignorado'}
HORIZONS = {7, 14, 30}


def install_schema(db):
    db.execute('''
        CREATE TABLE IF NOT EXISTS alert_actions (
            id INTEGER PRIMARY KEY,
            alert_key TEXT NOT NULL,
            title TEXT NOT NULL,
            reference_period TEXT NOT NULL,
            severity TEXT NOT NULL CHECK (severity IN ('attention', 'urgent')),
            evidence_cents INTEGER NOT NULL,
            action TEXT NOT NULL CHECK (action IN ('open', 'planned', 'done', 'ignored')),
            note TEXT NOT NULL,
            actor_id INTEGER NOT NULL,
            recorded_at TEXT NOT NULL
        )
    ''')
    db.execute('CREATE INDEX IF NOT EXISTS idx_alert_actions_key ON alert_actions(alert_key, id DESC)')
    db.execute('''
        CREATE TABLE IF NOT EXISTS calendar_identity (
            singleton INTEGER PRIMARY KEY CHECK (singleton = 1),
            uid TEXT NOT NULL
        )
    ''')
    db.execute('INSERT OR IGNORE INTO calendar_identity VALUES (1, ?)', (uuid4().hex,))


def current_alerts(db, categories, month_range, account_balances, today, horizon):
    alerts = []
    pending = rows_for(db, pending_only=True)
    cutoff = (today + timedelta(days=horizon)).isoformat()
    for item in pending:
        due = item['due_on']
        if due > cutoff:
            continue
        late = due < today.isoformat()
        phase = 'late' if late else 'due'
        direction = KINDS[item['kind']].lower()
        alerts.append({
            'key': f'commitment:{item["id"]}:{due}:{phase}', 'title': f'{item["label"]} · {direction}',
            'period': due, 'severity': 'urgent' if late else 'attention', 'amount': item['remaining_cents'],
            'formula': 'Valor original menos liquidações sem estorno. A data é o vencimento do compromisso.',
            'suggestion': 'Confira a baixa ou defina uma ação para o vencimento.',
            'url': url_for('commitment_detail', commitment_id=item['id']),
        })

    month = today.isoformat()[:7]
    start, end = month_range(month)
    spending = category_spending(db, start, end)
    for category, limit in db.execute('SELECT category, limit_cents FROM expense_budgets WHERE month = ?', (month,)):
        excess = spending.get(category, 0) - limit
        if excess > 0:
            alerts.append({
                'key': f'budget:{month}:{category}', 'title': f'Orçamento excedido · {categories.get(category, category)}',
                'period': month, 'severity': 'attention', 'amount': excess,
                'formula': 'Despesas registradas mais liquidações operacionais líquidas de estornos, menos o limite da categoria.',
                'suggestion': 'Confira a categoria e o limite do mês.',
                'url': url_for('expense_budget', month=month),
            })

    revenue = db.execute('''
        SELECT t.client_id, c.name, SUM(t.amount_cents) AS cents, COUNT(*) AS receipts
        FROM transactions t JOIN clients c ON c.id = t.client_id
        WHERE t.status = 'recebido' AND t.date_received >= ? AND t.date_received <= ?
        GROUP BY t.client_id ORDER BY cents DESC, t.client_id
    ''', (start, today.isoformat())).fetchall()
    total = sum(row['cents'] for row in revenue)
    if total > 0 and sum(row['receipts'] for row in revenue) >= 3:
        largest = revenue[0]
        if largest['cents'] * 2 >= total:
            basis_points = (largest['cents'] * 10000 + total // 2) // total
            percentage = f'{basis_points // 100},{basis_points % 100:02d}%'
            alerts.append({
                'key': f'concentration:{month}:{largest["client_id"]}',
                'title': f'Concentração de receita · {largest["name"]}', 'period': month,
                'severity': 'attention', 'amount': largest['cents'],
                'formula': f'Recebido do maior cliente ÷ recebido no mês até hoje = {percentage}. Regra a partir de 50% e três entradas.',
                'suggestion': 'Confira a distribuição dos recebimentos e os contratos com este cliente.',
                'url': url_for('transactions', month=month, q=largest['name']),
            })

    accounts = account_balances(db, today.isoformat())
    if accounts:
        opening = sum(account['balance_cents'] for account in accounts)
        for since, _, balance in forecast_cents(pending, today, opening, 'weeks'):
            if balance < 0:
                alerts.append({
                    'key': f'cash:{month}', 'title': 'Saldo projetado negativo', 'period': since,
                    'severity': 'urgent', 'amount': balance,
                    'formula': 'Saldo registrado hoje mais recebíveis em aberto, menos pagamentos em aberto até a semana indicada.',
                    'suggestion': 'Confira se os valores e vencimentos informados correspondem ao previsto.',
                    'url': url_for('commitments', period='weeks'),
                })
                break

    return sorted(alerts, key=lambda item: (item['severity'] != 'urgent', item['period'], item['key']))


def resolve_states(db):
    return {row['alert_key']: row for row in db.execute('''
        SELECT a.* FROM alert_actions a
        JOIN (SELECT MAX(id) AS id FROM alert_actions GROUP BY alert_key) latest ON a.id = latest.id
    ''')}


def calendar_rows(db, month, month_range, *, include_all=False):
    start, end = month_range(month)
    return [
        row for row in rows_for(db, pending_only=not include_all) if start <= row['due_on'] < end
    ]


def ical_text(value):
    lines = re.split(r'\r\n?|\n', value)
    return '\\n'.join(
        re.sub(r'[\x00-\x1f\x7f]', '', line).replace('\\', '\\\\').replace(';', '\\;').replace(',', '\\,')
        for line in lines
    )


def fold_line(line):
    parts = []
    part = ''
    octets = 0
    for char in line:
        length = len(char.encode('utf-8'))
        if octets + length > 75:
            parts.append(part)
            part, octets = ' ', 1
        part += char
        octets += length
    return '\r\n'.join([*parts, part])


def render_calendar(rows, calendar_id, now):
    stamp = now.astimezone(timezone.utc).strftime('%Y%m%dT%H%M%SZ')
    lines = ['BEGIN:VCALENDAR', 'VERSION:2.0', 'PRODID:-//INFinance//Agenda//PT-BR', 'CALSCALE:GREGORIAN']
    for row in rows:
        title = ical_text(f'{KINDS[row["kind"]]} · {row["label"]}')
        lines.extend([
            'BEGIN:VEVENT', f'UID:{calendar_id}-{row["id"]}@infinance.local', f'DTSTAMP:{stamp}',
            'DTSTART;VALUE=DATE:' + row['due_on'].replace('-', ''), f'SUMMARY:{title}',
            'BEGIN:VALARM', 'ACTION:DISPLAY', 'TRIGGER:-P1D', f'DESCRIPTION:{title}',
            'END:VALARM', 'END:VEVENT',
        ])
    lines.append('END:VCALENDAR')
    return '\r\n'.join(fold_line(line) for line in lines) + '\r\n'


def has_due_commitments(db, today):
    tomorrow = (today + timedelta(days=1)).isoformat()
    return any(row['due_on'] <= tomorrow for row in rows_for(db, pending_only=True))


def register_routes(app, get_db, current_user, categories, parse_month, month_range, account_balances):
    @app.route('/alertas', methods=['GET', 'POST'])
    def financial_alerts():
        db = get_db()
        today = date.today()
        horizon = request.values.get('horizon', default=7, type=int)
        horizon = horizon if horizon in HORIZONS else 7
        if request.method == 'POST':
            key = request.form.get('alert_key', '')
            action = request.form.get('action', '')
            note = request.form.get('note', '').strip()
            if action not in STATES or len(note) > 300 or (action == 'planned' and not note):
                flash('Informe um estado válido. Para planejar, descreva a próxima ação em até 300 caracteres.', 'error')
            else:
                with db:
                    db.execute('BEGIN IMMEDIATE')
                    alerts = current_alerts(db, categories, month_range, account_balances, today, horizon)
                    item = next((item for item in alerts if item['key'] == key), None)
                    latest = db.execute(
                        'SELECT * FROM alert_actions WHERE alert_key = ? ORDER BY id DESC LIMIT 1',
                        (key,),
                    ).fetchone()
                    if item is None:
                        if latest is None or latest['action'] != 'planned' or action != 'done':
                            abort(404)
                        item = {'title': latest['title'], 'period': latest['reference_period'],
                                'severity': latest['severity'], 'amount': latest['evidence_cents']}
                    if latest is None or (latest['action'], latest['note']) != (action, note):
                        db.execute('''
                            INSERT INTO alert_actions (alert_key, title, reference_period, severity,
                                evidence_cents, action, note, actor_id, recorded_at)
                            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                        ''', (key, item['title'], item['period'], item['severity'], item['amount'],
                              action, note, current_user()['id'], datetime.now().isoformat(timespec='seconds')))
                flash('Ação registrada.', 'success')
            return redirect(url_for('financial_alerts', horizon=horizon, show=request.form.get('show', '')))
        show_all = request.args.get('show') == 'all'
        latest = resolve_states(db)
        states = {key: row['action'] for key, row in latest.items()}
        alerts = current_alerts(db, categories, month_range, account_balances, today, max(HORIZONS))
        cutoff = (today + timedelta(days=horizon)).isoformat()
        visible = [
            item for item in alerts
            if (show_all or states.get(item['key'], 'open') not in {'done', 'ignored'})
            and (not item['key'].startswith('commitment:') or item['period'] <= cutoff)
        ]
        all_keys = {item['key'] for item in alerts}
        follow_up = [row for key, row in latest.items() if key not in all_keys and row['action'] == 'planned']
        history = db.execute('SELECT * FROM alert_actions ORDER BY id DESC LIMIT 100').fetchall()
        return render_template('alerts.html', alerts=visible, states=states, state_labels=STATES, history=history,
                               horizon=horizon, horizons=sorted(HORIZONS), show_all=show_all,
                               follow_up=follow_up, latest=latest)

    @app.get('/agenda')
    def financial_calendar():
        month = parse_month(request.args.get('month', ''))
        include_all = request.args.get('show') == 'all'
        return render_template(
            'financial_calendar.html', rows=calendar_rows(get_db(), month, month_range, include_all=include_all),
            month=month, include_all=include_all, kinds=KINDS,
        )

    @app.get('/agenda/lembrete')
    def desktop_reminder():
        if not current_app.config['INFINANCE_DESKTOP']:
            abort(404)
        db = get_db()
        scope = db.execute('SELECT uid FROM calendar_identity WHERE singleton = 1').fetchone()['uid']
        return {'pending': has_due_commitments(db, date.today()), 'scope': scope, 'user': current_user()['id']}

    @app.get('/agenda.ics')
    def export_financial_calendar():
        month = parse_month(request.args.get('month', ''))
        db = get_db()
        calendar_id = db.execute('SELECT uid FROM calendar_identity WHERE singleton = 1').fetchone()[0]
        contents = render_calendar(calendar_rows(db, month, month_range), calendar_id, datetime.now(timezone.utc))
        return Response(contents, content_type='text/calendar; charset=utf-8', headers={
            'Content-Disposition': f'attachment; filename="infinance-agenda-{month}.ics"',
        })
