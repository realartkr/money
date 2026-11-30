"""국가법령정보센터에서 받은 '근로소득 간이세액표'(소득세법 시행령 별표 2) PDF를 JSON 으로 바꾼다.

매년 간이세액표가 개정되면:
  1. law.go.kr 에서 소득세법 시행령 [별표 2] PDF 를 받는다.
  2. python tools/parse_withholding_pdf.py 받은파일.pdf src/autoblog/calc/data/withholding_YYYY-MM.json "개정 정보"
  3. 해당 연도 요율 파일(src/autoblog/calc/data/YYYY.yaml)의 withholding_table 을 새 파일 이름으로 바꾼다.

필요 패키지: pip install pdfplumber
"""

from __future__ import annotations

import json
import re
import sys

import pdfplumber

ROW = re.compile(r"^([\d,]+) ([\d,]+) ((?:(?:[\d,]+|-) ){10}(?:[\d,]+|-))$")
TOP = re.compile(r"^10,000천원 ((?:[\d,]+ ){10}[\d,]+)$")


def num(s: str) -> int:
    return 0 if s == "-" else int(s.replace(",", ""))


def parse(pdf_path: str) -> dict:
    rows, top = [], None
    with pdfplumber.open(pdf_path) as pdf:
        text = "\n".join(page.extract_text() or "" for page in pdf.pages)
    for line in text.splitlines():
        line = line.strip()
        if m := ROW.match(line):
            lo, hi = num(m.group(1)), num(m.group(2))
            rows.append([lo, hi] + [num(v) for v in m.group(3).split()])
        elif m := TOP.match(line):
            top = [num(v) for v in m.group(1).split()]
    if not rows or top is None:
        raise SystemExit("표를 찾지 못했습니다. PDF 형식이 바뀌었는지 확인하세요.")
    # 검증: 구간이 빈틈없이 이어지고, 세액이 줄어들지 않아야 한다
    for prev, cur in zip(rows, rows[1:]):
        if prev[1] != cur[0]:
            raise SystemExit(f"구간이 끊겼습니다: {prev[:2]} → {cur[:2]}")
        for k in range(2, 13):
            if cur[k] < prev[k]:
                raise SystemExit(f"세액이 줄어드는 구간: {cur[:2]} 가족 {k - 1}명")
    if rows[-1][1] != 10000:
        raise SystemExit(f"마지막 구간이 10,000천원이 아닙니다: {rows[-1][:2]}")
    return {"rows": rows, "top": top}


if __name__ == "__main__":
    src, out = sys.argv[1], sys.argv[2]
    note = sys.argv[3] if len(sys.argv) > 3 else ""
    data = parse(src)
    data = {"source": note, "unit": "월급여액 구간은 천원 단위 [이상, 미만), 세액은 원", **data}
    with open(out, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, separators=(",", ":"))
    print(f"{len(data['rows'])}개 구간 저장: {out}")
