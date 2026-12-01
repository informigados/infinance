from decimal import Decimal, InvalidOperation, ROUND_HALF_UP


CENT = Decimal('0.01')


def parse_number(value, *, signed=False):
    try:
        number = Decimal(value.strip().replace(',', '.'))
    except InvalidOperation:
        raise ValueError('Informe um número válido em cada campo.') from None
    if not number.is_finite() or number.copy_abs() > 999_999_999_999 or (number < 0 and not signed):
        raise ValueError('Informe valores numéricos dentro da faixa do simulador.')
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


def project_investment(initial, contribution, months, monthly_return, monthly_inflation):
    if months != months.to_integral_value() or not 1 <= months <= 600:
        raise ValueError('Informe um prazo de 1 a 600 meses inteiros.')
    if not -100 <= monthly_return <= 25 or not 0 <= monthly_inflation <= 25:
        raise ValueError('Informe retorno entre -100% e 25% e inflação entre 0% e 25% ao mês.')
    balance = initial
    for _ in range(int(months)):
        balance = balance * (1 + monthly_return / 100) + contribution
        if balance > Decimal('1e15'):
            raise ValueError('O cenário excede o limite de valores do simulador.')
    contributed = initial + contribution * months
    inflation_factor = (1 + monthly_inflation / 100) ** int(months)
    return {
        'contributed': contributed,
        'nominal': balance.quantize(CENT, rounding=ROUND_HALF_UP),
        'real': (balance / inflation_factor).quantize(CENT, rounding=ROUND_HALF_UP),
        'growth': (balance - contributed).quantize(CENT, rounding=ROUND_HALF_UP),
    }


def compare_debt_payment(balance, interest, installment, extra_payment, free_cash, minimum_reserve):
    if balance <= 0 or installment <= 0 or extra_payment > balance or interest > 100:
        raise ValueError('Confira o saldo, a parcela, a antecipação e a taxa mensal informada.')

    def schedule(initial):
        principal = initial
        total_interest = Decimal(0)
        for month in range(601):
            if principal == 0:
                return month, total_interest
            accrued = (principal * interest / 100).quantize(CENT, rounding=ROUND_HALF_UP)
            if installment <= accrued:
                raise ValueError('A parcela informada não reduz o principal.')
            total_interest += accrued
            principal = max(principal + accrued - installment, Decimal(0))
        raise ValueError('O prazo simulado excede 600 meses.')

    normal_months, normal_interest = schedule(balance)
    early_months, early_interest = schedule(balance - extra_payment)
    return {
        'normal_months': normal_months, 'early_months': early_months,
        'normal_total': balance + normal_interest, 'early_total': balance + early_interest,
        'interest_savings': normal_interest - early_interest,
        'cash_after': free_cash - extra_payment,
        'reserve_gap': max(minimum_reserve - (free_cash - extra_payment), Decimal(0)),
    }


def compare_debt_strategies(debts, extra, monthly_cash):
    """Simulate minimum payments and two ways to redistribute the same budget."""
    required = sum(debt['minimum'] for debt in debts)
    budget = required + extra
    if not 2 <= len(debts) <= 8 or any(
        debt['balance'] <= 0 or debt['minimum'] <= 0 or not 0 <= debt['rate'] <= 100 for debt in debts
    ):
        raise ValueError('Preencha de 2 a 8 dívidas com saldo e parcela positivos e juros mensais entre 0% e 100%.')

    def simulate(strategy):
        balances = [debt['balance'] for debt in debts]
        paid = Decimal(0)
        total_interest = Decimal(0)
        for month in range(1, 601):
            interest = [(balance * debt['rate'] / 100).quantize(CENT, rounding=ROUND_HALF_UP)
                        for balance, debt in zip(balances, debts)]
            balances = [balance + charge for balance, charge in zip(balances, interest)]
            total_interest += sum(interest)
            monthly_minimums = [min(balance, debt['minimum']) for balance, debt in zip(balances, debts)]
            spent = sum(monthly_minimums)
            balances = [balance - payment for balance, payment in zip(balances, monthly_minimums)]
            if strategy:
                remaining = budget - spent
                if strategy == 'avalanche':
                    order = sorted(range(len(debts)), key=lambda i: (-debts[i]['rate'], balances[i], i))
                else:
                    order = sorted(range(len(debts)), key=lambda i: (balances[i], -debts[i]['rate'], i))
                for position in order:
                    payment = min(remaining, balances[position])
                    balances[position] -= payment
                    remaining -= payment
                    spent += payment
            paid += spent
            if not any(balances):
                return {'months': month, 'paid': paid, 'interest': total_interest}
            if max(balances) > Decimal('1e15'):
                break
        return None

    return {
        'minimum': simulate(None),
        'avalanche': simulate('avalanche'),
        'snowball': simulate('snowball'),
        'budget': budget,
        'cash_after': monthly_cash - budget,
    }
