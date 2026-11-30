"""연도별 급여 공제 기준을 읽어 계산 엔진이 쓰는 형태로 만든다.

같은 데이터를 파이썬(표 생성)과 자바스크립트(브라우저 계산기)가 함께 쓴다.
"""

from __future__ import annotations

import json
from pathlib import Path

import yaml

DATA_DIR = Path(__file__).parent / "data"


class RatesError(ValueError):
    pass


def available_years() -> list[int]:
    return sorted(int(p.stem) for p in DATA_DIR.glob("[0-9][0-9][0-9][0-9].yaml"))


def load_rates(year: int) -> dict:
    path = DATA_DIR / f"{year}.yaml"
    if not path.exists():
        have = ", ".join(map(str, available_years())) or "없음"
        raise RatesError(
            f"{year}년 공제 기준 파일이 없습니다 ({path.name}). 있는 연도: {have}. "
            "새 연도 요율이 발표되면 calc/data/ 에 파일을 추가하세요 (README '계산기' 참고)."
        )
    raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    table = json.loads((DATA_DIR / raw["withholding_table"]).read_text(encoding="utf-8"))
    c = raw["child_credit"]
    return {
        "year": raw["year"],
        "checked_at": str(raw.get("checked_at", "")),
        "table_source": table.get("source", ""),
        "rows": table["rows"],
        "top": table["top"],
        "high": raw["withholding_high"],
        "child": [c["one"], c["two"], c["per_extra"]],
        "pension": {
            "ppm": raw["pension"]["employee_ppm"],
            "periods": [
                {"from": str(p["from"]), "to": str(p["to"]), "min": p["min_base"], "max": p["max_base"]}
                for p in raw["pension"]["periods"]
            ],
        },
        "health_ppm": raw["health"]["total_ppm"],
        "ltc_ppm": raw["long_term_care"]["ppm"],
        "employment_ppm": raw["employment"]["employee_ppm"],
        "nontaxable_default": raw["defaults"]["nontaxable_monthly"],
        "sources": raw.get("sources", []),
    }
