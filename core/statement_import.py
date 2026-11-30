import csv
import io
import re
from datetime import date, datetime
from html import unescape

from flask import abort, flash, redirect, render_template, request, url_for

from core.cash import assigned_account
from core.money import to_cents


def install_schema(db):
    db.execute('''
        CREATE TABLE IF NOT EXISTS statement_batches (
            id INTEGER PRIMARY KEY,
            cash_account_id INTEGER NOT NULL REFERENCES cash_accounts(id),
            state TEXT NOT NULL DEFAULT 'preview' CHECK (state IN ('preview', 'confirmed', 'reversed')),
            imported_at TEXT NOT NULL
        )
    ''')
    db.execute('''
        CREATE TABLE IF NOT EXISTS statement_preview (
            id INTEGER PRIMARY KEY,
            batch_id INTEGER NOT NULL REFERENCES statement_batches(id),
            bank_reference TEXT NOT NULL,
            date_posted TEXT NOT NULL,
            description TEXT NOT NULL,
            amount_cents INTEGER NOT NULL CHECK (typeof(amount_cents) = 'integer' AND amount_cents <> 0),
            UNIQUE (batch_id, bank_reference)
        )
    ''')
    db.execute('''
        CREATE TABLE IF NOT EXISTS statement_entries (
            id INTEGER PRIMARY KEY,
            batch_id INTEGER NOT NULL REFERENCES statement_batches(id),
            cash_account_id INTEGER NOT NULL REFERENCES cash_accounts(id),
            bank_reference TEXT NOT NULL,
            date_posted TEXT NOT NULL,
            description TEXT NOT NULL,
            amount_cents INTEGER NOT NULL CHECK (typeof(amount_cents) = 'integer' AND amount_cents <> 0),
            matched_movement TEXT UNIQUE,
            UNIQUE (cash_account_id, bank_reference)
        )
    ''')
    db.execute('CREATE INDEX IF NOT EXISTS idx_statement_entries_batch ON statement_entries(batch_id)')


def parse_statement(raw, column_map, delimiter):
    if delimiter not in {',', ';', '\t'}:
        raise ValueError('Selecione um separador válido.')
    if len(set(column_map.values())) != len(column_map) or not all(column_map.values()):
        raise ValueError('Informe quatro colunas diferentes do extrato.')
    rows = csv.DictReader(io.StringIO(raw.decode('utf-8-sig')), delimiter=delimiter, strict=True)
    if not rows.fieldnames or len(set(rows.fieldnames)) != len(rows.fieldnames) or not set(column_map.values()) <= set(rows.fieldnames):
        raise ValueError('Os cabeçalhos do CSV não correspondem às colunas informadas.')
    seen = set()
    result = []
    for index, row in enumerate(rows, 2):
        if index > 501:
            raise ValueError('O extrato pode conter até 500 registros por envio.')
        if None in row or any(row[name] is None for name in column_map.values()):
            raise ValueError(f'Confira o número de colunas na linha {index}.')
        reference, raw_date, description, raw_amount = (row[column_map[key]].strip() for key in ('reference', 'date', 'description', 'amount'))
        try:
            posted_on = datetime.strptime(raw_date, '%d/%m/%Y').date() if '/' in raw_date else date.fromisoformat(raw_date)
            amount = to_cents(raw_amount, signed=True)
            if not amount or not 1 <= len(reference) <= 160 or len(description) > 240 or reference in seen:
                raise ValueError
        except ValueError:
            raise ValueError(f'Confira data, descrição, valor e referência única na linha {index}.') from None
        seen.add(reference)
        result.append((reference, posted_on.isoformat(), description, amount))
    if not result:
        raise ValueError('O CSV não contém registros para conferência.')
    return result


def parse_ofx(raw):
    header = raw[:512].upper()
    charset = re.search(rb'CHARSET\s*:\s*([A-Z0-9_-]+)|ENCODING\s*=\s*["\']([^"\']+)', header)
    declared = next((value for value in charset.groups() if value), b'UTF-8') if charset else b'UTF-8'
    encodings = {
        b'UTF-8': 'utf-8-sig', b'UNICODE': 'utf-8-sig', b'1252': 'cp1252', b'WINDOWS-1252': 'cp1252',
        b'ISO-8859-1': 'iso-8859-1', b'8859-1': 'iso-8859-1', b'USASCII': 'ascii', b'US-ASCII': 'ascii',
    }
    if declared not in encodings:
        raise ValueError('A codificação do OFX não é reconhecida.')
    document = raw.decode(encodings[declared])
    if re.search(r'<!\s*(DOCTYPE|ENTITY)\b', document, re.IGNORECASE):
        raise ValueError('O OFX contém uma declaração fora do formato de extrato aceito.')
    if not re.search(r'<OFX\s*>', document, re.IGNORECASE) or not re.search(r'</OFX\s*>\s*$', document, re.IGNORECASE):
        raise ValueError('Confira a abertura e o fechamento do documento OFX.')
    statements = list(re.finditer(r'<(/?)STMTRS\s*>', document, re.IGNORECASE))
    if len(statements) != 2 or statements[0][1] or not statements[1][1]:
        raise ValueError('Escolha um OFX bancário com um único extrato.')
    statement = document[statements[0].end():statements[1].start()]

    def field(name, block):
        match = re.search(fr'<{name}\s*>([^<\r\n]*)', block, re.IGNORECASE)
        return unescape(match[1].strip()) if match else ''

    if field('CURDEF', statement).upper() != 'BRL':
        raise ValueError('Selecione um extrato em reais (BRL).')
    tags = list(re.finditer(r'<(/?)STMTTRN\s*>', statement, re.IGNORECASE))
    if not tags or len(tags) > 1000 or len(tags) % 2:
        raise ValueError('O extrato OFX deve conter de 1 a 500 transações completas.')
    result = []
    seen = set()
    for index, (start, end) in enumerate(zip(tags[::2], tags[1::2]), start=1):
        if start[1] or not end[1]:
            raise ValueError('O OFX contém transações incompletas ou aninhadas.')
        block = statement[start.end():end.start()]
        if field('CORRECTFITID', block) or field('CORRECTACTION', block):
            raise ValueError('O extrato contém correções bancárias. Confira-as no banco antes de importar.')
        reference = field('FITID', block)
        try:
            timestamp = field('DTPOSTED', block)[:8]
            if not re.fullmatch(r'[0-9]{8}', timestamp):
                raise ValueError
            day = datetime.strptime(timestamp, '%Y%m%d').date()
            amount = to_cents(field('TRNAMT', block), signed=True)
            if not amount or not 1 <= len(reference) <= 160 or reference in seen:
                raise ValueError
        except ValueError:
            raise ValueError(f'Confira a referência, a data e o valor do movimento OFX {index}.') from None
        description = ' · '.join(value for value in (field('NAME', block), field('MEMO', block)) if value)
        result.append((reference, day.isoformat(), description[:240], amount))
        seen.add(reference)
    return result


def matching_movements(db, entry):
    day = entry['date_posted']
    account = entry['cash_account_id']
    cents = entry['amount_cents']
    return db.execute('''
        WITH possible AS (
            SELECT 'expense:' || id AS key, description AS label, -amount_cents AS cents
            FROM expenses WHERE cash_account_id = ? AND date_incurred = ?
            UNION ALL
            SELECT 'receipt:' || id, 'Entrada #' || id, amount_cents
            FROM transactions WHERE cash_account_id = ? AND date_received = ? AND status = 'recebido'
            UNION ALL
            SELECT 'payment:' || p.id, c.label, CASE c.kind WHEN 'receivable' THEN p.amount_cents ELSE -p.amount_cents END
            FROM commitment_payments p JOIN commitments c ON c.id = p.commitment_id
            WHERE p.cash_account_id = ? AND p.paid_on = ? AND p.reversed_on IS NULL
            UNION ALL
            SELECT 'transfer:' || id || ':out', 'Transferência enviada #' || id, -amount_cents
            FROM cash_transfers WHERE source_id = ? AND occurred_on = ?
            UNION ALL
            SELECT 'transfer:' || id || ':in', 'Transferência recebida #' || id, amount_cents
            FROM cash_transfers WHERE destination_id = ? AND occurred_on = ?
        )
        SELECT * FROM possible WHERE cents = ? AND NOT EXISTS (
            SELECT 1 FROM statement_entries e WHERE e.matched_movement = possible.key AND e.id <> ?
        ) ORDER BY label, key
    ''', (account, day) * 5 + (cents, entry['id'])).fetchall()


def get_batch(db, batch_id):
    if not 1 <= batch_id <= 2**63 - 1:
        abort(404)
    row = db.execute('''
        SELECT b.*, a.name AS account FROM statement_batches b JOIN cash_accounts a ON a.id = b.cash_account_id
        WHERE b.id = ?
    ''', (batch_id,)).fetchone()
    if row is None:
        abort(404)
    return row


def register_routes(app, get_db, accounts):
    @app.route('/conciliacao', methods=['GET', 'POST'])
    def bank_statements():
        db = get_db()
        if request.method == 'POST':
            try:
                upload = request.files.get('csv')
                if upload is None:
                    raise ValueError('Selecione um arquivo CSV ou OFX.')
                raw = upload.read()
                if request.form.get('format', 'csv') == 'ofx':
                    data = parse_ofx(raw)
                else:
                    data = parse_statement(
                        raw, {key: request.form.get(key + '_column', '').strip()
                              for key in ('reference', 'date', 'description', 'amount')},
                        '\t' if request.form.get('delimiter') == 'tab' else request.form.get('delimiter', ''),
                    )
                raw_account = request.form.get('cash_account_id')
                account_id = assigned_account(db, raw_account, min(row[1] for row in data))
                if not account_id:
                    raise ValueError('Selecione a conta do extrato.')
                with db:
                    batch = db.execute(
                        'INSERT INTO statement_batches (cash_account_id, imported_at) VALUES (?, ?)',
                        (account_id, datetime.now().isoformat(timespec='seconds')),
                    )
                    db.executemany('''
                        INSERT INTO statement_preview (batch_id, bank_reference, date_posted, description, amount_cents)
                        VALUES (?, ?, ?, ?, ?)
                    ''', ((batch.lastrowid, *row) for row in data))
                return redirect(url_for('statement_batch', batch_id=batch.lastrowid))
            except (UnicodeError, csv.Error):
                flash('Confira o formato e a codificação informados pelo banco.', 'error')
            except ValueError as exc:
                flash(str(exc), 'error')
            return redirect(url_for('bank_statements'))
        batches = db.execute('''
            SELECT b.*, a.name AS account FROM statement_batches b JOIN cash_accounts a ON a.id = b.cash_account_id
            ORDER BY b.id DESC LIMIT 100
        ''').fetchall()
        return render_template('statements.html', accounts=accounts(db), batches=batches)

    @app.route('/conciliacao/<int:batch_id>', methods=['GET', 'POST'])
    def statement_batch(batch_id):
        db = get_db()
        if request.method == 'POST':
            with db:
                db.execute('BEGIN IMMEDIATE')
                batch = get_batch(db, batch_id)
                action = request.form.get('action')
                if action == 'confirm' and batch['state'] == 'preview':
                    cursor = db.execute('''
                        INSERT INTO statement_entries (batch_id, cash_account_id, bank_reference, date_posted, description, amount_cents)
                        SELECT batch_id, ?, bank_reference, date_posted, description, amount_cents
                        FROM statement_preview WHERE batch_id = ?
                        ON CONFLICT (cash_account_id, bank_reference) DO NOTHING
                    ''', (batch['cash_account_id'], batch_id))
                    db.execute("UPDATE statement_batches SET state = 'confirmed' WHERE id = ?", (batch_id,))
                    flash(f'{cursor.rowcount} registro(s) novo(s) importado(s). Referências já importadas foram preservadas.', 'success')
                elif action == 'reverse' and batch['state'] != 'reversed':
                    db.execute('DELETE FROM statement_entries WHERE batch_id = ?', (batch_id,))
                    db.execute("UPDATE statement_batches SET state = 'reversed' WHERE id = ?", (batch_id,))
                    flash('Lote retirado da conciliação.', 'success')
            return redirect(url_for('statement_batch', batch_id=batch_id))
        batch = get_batch(db, batch_id)
        preview = db.execute('''
            SELECT p.*, EXISTS (
                SELECT 1 FROM statement_entries e WHERE e.cash_account_id = ? AND e.bank_reference = p.bank_reference
            ) AS duplicate FROM statement_preview p WHERE p.batch_id = ? ORDER BY p.id
        ''', (batch['cash_account_id'], batch_id)).fetchall()
        entries = db.execute('SELECT * FROM statement_entries WHERE batch_id = ? ORDER BY id', (batch_id,)).fetchall()
        return render_template('statement_batch.html', batch=batch, preview=preview, entries=entries)

    @app.route('/conciliacao/<int:batch_id>/item/<int:entry_id>', methods=['GET', 'POST'])
    def reconcile_statement(batch_id, entry_id):
        db = get_db()
        batch = get_batch(db, batch_id)
        if not 1 <= entry_id <= 2**63 - 1:
            abort(404)
        entry = db.execute('SELECT * FROM statement_entries WHERE batch_id = ? AND id = ?', (batch_id, entry_id)).fetchone()
        if entry is None:
            abort(404)
        if request.method == 'POST':
            selected = request.form.get('movement')
            with db:
                db.execute('BEGIN IMMEDIATE')
                if selected == '' or any(row['key'] == selected for row in matching_movements(db, entry)):
                    db.execute('UPDATE statement_entries SET matched_movement = ? WHERE id = ? AND batch_id = ?',
                               (selected or None, entry_id, batch_id))
                    flash('Conciliação atualizada.', 'success')
                else:
                    flash('O lançamento selecionado não está disponível para esta linha.', 'error')
            return redirect(url_for('reconcile_statement', batch_id=batch_id, entry_id=entry_id))
        return render_template('statement_match.html', batch=batch, entry=entry, candidates=matching_movements(db, entry))
