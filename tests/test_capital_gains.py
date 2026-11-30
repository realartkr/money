import json
import random
import shutil
import subprocess
from pathlib import Path

import pytest

from autoblog.calc.capital_gains import compute, holding_months, load_capital_gains

JS = Path(__file__).resolve().parents[1] / "src/autoblog/calc/assets/capital_gains.js"


@pytest.fixture(scope="module")
def C():
    return load_capital_gains(2026)


def case(**kw):
    d = dict(sale_price=0, acq_price=0, expenses=0, homes=1, residence_years=0, special_one_home=False,
             regulated_at_sale=False, regulated_at_acq=False, acq_date="2016-01-01", sale_date="2026-11-30")
    d.update(kw)
    return d


def test_holding_months_boundaries():
    assert holding_months("2024-03-15", "2026-03-14") == 23
    assert holding_months("2024-03-15", "2026-03-15") == 24
    assert holding_months("2026-01-31", "2026-02-28") == 0


def test_one_home_under_12eok_is_exempt(C):
    r = compute(C, case(sale_price=1_000_000_000, acq_price=500_000_000, residence_years=3, acq_date="2021-01-01"))
    assert r["fully_exempt"] and r["total"] == 0


def test_high_price_one_home_table2(C):
    # 20억 양도, 10억 취득, 10년 보유·10년 거주: 과세 비율 (20억-12억)/20억 = 0.4
    r = compute(C, case(sale_price=2_000_000_000, acq_price=1_000_000_000, residence_years=10, sale_date="2026-01-01"))
    assert r["high_price"] and r["taxable_gain"] == 400_000_000
    assert r["ltd_rate"] == 80 and r["ltd"] == 320_000_000
    assert r["base"] == 77_500_000
    assert r["tax"] == 6_240_000 + 27_500_000 * 24 // 100
    assert r["total"] == 12_840_000 + 1_284_000


def test_multi_home_surcharge_after_suspension_ended(C):
    common = dict(sale_price=800_000_000, acq_price=500_000_000, homes=2, regulated_at_sale=True)
    after = compute(C, case(**common, sale_date="2026-11-30"))
    assert after["surcharge"] == 20 and after["ltd"] == 0
    assert after["tax"] == 37_060_000 + 147_500_000 * 38 // 100 + 297_500_000 * 20 // 100
    before = compute(C, case(**common, sale_date="2026-05-01"))
    assert before["surcharge_suspended"] and before["surcharge"] == 0
    assert before["ltd_rate"] == 20 and before["tax"] == 37_060_000 + 87_500_000 * 38 // 100
    three = compute(C, case(**common | {"homes": 3}))
    assert three["surcharge"] == 30


def test_short_term_70_percent(C):
    r = compute(C, case(sale_price=600_000_000, acq_price=500_000_000, acq_date="2026-01-15", sale_date="2026-11-30"))
    assert r["holding_years"] == 0 and r["tax"] == 97_500_000 * 70 // 100
    assert r["rate_label"] == "단기 양도 70%"


def test_regulated_at_acquisition_needs_residence(C):
    r = compute(C, case(sale_price=1_000_000_000, acq_price=500_000_000, residence_years=1, regulated_at_acq=True,
                        acq_date="2021-06-01", sale_date="2026-11-30"))
    assert not r["exempt_requirements"]
    assert r["ltd_rate"] == 10 and r["tax"] == 94_060_000 + 147_500_000 * 40 // 100


@pytest.mark.skipif(shutil.which("node") is None, reason="node 가 없으면 건너뜀 (CI 에는 있음)")
def test_python_and_javascript_identical(C, tmp_path):
    rng = random.Random(11)
    cases = []
    for _ in range(3000):
        ay, sy = rng.randrange(2000, 2027), rng.randrange(2000, 2027)
        ay, sy = min(ay, sy), max(ay, sy)
        acq = rng.randrange(50_000_000, 3_000_000_000, 1_000_000)
        cases.append(case(
            sale_price=max(0, acq + rng.randrange(-200_000_000, 3_000_000_000, 1_000_000)), acq_price=acq,
            expenses=rng.choice([0, rng.randrange(0, 100_000_000)]), homes=rng.randrange(1, 5),
            residence_years=rng.randrange(0, 15), special_one_home=rng.random() < 0.2,
            regulated_at_sale=rng.random() < 0.5, regulated_at_acq=rng.random() < 0.5,
            acq_date=f"{ay}-{rng.randrange(1, 13):02d}-{rng.randrange(1, 29):02d}",
            sale_date=f"{sy}-{rng.randrange(1, 13):02d}-{rng.randrange(1, 29):02d}",
        ))
    (tmp_path / "in.json").write_text(json.dumps({"C": C, "cases": cases}, ensure_ascii=False))
    script = (
        f"const e=require({json.dumps(str(JS))});const fs=require('fs');"
        f"const d=JSON.parse(fs.readFileSync({json.dumps(str(tmp_path / 'in.json'))}));"
        "process.stdout.write(JSON.stringify(d.cases.map(c=>e.compute(d.C,c))));"
    )
    out = json.loads(subprocess.run(["node", "-e", script], capture_output=True, text=True, check=True).stdout)
    for c, js in zip(cases, out):
        assert compute(C, c) == js, c
