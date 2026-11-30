from decimal import Decimal, InvalidOperation, ROUND_HALF_UP


CENT = Decimal('0.01')


def parse_number(value):
    try:
        number = Decimal(value.strip().replace(',', '.'))
    except InvalidOperation:
        raise ValueError('Informe um número válido em cada campo.') from None
    if not number.is_finite() or not 0 <= number <= 999_999_999_999:
        raise ValueError('Informe valores finitos, positivos ou iguais a zero.')
    return number.quantize(CENT, rounding=ROUND_HALF_UP)


def recovery_scenario(recurring, additional, essentials, installments, taxes):
    revenue = recurring + additional
    before_debt = revenue - essentials - taxes
    balance = before_debt - installments
    return {'revenue': revenue, 'before_debt': before_debt, 'balance': balance, 'gap': max(-balance, Decimal(0))}


def service_price(hours, hourly_cost, extra_costs, tax_percent, margin_percent):
    retained_share = 1 - (tax_percent + margin_percent) / 100
    if retained_share <= 0:
        raise ValueError('A soma dos tributos e da margem deve ser inferior a 100%.')
    cost = (hours * hourly_cost + extra_costs).quantize(CENT, rounding=ROUND_HALF_UP)
    if cost <= 0:
        raise ValueError('Informe o custo do trabalho ou outros custos do serviço.')
    price = (cost / retained_share).quantize(CENT, rounding=ROUND_HALF_UP)
    return {'cost': cost, 'price': price}
