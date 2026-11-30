import json
import random
import shutil
import subprocess
from pathlib import Path

import pytest

from autoblog.calc.rates import RatesError, load_rates
from autoblog.calc.salary import child_credit, compute, table_tax

JS = Path(__file__).resolve().parents[1] / "src/autoblog/calc/assets/salary.js"


@pytest.fixture(scope="module")
def R():
    return load_rates(2026)


def test_table_matches_official_rows(R):
    # 소득세법 시행령 [별표 2] (2026. 2. 27. 개정) 원문에서 그대로 옮긴 값
    assert table_tax(R, 769_999, 1) == 0
    assert table_tax(R, 1_060_000, 1) == 1_040
    assert table_tax(R, 2_005_000, 3) == 6_600
    assert table_tax(R, 3_019_999, 10) == 3_600
    assert table_tax(R, 5_000_000, 11) == 87_850
    assert table_tax(R, 7_510_000, 2) == 797_090
    assert table_tax(R, 9_999_999, 1) == 1_503_990
    assert table_tax(R, 10_000_000, 1) == 1_507_400


def test_high_income_formulas(R):
    # 10,000천원 초과 ~ 14,000천원: 1천만원 세액 + 초과분×98%×35% + 25,000원
    assert table_tax(R, 12_000_000, 1) == 1_507_400 + 25_000 + 686_000
    # 14,000천원 초과 ~ 28,000천원: 1천만원 세액 + 1,397,000원 + 초과분×98%×38%
    assert table_tax(R, 16_000_000, 2) == 1_431_570 + 1_397_000 + 744_800
    # 87,000천원 초과: 1천만원 세액 + 31,034,600원 + 초과분×45%
    assert table_tax(R, 90_000_000, 1) == 1_507_400 + 31_034_600 + 1_350_000


def test_family_over_11_and_children(R):
    pay = 6_000_000
    t10, t11 = table_tax(R, pay, 10), table_tax(R, pay, 11)
    assert table_tax(R, pay, 13) == max(0, t11 - (t10 - t11) * 2)
    assert [child_credit(R, n) for n in range(5)] == [0, 20_830, 45_830, 79_160, 112_490]


def test_compute_breakdown(R):
    r = compute(R, annual_salary=100_000_000, on_date="2026-07-01")
    # 국민연금: 기준소득월액 상한 659만원 × 4.75% = 313,025 → 10원 미만 절사 (국민연금법 제117조)
    assert r["pension"] == 313_020
    assert r["taxable"] == 8_333_333 - 200_000
    assert r["health"] == (8_133_333 * 71900 // 2_000_000) // 10 * 10
    assert r["deductions"] == sum(r[k] for k in ("pension", "health", "ltc", "employment", "income_tax", "local_tax"))
    assert r["net"] == r["monthly"] - r["deductions"]
    # 상반기(1~6월)에는 상한이 637만원
    assert compute(R, annual_salary=100_000_000, on_date="2026-03-01")["pension"] == 302_570
    # 자녀가 있으면 소득세가 줄고, 음수가 되지 않는다
    low = compute(R, annual_salary=26_000_000, family=4, children=2)
    assert low["income_tax"] == 0 and low["local_tax"] == 0


def test_missing_year_message():
    with pytest.raises(RatesError, match="2031년"):
        load_rates(2031)


@pytest.mark.skipif(shutil.which("node") is None, reason="node 가 없으면 건너뜀 (CI 에는 있음)")
def test_python_and_javascript_give_identical_results(R, tmp_path):
    rng = random.Random(2026)
    cases = []
    for _ in range(3000):
        cases.append({
            "annualSalary": rng.choice([rng.randrange(0, 400_000_000), rng.randrange(8_000_000, 210_000_000, 100_000)]),
            "nontaxableMonthly": rng.choice([0, 100_000, 200_000, 300_000]),
            "family": rng.randrange(1, 15),
            "children": rng.randrange(0, 5),
            "onDate": rng.choice(["2026-01-15", "2026-07-01", "2026-12-31"]),
        })
    (tmp_path / "in.json").write_text(json.dumps({"R": R, "cases": cases}))
    script = (
        f"const e=require({json.dumps(str(JS))});const fs=require('fs');"
        f"const d=JSON.parse(fs.readFileSync({json.dumps(str(tmp_path / 'in.json'))}));"
        "process.stdout.write(JSON.stringify(d.cases.map(c=>e.compute(d.R,c))));"
    )
    out = json.loads(subprocess.run(["node", "-e", script], capture_output=True, text=True, check=True).stdout)
    for case, js in zip(cases, out):
        py = compute(R, annual_salary=case["annualSalary"], nontaxable_monthly=case["nontaxableMonthly"],
                     family=case["family"], children=case["children"], on_date=case["onDate"])
        assert py == js, case
