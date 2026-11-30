"""연봉 실수령액 계산 (근로자 부담 4대보험 + 간이세액표 소득세 + 지방소득세).

assets/salary.js 와 계산 순서·반올림이 똑같아야 한다. 하나를 고치면 다른 쪽도 고치고
tests/test_calc.py 의 비교 테스트로 확인한다.

반올림: 보험료·세액은 10원 미만 절사(국고금 관리법), 국민연금 기준소득월액은 천원 미만 절사.
"""

from __future__ import annotations

from bisect import bisect_right


def floor10(x: int) -> int:
    return x // 10 * 10


def pension_period(R: dict, on_date: str) -> dict:
    periods = R["pension"]["periods"]
    for p in periods:
        if p["from"] <= on_date <= p["to"]:
            return p
    started = [p for p in periods if p["from"] <= on_date]
    return started[-1] if started else periods[0]


def _table_tax_upto11(R: dict, pay: int, family: int) -> int:
    """공제대상가족 1~11명의 간이세액표 세액 (자녀 공제 전)."""
    rows, col = R["rows"], 1 + family
    if pay < rows[0][0] * 1000:
        return 0
    if pay < rows[-1][1] * 1000:
        i = bisect_right([r[0] * 1000 for r in rows], pay) - 1
        return rows[i][col]
    base = R["top"][family - 1]
    if pay == rows[-1][1] * 1000:
        return base
    for start, end, add, num, den in R["high"]:
        if end is None or pay <= end:
            return floor10(base + add + (pay - start) * num // den)
    raise AssertionError("unreachable")


def table_tax(R: dict, pay: int, family: int) -> int:
    family = max(1, int(family))
    if family <= 11:
        return _table_tax_upto11(R, pay, family)
    t11 = _table_tax_upto11(R, pay, 11)
    t10 = _table_tax_upto11(R, pay, 10)
    return max(0, t11 - (t10 - t11) * (family - 11))


def child_credit(R: dict, children: int) -> int:
    one, two, extra = R["child"]
    if children <= 0:
        return 0
    if children == 1:
        return one
    return two + extra * (children - 2)


def compute(
    R: dict,
    *,
    annual_salary: int,
    nontaxable_monthly: int | None = None,
    family: int = 1,
    children: int = 0,
    on_date: str = "",
) -> dict:
    """연봉 → 월 실수령액. 금액은 모두 원 단위 정수."""
    if nontaxable_monthly is None:
        nontaxable_monthly = R["nontaxable_default"]
    family = max(1, int(family))
    children = max(0, min(int(children), family))
    monthly = int(annual_salary) // 12
    taxable = max(0, monthly - int(nontaxable_monthly))

    period = pension_period(R, on_date or f"{R['year']}-07-01")
    base = min(max(taxable // 1000 * 1000, period["min"]), period["max"]) if taxable > 0 else 0
    pension = floor10(base * R["pension"]["ppm"] // 1_000_000)
    health = floor10(taxable * R["health_ppm"] // 2_000_000)
    ltc = floor10(health * R["ltc_ppm"] // R["health_ppm"])
    employment = floor10(taxable * R["employment_ppm"] // 1_000_000)

    income_tax = max(0, table_tax(R, taxable, family) - child_credit(R, children))
    income_tax = floor10(income_tax)
    local_tax = floor10(income_tax // 10)

    deductions = pension + health + ltc + employment + income_tax + local_tax
    net = monthly - deductions
    return {
        "monthly": monthly,
        "taxable": taxable,
        "pension": pension,
        "health": health,
        "ltc": ltc,
        "employment": employment,
        "income_tax": income_tax,
        "local_tax": local_tax,
        "deductions": deductions,
        "net": net,
        "net_annual": net * 12,
        "pension_period": f"{period['from']} ~ {period['to']}",
    }
