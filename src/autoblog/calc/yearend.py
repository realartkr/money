"""근로소득 연말정산 미리 계산 (결정세액 → 환급/추가 납부).

assets/yearend.js 와 계산 순서·반올림이 똑같아야 한다 (tests/test_yearend.py 비교 테스트).
모든 금액은 원 단위 정수, 비율 계산은 정수 곱셈 후 내림.

단순화한 부분 (페이지에 안내):
- 근로소득만 있는 거주자, 주택자금(임차차입금·장기주택저당) 공제와 세액 감면·이월 공제는 반영하지 않음
- 기부금은 일반기부금(종교단체 외) 기준, 한도는 근로소득금액의 30%
- 총급여 7천만원 초과자의 문화체육 사용분은 신용카드 사용분(15%)으로 봄
"""

from __future__ import annotations

from pathlib import Path

import yaml

from .rates import DATA_DIR, RatesError

FIELDS = (
    # 기본
    "salary_total", "pension_paid", "insurance_paid", "withheld_tax",
    # 인적공제
    "spouse", "children_basic", "parents", "elderly70", "disabled", "woman", "single_parent",
    # 자녀세액공제
    "children_credit", "birth_order",
    # 카드
    "card_credit", "card_debit", "card_culture", "card_market", "card_transit",
    # 특별세액공제
    "ins_general", "ins_disabled", "med_general", "med_special", "med_infertility",
    "edu_self", "edu_child", "edu_child_n", "edu_college", "edu_college_n",
    "donation", "hometown", "rent", "pension_savings", "irp", "housing_savings",
)


def load_yearend(year: int) -> dict:
    path = DATA_DIR / f"yearend_{year}.yaml"
    if not path.exists():
        raise RatesError(f"{year}년 귀속 연말정산 기준 파일이 없습니다 ({path.name}).")
    return yaml.safe_load(Path(path).read_text(encoding="utf-8"))


def pct(x: int, p: int) -> int:
    return x * p // 100


def earned_income_deduction(Y: dict, salary: int) -> int:
    for end, base, rate, start in Y["earned_income_deduction"]:
        if end is None or salary <= end:
            ded = base + pct(salary - start, rate)
            return min(ded, Y["earned_income_deduction_cap"], salary)
    raise AssertionError


def bracket_tax(Y: dict, taxable: int) -> int:
    for end, base, rate, start in Y["tax_brackets"]:
        if end is None or taxable <= end:
            return base + pct(taxable - start, rate)
    raise AssertionError


def earned_income_credit(Y: dict, calc_tax: int, salary: int) -> int:
    E = Y["earned_income_credit"]
    if calc_tax <= E["threshold"]:
        credit = pct(calc_tax, E["low_rate"])
    else:
        credit = E["high_base"] + pct(calc_tax - E["threshold"], E["high_rate"])
    for end, base, sub_from, (num, den), floor in E["limits"]:
        if end is None or salary <= end:
            limit = max(floor, base - (salary - sub_from) * num // den)
            return min(credit, limit)
    raise AssertionError


def child_credit(Y: dict, n: int, birth_order: int) -> int:
    C = Y["child_credit"]
    amount = 0
    if n == 1:
        amount = C["one"]
    elif n >= 2:
        amount = C["two"] + C["per_extra"] * (n - 2)
    if birth_order >= 1:
        amount += C["birth"][min(birth_order, 3) - 1]
    return amount


def card_deduction(Y: dict, salary: int, i: dict) -> int:
    K = Y["card"]
    r = K["rates"]
    low = salary <= K["split_salary"]
    credit, debit, culture = i["card_credit"], i["card_debit"], i["card_culture"]
    market, transit = i["card_market"], i["card_transit"]
    if not low or salary > K["culture_salary_limit"]:
        credit, culture = credit + culture, 0  # 7천만원 초과: 문화체육분은 신용카드 사용분으로 본다
    total = credit + debit + culture + market + transit
    threshold = salary * K["threshold_pct"] // 100
    if total <= threshold:
        return 0
    # 공제율을 곱한 합계와 최저사용금액 차감분을 '원 × 100' 단위로 계산한 뒤 마지막에 내림
    gross = market * r["market"] + transit * r["transit"] + culture * r["culture"] + debit * r["debit"] + credit * r["credit"]
    if threshold <= credit:
        sub = threshold * r["credit"]
    elif threshold <= credit + debit + culture:
        sub = credit * r["credit"] + (threshold - credit) * r["debit"]
    else:
        sub = credit * r["credit"] + (debit + culture) * r["debit"] + (threshold - credit - debit - culture) * r["market"]
    ded = max(0, gross - sub) // 100

    kids = i["children_basic"]
    band = "low" if low else "high"
    limit = K["base_limit"][band] if kids <= 0 else K["child_limit"][band][min(kids, 2) - 1]
    if ded > limit:
        pool = (market * r["market"] + transit * r["transit"] + (culture * r["culture"] if low else 0)) // 100
        extra = min(ded - limit, min(pool, K["extra_limit"][band]))
        ded = limit + extra
    return ded


def medical_credit(Y: dict, salary: int, i: dict) -> int:
    M = Y["medical"]
    threshold = salary * M["threshold_pct"] // 100
    general = min(max(0, i["med_general"] - threshold), M["general_cap"])
    short = max(0, threshold - i["med_general"])
    special = max(0, i["med_special"] - short)
    short = max(0, short - i["med_special"])
    infert = max(0, i["med_infertility"] - short)
    return pct(general + special, M["rate"]) + pct(infert, M["infertility_rate"])


def hometown_credit(Y: dict, amount: int) -> int:
    credit, prev = 0, 0
    for end, (num, den) in Y["hometown"]["bands"]:
        part = max(0, min(amount, end) - prev)
        credit += part * num // den
        prev = end
    return credit


def compute(Y: dict, inp: dict) -> dict:
    i = {k: max(0, int(inp.get(k, 0) or 0)) for k in FIELDS}
    S = i["salary_total"]
    P = Y["personal"]

    eid = earned_income_deduction(Y, S)
    income = S - eid

    n_basic = 1 + min(i["spouse"], 1) + i["children_basic"] + i["parents"]
    extra = P["elderly_70"] * i["elderly70"] + P["disabled"] * i["disabled"]
    if i["single_parent"]:
        extra += P["single_parent"]
    elif i["woman"] and income <= 30_000_000:
        extra += P["woman"]
    personal = min(P["basic"] * n_basic + extra, income)

    H = Y["housing_savings"]
    housing = pct(min(i["housing_savings"], H["payment_cap"]), H["rate"]) if S <= H["salary_limit"] else 0
    card = card_deduction(Y, S, i)
    taxable = max(0, income - personal - i["pension_paid"] - i["insurance_paid"] - housing - card)
    calc_tax = bracket_tax(Y, taxable)

    eic = earned_income_credit(Y, calc_tax, S)
    child = child_credit(Y, i["children_credit"], i["birth_order"])

    A = Y["pension_account"]
    savings = min(i["pension_savings"], A["savings_cap"])
    pension_base = min(savings + i["irp"], A["total_cap"])
    pension_acc = pct(pension_base, A["rate_low_income"] if S <= A["low_income_salary"] else A["rate"])

    I, E, D, R = Y["insurance"], Y["education"], Y["donation"], Y["rent"]
    ins = pct(min(i["ins_general"], I["cap"]), I["rate"]) + pct(min(i["ins_disabled"], I["cap"]), I["disabled_rate"])
    med = medical_credit(Y, S, i)
    edu_base = (
        i["edu_self"]
        + min(i["edu_child"], E["child_cap"] * max(1, i["edu_child_n"]))
        + min(i["edu_college"], E["college_cap"] * max(1, i["edu_college_n"]))
    )
    edu = pct(edu_base, E["rate"])
    don_base = min(i["donation"], pct(income, D["limit_pct_of_income"]))
    don = pct(min(don_base, D["high_from"]), D["rate"]) + pct(max(0, don_base - D["high_from"]), D["high_rate"])
    rent = 0
    if S <= R["salary_limit"]:
        rent = pct(min(i["rent"], R["cap"]), R["low_rate"] if S <= R["low_salary"] else R["rate"])
    itemized = ins + med + edu + don + rent
    standard = Y["standard_credit"]
    use_standard = itemized < standard
    special = standard if use_standard else itemized
    hometown = hometown_credit(Y, i["hometown"])

    credits = eic + child + pension_acc + special + hometown
    determined = max(0, calc_tax - credits)
    local = determined // 10
    withheld_local = i["withheld_tax"] // 10
    diff = (determined - i["withheld_tax"]) + (local - withheld_local)
    diff = int(diff / 10) * 10  # 10원 미만 절사 (환급·추가 납부 모두)

    return {
        "salary_total": S, "earned_income_deduction": eid, "earned_income": income,
        "personal": personal, "pension_paid": i["pension_paid"], "insurance_paid": i["insurance_paid"],
        "housing_savings": housing, "card": card, "taxable": taxable, "calc_tax": calc_tax,
        "earned_income_credit": eic, "child_credit": child, "pension_account": pension_acc,
        "insurance_credit": ins, "medical_credit": med, "education_credit": edu, "donation_credit": don,
        "rent_credit": rent, "special_credit": special, "used_standard": use_standard, "hometown_credit": hometown,
        "credits": credits, "determined": determined, "local": local,
        "withheld": i["withheld_tax"], "withheld_local": withheld_local,
        "balance": diff,  # 양수: 추가 납부, 음수: 환급
    }
