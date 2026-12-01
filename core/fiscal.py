"""Estimativa gerencial do Simples Nacional no escopo validado de 2026."""

from decimal import Decimal, ROUND_HALF_UP
from typing import Any
from core.money import MAX_CENTS


RULE_YEAR = 2026
RULE_SOURCE = "https://www.planalto.gov.br/ccivil_03/leis/lcp/lcp123.htm"
SUBLIMIT_SOURCE = "https://pesquisa.in.gov.br/imprensa/servlet/INPDFViewer?captchafield=firstAccess&data=19%2F11%2F2025&jornal=515&pagina=81"
PGDAS_MANUAL = "https://www8.receita.fazenda.gov.br/SimplesNacional/Arquivos/manual/MANUAL_PGDAS-D_2018_V4.pdf"


DAS_BRACKETS = {
    'I': [
        {'limit': 180000.0, 'nominal': 0.04, 'deduction': 0.0},
        {'limit': 360000.0, 'nominal': 0.073, 'deduction': 5940.0},
        {'limit': 720000.0, 'nominal': 0.095, 'deduction': 13860.0},
        {'limit': 1800000.0, 'nominal': 0.107, 'deduction': 22500.0},
        {'limit': 3600000.0, 'nominal': 0.143, 'deduction': 87300.0},
        {'limit': 4800000.0, 'nominal': 0.19, 'deduction': 378000.0},
    ],
    'II': [
        {'limit': 180000.0, 'nominal': 0.045, 'deduction': 0.0},
        {'limit': 360000.0, 'nominal': 0.078, 'deduction': 5940.0},
        {'limit': 720000.0, 'nominal': 0.10, 'deduction': 13860.0},
        {'limit': 1800000.0, 'nominal': 0.112, 'deduction': 22500.0},
        {'limit': 3600000.0, 'nominal': 0.147, 'deduction': 85500.0},
        {'limit': 4800000.0, 'nominal': 0.30, 'deduction': 720000.0},
    ],
    'III': [
        {'limit': 180000.0, 'nominal': 0.06, 'deduction': 0.0},
        {'limit': 360000.0, 'nominal': 0.112, 'deduction': 9360.0},
        {'limit': 720000.0, 'nominal': 0.135, 'deduction': 17640.0},
        {'limit': 1800000.0, 'nominal': 0.16, 'deduction': 35640.0},
        {'limit': 3600000.0, 'nominal': 0.21, 'deduction': 125640.0},
        {'limit': 4800000.0, 'nominal': 0.33, 'deduction': 648000.0},
    ],
    'IV': [
        {'limit': 180000.0, 'nominal': 0.045, 'deduction': 0.0},
        {'limit': 360000.0, 'nominal': 0.09, 'deduction': 8100.0},
        {'limit': 720000.0, 'nominal': 0.102, 'deduction': 12420.0},
        {'limit': 1800000.0, 'nominal': 0.14, 'deduction': 39780.0},
        {'limit': 3600000.0, 'nominal': 0.22, 'deduction': 183780.0},
        {'limit': 4800000.0, 'nominal': 0.33, 'deduction': 828000.0},
    ],
    'V': [
        {'limit': 180000.0, 'nominal': 0.155, 'deduction': 0.0},
        {'limit': 360000.0, 'nominal': 0.18, 'deduction': 4500.0},
        {'limit': 720000.0, 'nominal': 0.195, 'deduction': 9900.0},
        {'limit': 1800000.0, 'nominal': 0.205, 'deduction': 17100.0},
        {'limit': 3600000.0, 'nominal': 0.23, 'deduction': 62100.0},
        {'limit': 4800000.0, 'nominal': 0.305, 'deduction': 540000.0},
    ],
}

def calculate_das_advanced(
    monthly_revenue: float,
    rbt12: float,
    payroll_12m: float,
    annex_mode: str = 'III_V',
    forced_annex: str | None = None,
    *,
    competence: str = '2026-01',
    factor_override: Decimal | None = None,
    allow_zero_base: bool = False,
) -> dict[str, Any]:
    if competence not in {f'{RULE_YEAR}-{month:02d}' for month in range(1, 13)}:
        return {'error': 'Esta versão da simulação cobre somente competências de 2026.'}
    monthly_revenue, rbt12, payroll_12m = (
        Decimal(str(value)) for value in (monthly_revenue, rbt12, payroll_12m)
    )
    if not all(value.is_finite() for value in (monthly_revenue, rbt12, payroll_12m)):
        return {'error': 'Informe valores monetários válidos.'}
    if max(monthly_revenue, payroll_12m) > Decimal(MAX_CENTS) / 100:
        return {'error': 'Os valores informados excedem o limite da simulação.'}
    monthly_revenue = max(monthly_revenue, Decimal(0))
    payroll_12m = max(payroll_12m, Decimal(0))

    if rbt12 < 0 or (rbt12 == 0 and not allow_zero_base):
        return {
            'error': 'Informe uma receita bruta acumulada dos últimos 12 meses (RBT12) maior que zero.',
        }

    if rbt12 > 4_800_000:
        return {
            'error': 'RBT12 acima de R$ 4.800.000,00. O cálculo simplificado aqui não cobre esse regime.',
        }
    if rbt12 > 3_600_000:
        return {'error': 'A estimativa simplificada não cobre RBT12 acima de R$ 3.600.000,00. O tratamento de ICMS ou ISS exige dados adicionais.'}

    if forced_annex is not None and forced_annex not in DAS_BRACKETS:
        return {
            'error': 'Anexo forçado inválido. Use I, II, III, IV ou V.',
        }

    if factor_override is not None:
        factor_r = factor_override
    else:
        factor_r = payroll_12m / rbt12 if rbt12 else Decimal(0)
    annex_mode = (annex_mode or '').strip().upper()
    if annex_mode not in DAS_BRACKETS:
        annex_mode = 'III_V'

    if forced_annex in DAS_BRACKETS:
        annex = forced_annex
        uses_factor_r = forced_annex in {'III', 'V'} and annex_mode == 'III_V'
    elif annex_mode == 'III_V':
        annex = 'III' if factor_r >= Decimal('0.28') else 'V'
        uses_factor_r = True
    else:
        annex = annex_mode if annex_mode in DAS_BRACKETS else 'III'
        uses_factor_r = False

    bracket = DAS_BRACKETS[annex][-1]
    for item in DAS_BRACKETS[annex]:
        if rbt12 <= item['limit']:
            bracket = item
            break

    nominal = Decimal(str(bracket['nominal']))
    deduction = Decimal(str(bracket['deduction']))
    effective_rate = max((rbt12 * nominal - deduction) / rbt12, Decimal(0)) if rbt12 else nominal
    estimated_das = (monthly_revenue * effective_rate).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)

    return {
        'error': None,
        'annex': annex,
        'monthly_revenue': float(monthly_revenue),
        'rbt12': float(rbt12),
        'payroll_12m': float(payroll_12m),
        'factor_r': float(factor_r),
        'factor_r_percent': float(factor_r * 100),
        'annex_mode': annex_mode,
        'uses_factor_r': uses_factor_r,
        'nominal_rate': bracket['nominal'],
        'effective_rate': float(effective_rate),
        'deduction': bracket['deduction'],
        'estimated_das': float(estimated_das),
        'target_rate_28_gap': float(max((Decimal('0.28') * rbt12) - payroll_12m, Decimal(0))) if uses_factor_r else 0.0,
        'bracket_limit': bracket['limit'],
        'competence': competence,
    }


def simulate_grouped_das(revenues, past_gross, payroll, competence, started_on=None):
    """Estimate ordinary domestic revenue for the 2026 competence regime."""
    active_months = 12
    if started_on:
        begin_year, begin_month = map(int, started_on.split('-'))
        year, month = map(int, competence.split('-'))
        active_months = (year - begin_year) * 12 + month - begin_month
        if active_months < 0:
            raise ValueError('O início de atividade deve ocorrer na competência ou antes dela.')

    current_gross = sum(revenues.values(), Decimal(0))
    if active_months == 0:
        ratio_base = current_gross
        rbt12 = current_gross * 12
    elif active_months < 12:
        ratio_base = past_gross
        rbt12 = past_gross * 12 / active_months
    else:
        ratio_base = past_gross
        rbt12 = past_gross
    if payroll and ratio_base:
        factor_r = payroll / ratio_base
    else:
        factor_r = Decimal('0.28') if payroll else Decimal('0.01')

    grouped = {annex: revenues.get(annex, Decimal(0)) for annex in DAS_BRACKETS}
    grouped['III' if factor_r >= Decimal('0.28') else 'V'] += revenues.get('III_V', Decimal(0))
    results = []
    for annex, amount in grouped.items():
        if amount:
            result = calculate_das_advanced(amount, rbt12, payroll, annex, competence=competence,
                                            factor_override=factor_r, allow_zero_base=True)
            if result['error']:
                raise ValueError(result['error'])
            results.append(result)
    return {
        'lines': results,
        'gross': current_gross,
        'base': rbt12,
        'factor_r': factor_r,
        'total': sum((Decimal(str(line['estimated_das'])) for line in results), Decimal(0)),
        'history_months': min(active_months, 12),
    }
