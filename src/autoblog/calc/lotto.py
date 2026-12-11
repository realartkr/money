"""복권 당첨금(일시금) 세금·실수령액 계산.

근거 (2026-12-11 국가법령정보센터 현행 원문 확인)
- 소득세법 제14조 제3항 제8호: 복권 당첨금은 분리과세 기타소득 (원천징수로 끝)
- 소득세법 제84조 제2호: 복권 당첨금이 건별 200만 원 이하면 과세하지 않음
- 소득세법 제129조 제1항 제6호: 기타소득 20%, 복권 당첨금 중 3억 원 초과분 30%
- 지방세법 제103조의13: 원천징수 소득세의 10%를 개인지방소득세로 특별징수
- 세액의 10원 미만은 버림 (국고금관리법 제47조)
"""

from __future__ import annotations

TAX_FREE_LIMIT = 2_000_000
HIGH_THRESHOLD = 300_000_000
BASE_RATE = 20
HIGH_RATE = 30
LOCAL_RATE = 10

CHECKED_AT = "2026-12-11"
SOURCES = [
    {"name": "소득세법 제14조 제3항 제8호(분리과세기타소득), 제84조(기타소득의 과세최저한), 제129조 제1항 제6호(원천징수세율)",
     "url": "https://www.law.go.kr/법령/소득세법"},
    {"name": "지방세법 제103조의13(특별징수의무, 원천징수 소득세의 10%)", "url": "https://www.law.go.kr/법령/지방세법"},
    {"name": "복권 및 복권기금법 제9조(당첨금 소멸시효 1년), 제10조(당첨자 보호)",
     "url": "https://www.law.go.kr/법령/복권및복권기금법"},
]


def _floor10(n: int) -> int:
    return n // 10 * 10


def compute(prize: int, expense: int = 0) -> dict:
    prize = max(0, int(prize))
    expense = min(max(0, int(expense)), prize)
    if prize <= TAX_FREE_LIMIT:
        return dict(prize=prize, expense=expense, income=0, tax_base=0, tax_high=0, tax=0, local_tax=0, total=0,
                    net=prize, rate=0.0, tax_free=True)
    income = prize - expense
    low = min(income, HIGH_THRESHOLD)
    high = max(0, income - HIGH_THRESHOLD)
    tax_base = low * BASE_RATE // 100
    tax_high = high * HIGH_RATE // 100
    tax = _floor10(tax_base + tax_high)
    local_tax = _floor10(tax * LOCAL_RATE // 100)
    total = tax + local_tax
    return dict(prize=prize, expense=expense, income=income, tax_base=tax_base, tax_high=tax_high, tax=tax,
                local_tax=local_tax, total=total, net=prize - total, rate=total / prize * 100, tax_free=False)
