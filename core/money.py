from decimal import Decimal, InvalidOperation, ROUND_HALF_UP


MAX_CENTS = 99_999_999_999_999


def to_cents(value, *, signed=False):
    try:
        number = Decimal(str(value).strip().replace(',', '.'))
        if not number.is_finite() or number.copy_abs() > Decimal(MAX_CENTS) / 100 or (number < 0 and not signed):
            raise ValueError
        return int((number * 100).to_integral_value(rounding=ROUND_HALF_UP))
    except (InvalidOperation, ValueError):
        raise ValueError('Informe um valor monetário válido.') from None


def reais(cents):
    return cents / 100


def tax_cents(gross, rate):
    tax = Decimal(gross) * max(Decimal(str(rate)), Decimal(0))
    return int(tax.to_integral_value(rounding=ROUND_HALF_UP))


def migrate_legacy_amounts(db):
    # Only fixed table and column names are interpolated into this migration.
    for table, amount_columns in (
        ('transactions', ('amount', 'expected_pf_tax')),
        ('expenses', ('amount',)),
    ):
        for column in amount_columns:
            if db.execute(
                f"SELECT 1 FROM {table} WHERE typeof({column}) NOT IN ('real', 'integer') OR abs({column}) > ? LIMIT 1",
                (reais(MAX_CENTS),),
            ).fetchone():
                raise ValueError(f'Valores fora da faixa monetária em {table}.{column}. Confira a base antes de migrar.')
            db.execute(
                f'UPDATE {table} SET {column}_cents = money_cents({column}) WHERE {column}_cents IS NULL'
            )
            db.execute(f'''
                CREATE TRIGGER IF NOT EXISTS set_{table}_{column}_cents AFTER INSERT ON {table}
                WHEN NEW.{column}_cents IS NULL
                BEGIN
                    UPDATE {table} SET {column}_cents = CAST(ROUND(NEW.{column} * 100) AS INTEGER) WHERE id = NEW.id;
                END
            ''')
    db.execute('''
        UPDATE transactions SET tax_rate_snapshot = (SELECT CAST(tax_rate AS TEXT) FROM services WHERE id = service_id)
        WHERE tax_rate_snapshot IS NULL
    ''')
    db.execute('''
        CREATE TRIGGER IF NOT EXISTS set_transaction_tax_snapshot AFTER INSERT ON transactions
        WHEN NEW.tax_rate_snapshot IS NULL
        BEGIN
            UPDATE transactions SET tax_rate_snapshot = (SELECT CAST(tax_rate AS TEXT) FROM services WHERE id = NEW.service_id)
            WHERE id = NEW.id;
        END
    ''')
