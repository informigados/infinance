from datetime import date
from pathlib import Path
from uuid import UUID, uuid4

from flask import abort, flash, redirect, render_template, request, url_for
from core.cash import assigned_account, dated_value, request_key
from core.money import reais, to_cents


WORKSPACE_KINDS = {'PF': 'Pessoal (PF)', 'PJ': 'Empresarial (PJ)'}
MEMBER_ROLES = {'viewer': 'Leitura', 'operator': 'Operação'}
TRANSFER_NATURES = {
    'aporte': 'Aporte', 'reembolso': 'Reembolso', 'pro_labore': 'Pró-labore registrado',
    'lucros': 'Distribuição de lucro registrada', 'mutuo': 'Mútuo',
}


def install_schema(db):
    db.execute('''
        CREATE TABLE IF NOT EXISTS workspaces (
            id TEXT PRIMARY KEY,
            name TEXT NOT NULL,
            kind TEXT NOT NULL CHECK (kind IN ('PF', 'PJ')),
            owner_id INTEGER NOT NULL REFERENCES users(id) ON DELETE RESTRICT
        )
    ''')
    db.execute('''
        CREATE TABLE IF NOT EXISTS workspace_members (
            workspace_id TEXT NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
            user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            role TEXT NOT NULL CHECK (role IN ('viewer', 'operator')),
            PRIMARY KEY (workspace_id, user_id)
        )
    ''')
    db.execute('CREATE INDEX IF NOT EXISTS idx_workspace_members_user ON workspace_members(user_id)')
    db.execute('''
        CREATE TABLE IF NOT EXISTS workspace_transfers (
            id INTEGER PRIMARY KEY,
            source_workspace TEXT NOT NULL REFERENCES workspaces(id),
            destination_workspace TEXT NOT NULL REFERENCES workspaces(id),
            source_account INTEGER NOT NULL,
            destination_account INTEGER NOT NULL,
            amount_cents INTEGER NOT NULL CHECK (typeof(amount_cents) = 'integer' AND amount_cents > 0),
            occurred_on TEXT NOT NULL,
            nature TEXT NOT NULL,
            reference TEXT NOT NULL,
            request_id TEXT NOT NULL UNIQUE,
            reverses_id INTEGER UNIQUE REFERENCES workspace_transfers(id),
            CHECK (source_workspace <> destination_workspace)
        )
    ''')
    db.execute('CREATE INDEX IF NOT EXISTS idx_workspace_transfer_source ON workspace_transfers(source_workspace, occurred_on)')
    db.execute('CREATE INDEX IF NOT EXISTS idx_workspace_transfer_destination ON workspace_transfers(destination_workspace, occurred_on)')


def transfer_adjustments(db, identifier, cutoff):
    return dict(db.execute('''
        WITH movements AS (
            SELECT source_account AS account_id, -amount_cents AS cents
            FROM workspace_transfers WHERE source_workspace = ? AND occurred_on <= ?
            UNION ALL
            SELECT destination_account, amount_cents
            FROM workspace_transfers WHERE destination_workspace = ? AND occurred_on <= ?
        )
        SELECT account_id, SUM(cents) FROM movements GROUP BY account_id
    ''', (identifier, cutoff, identifier, cutoff)))


def workspace_path(primary_database, identifier):
    try:
        if UUID(identifier).hex != identifier:
            raise ValueError
    except ValueError:
        abort(404)
    return Path(primary_database).resolve().parent / 'espacos' / f'{identifier}.db'


def accessible_workspaces(db, user_id):
    return db.execute('''
        SELECT w.*, CASE WHEN w.owner_id = ? THEN 'admin' ELSE m.role END AS role
        FROM workspaces w LEFT JOIN workspace_members m ON m.workspace_id = w.id AND m.user_id = ?
        WHERE w.owner_id = ? OR m.user_id IS NOT NULL
        ORDER BY w.name, w.id
    ''', (user_id, user_id, user_id)).fetchall()


def select_workspace(db, user_id, identifier):
    row = db.execute('''
        SELECT w.*, CASE WHEN w.owner_id = ? THEN 'admin' ELSE m.role END AS role
        FROM workspaces w LEFT JOIN workspace_members m ON m.workspace_id = w.id AND m.user_id = ?
        WHERE w.id = ? AND (w.owner_id = ? OR m.user_id IS NOT NULL)
    ''', (user_id, user_id, identifier, user_id)).fetchone()
    if row is None:
        abort(404)
    return row


def register_routes(app, primary_db, current_user, create_workspace, open_finance_db, account_balances):
    @app.route('/espacos', methods=['GET', 'POST'])
    def workspaces():
        db = primary_db()
        user_id = current_user()['id']
        if request.method == 'POST':
            name = request.form.get('name', '').strip()
            kind = request.form.get('kind', '')
            if not 1 <= len(name) <= 80 or kind not in WORKSPACE_KINDS:
                flash('Informe o nome e o tipo do espaço.', 'error')
            else:
                identifier = create_workspace(db, user_id, name, kind)
                flash('Espaço criado.', 'success')
                return redirect(url_for('dashboard', workspace_id=identifier))
        return render_template('workspaces.html', spaces=accessible_workspaces(db, user_id), kinds=WORKSPACE_KINDS)

    @app.route('/espacos/<workspace_id>/membros', methods=['GET', 'POST'])
    def workspace_members(workspace_id):
        db = primary_db()
        current_id = current_user()['id']
        space = select_workspace(db, current_id, workspace_id)
        if space['owner_id'] != current_id:
            abort(403)
        if request.method == 'POST':
            username = request.form.get('username', '').strip().lower()
            role = request.form.get('role', '')
            with db:
                member = db.execute(
                    'SELECT id FROM users WHERE username = ? AND is_approved = 1 AND id != ?', (username, current_id),
                ).fetchone()
                if member is None or role not in {*MEMBER_ROLES, 'remove'}:
                    flash('Selecione um usuário ativo e um nível de acesso válido.', 'error')
                elif role == 'remove':
                    db.execute('DELETE FROM workspace_members WHERE workspace_id = ? AND user_id = ?',
                               (space['id'], member['id']))
                    flash('Acesso removido.', 'success')
                else:
                    db.execute('''
                        INSERT INTO workspace_members (workspace_id, user_id, role) VALUES (?, ?, ?)
                        ON CONFLICT (workspace_id, user_id) DO UPDATE SET role = excluded.role
                    ''', (space['id'], member['id'], role))
                    flash('Acesso atualizado.', 'success')
            return redirect(url_for('workspace_members', workspace_id=space['id']))
        members = db.execute('''
            SELECT u.username, m.role FROM workspace_members m JOIN users u ON u.id = m.user_id
            WHERE m.workspace_id = ? ORDER BY u.username
        ''', (space['id'],)).fetchall()
        return render_template('workspace_members.html', space=space, members=members, roles=MEMBER_ROLES)

    @app.route('/espacos/transferencias', methods=['GET', 'POST'])
    def workspace_transfers():
        db = primary_db()
        user_id = current_user()['id']
        owned = {row['id']: row for row in db.execute(
            'SELECT * FROM workspaces WHERE owner_id = ? ORDER BY name, id', (user_id,),
        )}
        today = date.today()
        if request.method == 'POST':
            try:
                occurred_on = dated_value('occurred_on', latest=today)
                amount = to_cents(request.form.get('amount', ''))
                nature = request.form.get('nature')
                reference = request.form.get('reference', '').strip()
                source, _, source_account = request.form.get('source', '').partition(':')
                destination, _, destination_account = request.form.get('destination', '').partition(':')
                if source not in owned or destination not in owned:
                    abort(404)
                if source == destination or amount <= 0 or nature not in TRANSFER_NATURES or not 1 <= len(reference) <= 240:
                    raise ValueError('Informe espaços diferentes, valor, natureza e referência da transferência.')
                with open_finance_db(source) as source_db, open_finance_db(destination) as destination_db:
                    source_id = assigned_account(source_db, source_account, occurred_on)
                    destination_id = assigned_account(destination_db, destination_account, occurred_on)
                if not source_id or not destination_id:
                    raise ValueError('Selecione as duas contas da transferência.')
                with db:
                    db.execute('''
                        INSERT INTO workspace_transfers (source_workspace, destination_workspace, source_account,
                            destination_account, amount_cents, occurred_on, nature, reference, request_id)
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?) ON CONFLICT (request_id) DO NOTHING
                    ''', (source, destination, source_id, destination_id, amount, occurred_on, nature, reference, request_key()))
                flash('Transferência registrada.', 'success')
            except ValueError as exc:
                flash(str(exc), 'error')
            return redirect(url_for('workspace_transfers'))
        options = []
        total = 0
        for space in owned.values():
            with open_finance_db(space['id']) as space_db:
                rows = account_balances(space_db, today.isoformat(), workspace_id=space['id'])
            options.append((space, rows))
            total += sum(row['balance_cents'] for row in rows)
        history = db.execute('''
            SELECT t.*, a.name AS origin, b.name AS destination,
                   EXISTS (SELECT 1 FROM workspace_transfers r WHERE r.reverses_id = t.id) AS reversed
            FROM workspace_transfers t JOIN workspaces a ON a.id = t.source_workspace
            JOIN workspaces b ON b.id = t.destination_workspace
            WHERE a.owner_id = ? AND b.owner_id = ? ORDER BY t.occurred_on DESC, t.id DESC LIMIT 100
        ''', (user_id, user_id)).fetchall()
        return render_template(
            'workspace_transfers.html', options=options, balance=reais(total), history=history, natures=TRANSFER_NATURES,
            today=today.isoformat(), request_id=uuid4().hex,
        )

    @app.post('/espacos/transferencias/<int:transfer_id>/estornar')
    def reverse_workspace_transfer(transfer_id):
        if not 1 <= transfer_id <= 2**63 - 1:
            abort(404)
        db = primary_db()
        user_id = current_user()['id']
        with db:
            result = db.execute('''
                INSERT INTO workspace_transfers (source_workspace, destination_workspace, source_account,
                    destination_account, amount_cents, occurred_on, nature, reference, request_id, reverses_id)
                SELECT t.destination_workspace, t.source_workspace, t.destination_account, t.source_account,
                       t.amount_cents, max(t.occurred_on, ?), t.nature, 'Estorno da transferência', ?, t.id
                FROM workspace_transfers t JOIN workspaces a ON a.id = t.source_workspace
                JOIN workspaces b ON b.id = t.destination_workspace
                WHERE t.id = ? AND t.reverses_id IS NULL AND a.owner_id = ? AND b.owner_id = ?
                ON CONFLICT (reverses_id) DO NOTHING
            ''', (date.today().isoformat(), uuid4().hex, transfer_id, user_id, user_id))
        if result.rowcount:
            flash('Estorno registrado.', 'success')
        return redirect(url_for('workspace_transfers'))
