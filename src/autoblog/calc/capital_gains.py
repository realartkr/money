"""주택 양도소득세 계산 (1세대 1주택 비과세·고가주택, 장기보유특별공제, 단기 세율, 다주택 중과).

assets/capital_gains.js 와 계산 순서가 똑같아야 한다 (tests/test_capital_gains.py 비교 테스트).
고가주택 안분 비율은 두 언어 모두 같은 실수 연산으로 계산한다 (큰 금액끼리 곱하면 자바스크립트 정수 범위를 넘기 때문).

단순화한 부분 (페이지에 안내):
- 일시적 2주택·상속주택 등 1주택 특례는 사용자가 '특례 적용'으로 선택
- 중과 배제 예외(지방 저가주택, 장기임대주택 등)와 감면, 같은 해 여러 건 양도 합산은 반영하지 않음
"""

from __future__ import annotations

import math
from pathlib import Path

import yaml

from .rates import DATA_DIR, RatesError


def load_capital_gains(year: int) -> dict:
    path = DATA_DIR / f"capital_gains_{year}.yaml"
    if not path.exists():
        raise RatesError(f"{year}년 양도소득세 기준 파일이 없습니다 ({path.name}).")
    return yaml.safe_load(Path(path).read_text(encoding="utf-8"))


def holding_months(acq: str, sale: str) -> int:
    """취득일부터 양도일까지 꽉 찬 개월 수 (YYYY-MM-DD)."""
    y1, m1, d1 = (int(x) for x in acq.split("-"))
    y2, m2, d2 = (int(x) for x in sale.split("-"))
    months = (y2 - y1) * 12 + (m2 - m1) - (1 if d2 < d1 else 0)
    return max(0, months)


def table_rate(table: list, years: int) -> int:
    rate = 0
    for min_years, pct in table:
        if years >= min_years:
            rate = pct
    return rate


def bracket_tax(C: dict, base: int) -> int:
    for end, b, rate, start in C["tax_brackets"]:
        if end is None or base <= end:
            return b + (base - start) * rate // 100
    raise AssertionError


def compute(C: dict, inp: dict) -> dict:
    sale = max(0, int(inp.get("sale_price", 0) or 0))
    acq = max(0, int(inp.get("acq_price", 0) or 0))
    expenses = max(0, int(inp.get("expenses", 0) or 0))
    homes = max(1, int(inp.get("homes", 1) or 1))
    residence = max(0, int(inp.get("residence_years", 0) or 0))
    special_one = bool(inp.get("special_one_home"))
    reg_sale = bool(inp.get("regulated_at_sale"))
    reg_acq = bool(inp.get("regulated_at_acq"))
    acq_date, sale_date = str(inp["acq_date"]), str(inp["sale_date"])

    months = holding_months(acq_date, sale_date)
    years = months // 12
    gain = max(0, sale - acq - expenses)
    one_home = homes == 1 or special_one
    E = C["exemption"]

    exempt_req = (
        one_home
        and years >= E["min_holding_years"]
        and (not reg_acq or residence >= E["min_residence_years_if_regulated_at_acquisition"])
    )
    surcharge, suspended = 0, False
    if not one_home and reg_sale:
        suspended = sale_date <= C["surcharge_suspended_until"] and years >= 2
        if not suspended:
            surcharge = C["surcharge"]["two_homes"] if homes == 2 else C["surcharge"]["three_plus"]

    result = {
        "gain": gain, "holding_months": months, "holding_years": years, "one_home": one_home,
        "exempt_requirements": exempt_req, "fully_exempt": False, "high_price": False,
        "surcharge": surcharge, "surcharge_suspended": suspended,
        "taxable_gain": 0, "ltd_rate": 0, "ltd": 0, "income": 0, "basic_deduction": 0,
        "base": 0, "rate_label": "", "tax": 0, "local_tax": 0, "total": 0,
    }

    ratio = 1.0
    if exempt_req:
        if sale <= E["high_price_threshold"]:
            result.update(fully_exempt=True, rate_label="1세대 1주택 비과세")
            return result
        ratio = (sale - E["high_price_threshold"]) / sale
        result["high_price"] = True

    taxable_gain = math.floor(gain * ratio)

    if surcharge:
        ltd_rate = 0  # 중과 대상은 장기보유특별공제 배제
    elif one_home and residence >= 2 and years >= 3:
        ltd_rate = table_rate(C["ltd_table2_holding"], years) + table_rate(C["ltd_table2_residence"], residence)
    else:
        ltd_rate = table_rate(C["ltd_table1"], years)
    ltd = math.floor((gain * ltd_rate // 100) * ratio)

    income = max(0, taxable_gain - ltd)
    deduction = min(C["basic_deduction"], income)
    base = income - deduction

    general = bracket_tax(C, base) + base * surcharge // 100
    short = None
    if years < 1:
        short = base * C["short_term"]["under_1y"] // 100
    elif years < 2:
        short = base * C["short_term"]["under_2y"] // 100
    if short is not None and short > general:
        tax, label = short, f"단기 양도 {C['short_term']['under_1y'] if years < 1 else C['short_term']['under_2y']}%"
    elif surcharge:
        tax, label = general, f"기본세율 + 중과 {surcharge}%p"
    else:
        tax, label = general, "기본세율 (6~45%)"
    local = tax * C["local_tax_pct"] // 100

    result.update(
        taxable_gain=taxable_gain, ltd_rate=ltd_rate, ltd=ltd, income=income, basic_deduction=deduction,
        base=base, rate_label=label, tax=tax, local_tax=local, total=tax + local,
    )
    return result
