import json
import random
import shutil
import subprocess
from pathlib import Path

import pytest

from autoblog.calc.yearend import FIELDS, card_deduction, compute, hometown_credit, load_yearend

JS = Path(__file__).resolve().parents[1] / "src/autoblog/calc/assets/yearend.js"


@pytest.fixture(scope="module")
def Y():
    return load_yearend(2026)


def base(**kw):
    d = {k: 0 for k in FIELDS}
    d.update(kw)
    return d


def test_hand_calculated_example(Y):
    # 총급여 5,000만원, 본인 1명, 신용카드 1,500만원, 국민연금 200만원, 건강·고용 180만원
    r = compute(Y, base(salary_total=50_000_000, pension_paid=2_000_000, insurance_paid=1_800_000,
                        card_credit=15_000_000, withheld_tax=3_000_000))
    assert r["earned_income_deduction"] == 12_000_000 + 250_000        # 1,200만 + (5,000만-4,500만)×5%
    assert r["earned_income"] == 37_750_000
    assert r["card"] == 375_000                                      # 1,500만×15% - 1,250만×15%
    assert r["taxable"] == 37_750_000 - 1_500_000 - 2_000_000 - 1_800_000 - 375_000
    assert r["calc_tax"] == 840_000 + (32_075_000 - 14_000_000) * 15 // 100
    assert r["earned_income_credit"] == 660_000                     # 한도: 74만-(5천만-3,300만)×8/1000 → 최소 66만
    assert r["used_standard"] and r["special_credit"] == 130_000
    assert r["determined"] == 3_551_250 - 660_000 - 130_000
    assert r["local"] == 276_125
    # 기납부 300만원 + 지방 30만원 vs 결정 2,761,250 + 276,125 → 262,625원 환급 → 10원 미만 절사
    assert r["balance"] == -262_620


def test_child_credit_2026_and_birth(Y):
    assert compute(Y, base(salary_total=60_000_000, children_credit=1))["child_credit"] == 250_000
    assert compute(Y, base(salary_total=60_000_000, children_credit=3))["child_credit"] == 950_000
    assert compute(Y, base(salary_total=60_000_000, children_credit=0, birth_order=2))["child_credit"] == 500_000
    assert "2017년생은 제외" in Y["child_credit"]["eligible_note"]


def test_card_limits_with_children_and_extra(Y):
    i = base(card_credit=30_000_000, card_debit=20_000_000, card_market=5_000_000, card_transit=2_000_000)
    no_kids = card_deduction(Y, 40_000_000, {**i, "children_basic": 0})
    two_kids = card_deduction(Y, 40_000_000, {**i, "children_basic": 2})
    # 기본 한도 300만 + 전통시장·대중교통 추가(최대 300만): (500만+200만)×40% = 280만
    assert no_kids == 3_000_000 + 2_800_000
    assert two_kids == 4_000_000 + 2_800_000
    # 사용액이 총급여의 25% 이하면 0
    assert card_deduction(Y, 40_000_000, base(card_credit=10_000_000)) == 0
    # 7천만원 초과: 문화체육분은 신용카드(15%)로 계산, 추가 한도 200만
    hi = card_deduction(Y, 80_000_000, base(card_culture=40_000_000, card_market=10_000_000))
    assert hi == 2_500_000 + 2_000_000


def test_hometown_2026_bands(Y):
    assert hometown_credit(Y, 100_000) == 90_909
    assert hometown_credit(Y, 200_000) == 90_909 + 40_000
    assert hometown_credit(Y, 300_000) == 90_909 + 40_000 + 15_000


def test_medical_threshold_and_special(Y):
    # 총급여 5천만 → 3% = 150만. 일반 100만(미달 50만), 본인 200만 → (200만-50만)×15%
    r = compute(Y, base(salary_total=50_000_000, med_general=1_000_000, med_special=2_000_000))
    assert r["medical_credit"] == 1_500_000 * 15 // 100


def test_rent_and_pension_account_rates(Y):
    low = compute(Y, base(salary_total=50_000_000, rent=12_000_000, pension_savings=7_000_000, irp=5_000_000))
    assert low["rent_credit"] == 10_000_000 * 17 // 100
    assert low["pension_account"] == 9_000_000 * 15 // 100
    high = compute(Y, base(salary_total=90_000_000, rent=12_000_000, pension_savings=3_000_000))
    assert high["rent_credit"] == 0 and high["pension_account"] == 3_000_000 * 12 // 100


def test_never_negative_tax(Y):
    r = compute(Y, base(salary_total=20_000_000, children_credit=3, withheld_tax=100_000))
    assert r["determined"] == 0 and r["balance"] < 0


@pytest.mark.skipif(shutil.which("node") is None, reason="node 가 없으면 건너뜀 (CI 에는 있음)")
def test_python_and_javascript_identical(Y, tmp_path):
    rng = random.Random(7)
    cases = []
    for _ in range(3000):
        c = {k: 0 for k in FIELDS}
        c["salary_total"] = rng.choice([rng.randrange(0, 300_000_000), rng.randrange(20_000_000, 120_000_000, 50_000)])
        c["pension_paid"] = rng.randrange(0, 4_000_000)
        c["insurance_paid"] = rng.randrange(0, 4_000_000)
        c["withheld_tax"] = rng.randrange(0, 20_000_000)
        for k in ("spouse", "woman", "single_parent"):
            c[k] = rng.randrange(0, 2)
        for k in ("children_basic", "parents", "elderly70", "disabled", "children_credit", "birth_order", "edu_child_n", "edu_college_n"):
            c[k] = rng.randrange(0, 4)
        for k in ("card_credit", "card_debit", "card_culture", "card_market", "card_transit", "ins_general", "ins_disabled",
                  "med_general", "med_special", "med_infertility", "edu_self", "edu_child", "edu_college", "donation",
                  "hometown", "rent", "pension_savings", "irp", "housing_savings"):
            c[k] = rng.choice([0, 0, rng.randrange(0, 40_000_000)])
        cases.append(c)
    (tmp_path / "in.json").write_text(json.dumps({"Y": Y, "cases": cases}))
    script = (
        f"const e=require({json.dumps(str(JS))});const fs=require('fs');"
        f"const d=JSON.parse(fs.readFileSync({json.dumps(str(tmp_path / 'in.json'))}));"
        "process.stdout.write(JSON.stringify(d.cases.map(c=>e.compute(d.Y,c))));"
    )
    out = json.loads(subprocess.run(["node", "-e", script], capture_output=True, text=True, check=True).stdout)
    for case, js in zip(cases, out):
        assert compute(Y, case) == js, case
