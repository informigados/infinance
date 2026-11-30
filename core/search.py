from unicodedata import category, normalize

from flask import render_template, request


def searchable(text):
    return ''.join(char for char in normalize('NFKD', text.casefold()) if category(char) != 'Mn')


# Result labels, route arguments and SQL are defined here. Only the search term comes from the request.
COLLECTIONS = (
    ('Clientes', 'edit_client', 'client_id', '''
        SELECT id, name AS title, person_type AS detail FROM clients
        WHERE instr(searchable(name), ?) > 0 ORDER BY id DESC LIMIT 9
    '''),
    ('Serviços', 'edit_service', 'service_id', '''
        SELECT id, name AS title, cnae AS detail FROM services
        WHERE instr(searchable(name || ' ' || COALESCE(cnae, '')), ?) > 0 ORDER BY id DESC LIMIT 9
    '''),
    ('Entradas', 'edit_transaction', 'transaction_id', '''
        SELECT t.id, c.name || ' · ' || s.name AS title, t.date_received AS detail
        FROM transactions t JOIN clients c ON c.id = t.client_id JOIN services s ON s.id = t.service_id
        WHERE instr(searchable(c.name || ' ' || s.name || ' ' || COALESCE(t.invoice_number, '')), ?) > 0
        ORDER BY t.id DESC LIMIT 9
    '''),
    ('Despesas', 'edit_expense', 'expense_id', '''
        SELECT id, description AS title, date_incurred AS detail FROM expenses
        WHERE instr(searchable(description), ?) > 0 ORDER BY id DESC LIMIT 9
    '''),
    ('Compromissos', 'commitment_detail', 'commitment_id', '''
        SELECT c.id, c.label AS title, c.due_on AS detail FROM commitments c
        LEFT JOIN commitment_cancellations x ON x.commitment_id = c.id
        LEFT JOIN card_purchases p ON p.id = c.card_purchase_id
        WHERE x.commitment_id IS NULL AND p.voided_on IS NULL AND instr(searchable(c.label), ?) > 0
        ORDER BY c.id DESC LIMIT 9
    '''),
    ('Contratos', 'contract_detail', 'contract_id', '''
        SELECT id, name AS title, client_name AS detail FROM commercial_contracts
        WHERE instr(searchable(name || ' ' || client_name), ?) > 0 ORDER BY id DESC LIMIT 9
    '''),
    ('Dívidas', 'debt_detail', 'debt_id', '''
        SELECT id, label AS title, creditor AS detail FROM debts
        WHERE instr(searchable(label || ' ' || creditor), ?) > 0 ORDER BY id DESC LIMIT 9
    '''),
)


def register_routes(app, get_db):
    @app.get('/busca')
    def finance_search():
        query = request.args.get('q', '').strip()[:80]
        term = searchable(query).strip()
        groups = []
        if len(term) >= 2:
            db = get_db()
            db.create_function('searchable', 1, searchable, deterministic=True)
            for label, endpoint, id_param, sql in COLLECTIONS:
                rows = db.execute(sql, (term,)).fetchall()
                if rows:
                    groups.append((label, endpoint, id_param, rows[:8], len(rows) > 8))
        return render_template('finance_search.html', query=query, groups=groups, searched=len(term) >= 2)
