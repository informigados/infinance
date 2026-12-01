"""Estimates for Brazilian domestic payroll and dividends in 2026."""

from decimal import Decimal, ROUND_HALF_UP

from flask import render_template, request

from core.money import to_cents


YEAR = '2026'
IR_SOURCE = 'https://www.gov.br/receitafederal/pt-br/assuntos/meu-imposto-de-renda/tabelas/2026'
INSS_SOURCE = 'https://www.gov.br/inss/pt-br/direitos-e-deveres/inscricao-e-contribuicao/tabela-de-contribuicao-mensal'
DIVIDEND_SOURCE = 'https://www.planalto.gov.br/ccivil_03/_ato2023-2026/2025/lei/l15270.htm'
CENT = Decimal('0.01')
TAX_BRACKETS = (
    ('2428.80', '0', '0'), ('2826.65', '0.075', '182.16'), ('3751.05', '0.15', '394.16'),
    ('4664.68', '0.225', '675.49'), ('Infinity', '0.275', '908.73'),
)


def rounded(value):
    return value.quantize(CENT, rounding=ROUND_HALF_UP)


def estimate_payroll(gross, dependents, separate_cpp, das):
    inss = rounded(min(gross, Decimal('8475.55')) * Decimal('0.11'))
    base = max(Decimal(0), gross - max(inss + Decimal('189.59') * dependents, Decimal('607.20')))
    _, rate, deduction = next(bracket for bracket in TAX_BRACKETS if base <= Decimal(bracket[0]))
    table_tax = max(Decimal(0), rounded(base * Decimal(rate) - Decimal(deduction)))
    if gross <= 5000:
        reduction = min(table_tax, Decimal('312.89'))
    elif gross <= 7350:
        reduction = min(table_tax, max(Decimal(0), rounded(Decimal('978.62') - gross * Decimal('0.133145'))))
    else:
        reduction = Decimal(0)
    income_tax = table_tax - reduction
    if income_tax <= 10:  # Lei 9.430/1996, art. 67.
        income_tax = Decimal(0)
    complement = rounded((Decimal('1621.00') - gross) * Decimal('0.20')) if 0 < gross < Decimal('1621.00') else Decimal(0)
    return {
        'inss': inss, 'tax_base': base, 'irrf': income_tax, 'reduction': reduction, 'complement': complement,
        'net': gross - inss - income_tax,
        'scenario_taxes': das + separate_cpp + inss + income_tax + complement,
    }


def estimate_dividends(current, prior, withheld):
    if withheld > prior:
        raise ValueError('O imposto retido anteriormente não pode exceder as distribuições anteriores.')
    total = current + prior
    tax = rounded(total * Decimal('0.10')) if total > 50000 else Decimal(0)
    return {'monthly': total, 'monthly_tax': tax, 'to_withhold': max(Decimal(0), tax - withheld)}


def register_routes(app, parse_month):
    @app.route('/das/pro-labore-e-lucros', methods=['GET', 'POST'])
    def owner_tax_estimates():
        fields = {key: '' for key in ('gross', 'dependents', 'cpp', 'das', 'current', 'prior', 'withheld')}
        competence = YEAR + '-01'
        mode = request.form.get('mode')
        result = error = None
        if request.method == 'POST':
            competence = request.form.get('month', '')
            fields = {key: request.form.get(key, '').strip() for key in fields}

            def amount(field):
                return Decimal(to_cents(fields[field] or '0')) / 100

            try:
                month = parse_month(competence)
                if not month or not month.startswith(YEAR + '-'):
                    raise ValueError(f'Informe uma competência de {YEAR}.')
                if mode == 'payroll':
                    gross = amount('gross')
                    dependents = request.form.get('dependents', type=int)
                    if not gross or dependents not in range(0, 21):
                        raise ValueError('Informe o pró-labore bruto e de 0 a 20 dependentes.')
                    result = estimate_payroll(gross, dependents, amount('cpp'), amount('das'))
                elif mode == 'dividends':
                    current = amount('current')
                    if not current:
                        raise ValueError('Informe um valor positivo para a nova distribuição.')
                    result = estimate_dividends(current, amount('prior'), amount('withheld'))
                else:
                    raise ValueError('Selecione o tipo de simulação.')
            except ValueError as exc:
                error = str(exc)
        return render_template('owner_tax.html', fields=fields, competence=competence, year=YEAR, mode=mode,
                               result=result, error=error, ir_source=IR_SOURCE, inss_source=INSS_SOURCE,
                               dividend_source=DIVIDEND_SOURCE)
