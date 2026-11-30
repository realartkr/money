"""블로그 고정 페이지(계산기·표) HTML 만들기.

블로거 페이지 본문에 그대로 넣을 수 있는 HTML 조각을 만든다.
- 스타일은 .abc 클래스 안에서만 적용돼 블로그 테마와 섞이지 않는다.
- 블로거가 줄바꿈을 <br> 로 바꾸는 경우에 대비해 <style>/<script> 는 한 줄로 압축한다.
"""

from __future__ import annotations

import html
import json
import re
from dataclasses import dataclass
from pathlib import Path

from .rates import available_years, load_rates
from .salary import compute

ASSETS = Path(__file__).parent / "assets"


@dataclass
class Page:
    slug: str
    title: str
    html: str
    description: str


def won(n: int) -> str:
    return f"{n:,}"


def man(n: int) -> str:
    """연봉 표기: 35,000,000 → '3,500만 원', 100,000,000 → '1억 원', 125,000,000 → '1억 2,500만 원'."""
    eok, rest = divmod(n // 10_000, 10_000)
    if eok and rest:
        return f"{eok}억 {rest:,}만 원"
    if eok:
        return f"{eok}억 원"
    return f"{rest:,}만 원"


def _one_line_js(src: str) -> str:
    src = re.sub(r"/\*.*?\*/", "", src, flags=re.DOTALL)
    lines = []
    for line in src.splitlines():
        line = re.sub(r"(^|\s)//.*$", "", line).strip()
        if line:
            lines.append(line)
    return " ".join(lines)


def _one_line_css(src: str) -> str:
    return re.sub(r"\s+", " ", src).strip()


CSS = """
.abc{--abc-ink:#1f2328;--abc-sub:#59636e;--abc-line:#d8dee4;--abc-soft:#f4f6f8;--abc-accent:#0b6bcb;--abc-good:#1a7f37;
 color:var(--abc-ink);background:#fff;font-size:16px;line-height:1.7;max-width:880px;margin:0 auto;padding:4px 0}
.abc *{box-sizing:border-box}
.abc h2{font-size:1.25em;margin:1.6em 0 .6em}
.abc p,.abc li{color:var(--abc-ink)}
.abc .abc-sub{color:var(--abc-sub);font-size:.92em}
.abc .abc-card{border:1px solid var(--abc-line);border-radius:12px;padding:16px;margin:16px 0;background:#fff}
.abc .abc-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(200px,1fr));gap:12px}
.abc label{display:block;font-weight:600;font-size:.92em;margin-bottom:4px}
.abc input,.abc select{width:100%;font-size:16px;padding:10px 12px;border:1px solid var(--abc-line);border-radius:8px;background:#fff;color:var(--abc-ink)}
.abc .abc-hint{color:var(--abc-sub);font-size:.85em;margin-top:2px;min-height:1.3em}
.abc button{font-size:16px;font-weight:700;padding:12px 18px;border:0;border-radius:8px;background:var(--abc-accent);color:#fff;cursor:pointer;margin-top:12px;width:100%}
.abc .abc-big{font-size:2em;font-weight:800;color:var(--abc-good);margin:4px 0}
.abc .abc-tablewrap{overflow-x:auto;-webkit-overflow-scrolling:touch;border:1px solid var(--abc-line);border-radius:10px}
.abc table{border-collapse:collapse;width:100%;font-size:.9em;font-variant-numeric:tabular-nums}
.abc th,.abc td{padding:7px 9px;border-bottom:1px solid var(--abc-line);text-align:right;white-space:nowrap}
.abc th{background:var(--abc-soft);position:sticky;top:0;font-weight:700}
.abc td:first-child,.abc th:first-child{text-align:left;position:sticky;left:0;background:#fff}
.abc th:first-child{background:var(--abc-soft);z-index:1}
.abc .abc-net{font-weight:800;color:var(--abc-good)}
.abc tr.abc-mark td{background:#fff8e6}
.abc .abc-jump{display:flex;flex-wrap:wrap;gap:6px;margin:8px 0 12px}
.abc .abc-jump a{font-size:.85em;padding:4px 10px;border:1px solid var(--abc-line);border-radius:999px;text-decoration:none;color:var(--abc-accent)}
.abc .abc-note{background:var(--abc-soft);border-radius:10px;padding:12px 14px;font-size:.92em}
"""


def _sources_html(R: dict) -> str:
    items = "".join(
        f'<li><a href="{html.escape(s["url"])}" target="_blank" rel="noopener">{html.escape(s["name"])}</a></li>'
        for s in R["sources"]
    )
    return f"<h2>계산 근거 (공식 출처)</h2><ul class=\"abc-sub\">{items}</ul>"


def _basis_html(R: dict) -> str:
    p = R["pension"]
    periods = " / ".join(f"{x['from'][:7]}~{x['to'][:7]}: {won(x['min'])}~{won(x['max'])}원" for x in p["periods"])
    ltc_share = R["ltc_ppm"] / R["health_ppm"] * 100
    return f"""<h2>{R['year']}년 계산 기준</h2>
<ul>
<li><b>국민연금</b>: 기준소득월액의 {p['ppm'] / 10000:g}% (근로자 부담). 기준소득월액 상·하한 {periods}</li>
<li><b>건강보험</b>: 보수월액의 {R['health_ppm'] / 20000:g}% (보험료율 {R['health_ppm'] / 10000:g}%의 절반)</li>
<li><b>장기요양보험</b>: 건강보험료 × {R['ltc_ppm'] / 10000:g}% ÷ {R['health_ppm'] / 10000:g}% (건강보험료의 약 {ltc_share:.2f}%)</li>
<li><b>고용보험</b>: 보수월액의 {R['employment_ppm'] / 10000:g}%</li>
<li><b>소득세</b>: 근로소득 간이세액표(소득세법 시행령 별표 2) 100% 기준, 8~20세 자녀 공제 반영</li>
<li><b>지방소득세</b>: 소득세의 10%</li>
<li>보험료·세액의 10원 미만은 버립니다(국민연금법 제117조 등 국고금관리법 준용).</li>
</ul>"""


# ───────────────────────── 연봉 실수령액 표 ─────────────────────────


def salary_table_page(year: int, *, start: int = 10_000_000, end: int = 200_000_000, step: int = 1_000_000) -> Page:
    R = load_rates(year)
    on_date = R["pension"]["periods"][-1]["from"]  # 표는 그해 하반기(7월~) 기준
    nontax = R["nontaxable_default"]
    rows_html, jumps = [], []
    for salary in range(start, end + 1, step):
        r = compute(R, annual_salary=salary, family=1, children=0, on_date=on_date)
        anchor = ""
        if salary % 10_000_000 == 0:
            aid = f"s{salary // 10_000_000}"
            anchor = f' id="{aid}"'
            jumps.append(f'<a href="#{aid}">{man(salary).replace(" 원", "")}</a>')
        mark = ' class="abc-mark"' if salary % 10_000_000 == 0 else ""
        rows_html.append(
            f"<tr{mark}><td{anchor}><b>{man(salary)}</b></td><td class=\"abc-net\">{won(r['net'])}</td>"
            f"<td>{won(r['monthly'])}</td><td>{won(r['deductions'])}</td>"
            f"<td>{won(r['pension'])}</td><td>{won(r['health'])}</td><td>{won(r['ltc'])}</td>"
            f"<td>{won(r['employment'])}</td><td>{won(r['income_tax'])}</td><td>{won(r['local_tax'])}</td></tr>"
        )
    first_half = R["pension"]["periods"][0]
    diff = (R["pension"]["periods"][-1]["max"] - first_half["max"]) * R["pension"]["ppm"] // 1_000_000
    sample = compute(R, annual_salary=50_000_000, on_date=on_date)
    title = f"{year}년 연봉 실수령액 표 ({man(start)} ~ {man(end)})"
    body = f"""<div class="abc"><style>{_one_line_css(CSS)}</style>
<p>{year}년 4대보험 요율과 근로소득 간이세액표를 적용해 연봉 {man(start)}부터 {man(end)}까지 {man(step).replace(' 원', '')} 단위로 월 실수령액을 계산한 표입니다.
예를 들어 연봉 5,000만 원이면 매달 약 <b>{won(sample['net'])}원</b>을 받습니다.</p>
<div class="abc-note"><b>표의 조건</b>: 비과세 {won(nontax)}원(식대) · 부양가족 1명(본인) · 8~20세 자녀 없음 · 국민연금 상한은 {first_half['to'][:4]}년 7월 이후 기준.
부양가족·자녀·비과세 금액이 다르면 <b>연봉 실수령액 계산기</b>로 직접 계산해 보세요.</div>
<h2>연봉 구간 바로가기</h2><div class="abc-jump">{''.join(jumps)}</div>
<div class="abc-tablewrap"><table>
<thead><tr><th>연봉</th><th>월 실수령액</th><th>월 급여</th><th>공제 합계</th><th>국민연금</th><th>건강보험</th><th>장기요양</th><th>고용보험</th><th>소득세</th><th>지방소득세</th></tr></thead>
<tbody>{''.join(rows_html)}</tbody></table></div>
<p class="abc-sub">단위: 원. 월 급여 = 연봉 ÷ 12 (상여금 없이 매달 같은 금액을 받는다고 가정).</p>
{_basis_html(R)}
<h2>알아두면 좋은 점</h2>
<ul>
<li>1~6월에는 국민연금 기준소득월액 상한이 {won(first_half['max'])}원이라, 월 과세급여가 이보다 많으면 하반기보다 국민연금이 월 최대 {won(diff)}원 적게 빠집니다.</li>
<li>회사가 원천징수 비율을 80%나 120%로 정했다면 소득세가 그만큼 달라집니다. 차이는 연말정산에서 정산됩니다.</li>
<li>실제 급여명세서는 회사의 비과세 항목(자가운전보조금, 육아수당 등)과 상여금 지급 방식에 따라 다를 수 있습니다.</li>
</ul>
{_sources_html(R)}
<p class="abc-sub">기준 확인일: {R['checked_at']} · 이 표는 참고용 추정치이며, 정확한 금액은 회사 급여명세서를 확인하세요.</p>
</div>"""
    return Page(
        slug=f"salary-table-{year}",
        title=title,
        html=_compact(body),
        description=f"{year}년 기준 연봉 {man(start)}~{man(end)} 월 실수령액과 4대보험·소득세 공제액 표",
    )


# ───────────────────────── 연봉 실수령액 계산기 ─────────────────────────


def salary_calculator_page(year: int) -> Page:
    R = load_rates(year)
    js_engine = _one_line_js((ASSETS / "salary.js").read_text(encoding="utf-8"))
    data = json.dumps({k: R[k] for k in (
        "year", "rows", "top", "high", "child", "pension", "health_ppm", "ltc_ppm", "employment_ppm", "nontaxable_default"
    )}, ensure_ascii=False, separators=(",", ":"))
    ui_js = _one_line_js("""
(function(){
  var R = window.__ABC_SALARY_R__, E = window.AutoblogSalary;
  function $(id){ return document.getElementById(id); }
  function num(v){ return Math.max(0, Math.floor(Number(String(v).replace(/[^0-9]/g, "")) || 0)); }
  function fmt(n){ return n.toLocaleString("ko-KR"); }
  function hangul(n){
    if (!n) return "";
    var eok = Math.floor(n / 100000000), man = Math.floor((n % 100000000) / 10000), s = "";
    if (eok) s += eok + "억 ";
    if (man) s += fmt(man) + "만 ";
    return s + "원";
  }
  function today(){
    var d = new Date(), m = d.getMonth() + 1, day = d.getDate();
    if (d.getFullYear() !== R.year) return R.year + "-07-01";
    return R.year + "-" + (m < 10 ? "0" : "") + m + "-" + (day < 10 ? "0" : "") + day;
  }
  function run(){
    var salary = num($("abc-salary").value);
    $("abc-salary-hint").textContent = hangul(salary);
    $("abc-nontax-hint").textContent = hangul(num($("abc-nontax").value));
    var half = $("abc-half").value;
    var onDate = half === "auto" ? today() : (half === "h1" ? R.year + "-03-01" : R.year + "-09-01");
    var r = E.compute(R, {
      annualSalary: salary, nontaxableMonthly: num($("abc-nontax").value),
      family: num($("abc-family").value) || 1, children: num($("abc-children").value), onDate: onDate
    });
    $("abc-net").textContent = fmt(r.net) + "원";
    $("abc-net-annual").textContent = "연 환산 약 " + fmt(r.net_annual) + "원 (월 급여 " + fmt(r.monthly) + "원)";
    var items = [["국민연금", r.pension], ["건강보험", r.health], ["장기요양보험", r.ltc], ["고용보험", r.employment],
                 ["소득세", r.income_tax], ["지방소득세", r.local_tax], ["공제 합계", r.deductions]];
    var html = "";
    for (var i = 0; i < items.length; i++) {
      var last = i === items.length - 1;
      html += "<tr><td>" + (last ? "<b>" + items[i][0] + "</b>" : items[i][0]) + "</td><td>" + (last ? "<b>" + fmt(items[i][1]) + "원</b>" : fmt(items[i][1]) + "원") + "</td></tr>";
    }
    $("abc-breakdown").innerHTML = html;
    $("abc-period").textContent = "국민연금 상·하한 적용 기간: " + r.pension_period;
  }
  var ids = ["abc-salary", "abc-nontax", "abc-family", "abc-children", "abc-half"];
  for (var i = 0; i < ids.length; i++) { $(ids[i]).addEventListener("input", run); $(ids[i]).addEventListener("change", run); }
  $("abc-go").addEventListener("click", run);
  run();
})();
""")
    family_opts = "".join(f'<option value="{n}"{" selected" if n == 1 else ""}>{n}명</option>' for n in range(1, 12))
    child_opts = "".join(f'<option value="{n}">{n}명</option>' for n in range(0, 7))
    sample = compute(R, annual_salary=40_000_000, on_date=R["pension"]["periods"][-1]["from"])
    body = f"""<div class="abc"><style>{_one_line_css(CSS)}</style>
<p>연봉을 넣으면 {R['year']}년 기준 4대보험과 소득세를 빼고 매달 통장에 들어오는 <b>실수령액</b>을 바로 계산합니다.
(예: 연봉 4,000만 원 → 월 약 {won(sample['net'])}원)</p>
<div class="abc-card">
<div class="abc-grid">
<div><label for="abc-salary">연봉 (원)</label><input id="abc-salary" inputmode="numeric" value="40000000"><div class="abc-hint" id="abc-salary-hint"></div></div>
<div><label for="abc-nontax">월 비과세액 (원)</label><input id="abc-nontax" inputmode="numeric" value="{R['nontaxable_default']}"><div class="abc-hint" id="abc-nontax-hint"></div></div>
<div><label for="abc-family">부양가족 수 (본인 포함)</label><select id="abc-family">{family_opts}</select><div class="abc-hint">본인·배우자도 각각 1명</div></div>
<div><label for="abc-children">8세~20세 자녀 수</label><select id="abc-children">{child_opts}</select><div class="abc-hint">부양가족 수에 포함된 자녀 중</div></div>
<div><label for="abc-half">국민연금 기준</label><select id="abc-half"><option value="auto">오늘 날짜 기준</option><option value="h1">1~6월</option><option value="h2">7~12월</option></select><div class="abc-hint">매년 7월 상한액이 바뀝니다</div></div>
</div>
<button type="button" id="abc-go">계산하기</button>
</div>
<div class="abc-card" aria-live="polite">
<div class="abc-sub">월 실수령액</div>
<div class="abc-big" id="abc-net">-</div>
<div class="abc-sub" id="abc-net-annual"></div>
<div class="abc-tablewrap" style="margin-top:12px"><table><tbody id="abc-breakdown"></tbody></table></div>
<p class="abc-sub" id="abc-period"></p>
</div>
<noscript><p>이 계산기는 자바스크립트가 필요합니다. 연봉별 금액은 연봉 실수령액 표를 참고하세요.</p></noscript>
{_basis_html(R)}
<h2>자주 묻는 질문</h2>
<p><b>비과세액에는 무엇을 넣나요?</b><br>회사에서 받는 식대(월 20만 원까지), 자가운전보조금(월 20만 원까지), 6세 이하 자녀 보육수당(월 20만 원까지) 등 세금이 붙지 않는 금액의 월 합계입니다. 모르면 기본값(식대 20만 원)을 그대로 두세요.</p>
<p><b>계산 결과가 급여명세서와 조금 달라요.</b><br>회사가 원천징수 비율을 80%·120%로 선택했거나, 상여금을 따로 주거나, 보험료 정산이 있는 달에는 차이가 납니다. 소득세 차이는 연말정산에서 정산됩니다.</p>
{_sources_html(R)}
<p class="abc-sub">기준 확인일: {R['checked_at']} · 참고용 계산 결과입니다.</p>
<script>window.__ABC_SALARY_R__={data};</script>
<script>{js_engine}</script>
<script>{ui_js}</script>
</div>"""
    return Page(
        slug="salary-calculator",
        title=f"연봉 실수령액 계산기 ({R['year']}년 기준)",
        html=_compact(body),
        description=f"{R['year']}년 4대보험·간이세액표 기준 연봉 실수령액 계산기",
    )


def _compact(body: str) -> str:
    """HTML 태그 사이 줄바꿈을 없앤다 (블로거의 자동 <br> 변환 대비)."""
    return re.sub(r">\s*\n\s*<", "><", body).replace("\n", " ")


def build_pages(year: int | None = None) -> list[Page]:
    """계산기는 최신 연도 기준 한 페이지, 연봉표는 연도마다 한 페이지씩 (지난 연도 표도 유지)."""
    years = available_years()
    latest = year or years[-1]
    return [salary_calculator_page(latest)] + [salary_table_page(y) for y in years if y <= latest]


def preview_document(page: Page) -> str:
    """로컬에서 열어 보기 위한 단독 HTML."""
    return (
        '<!doctype html><html lang="ko"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width, initial-scale=1">'
        f"<title>{html.escape(page.title)}</title>"
        '<style>body{margin:0;padding:16px;background:#fff;font-family:-apple-system,"Apple SD Gothic Neo","Malgun Gothic",sans-serif}</style>'
        f"</head><body><h1 style=\"max-width:880px;margin:0 auto 8px;font-size:1.6em\">{html.escape(page.title)}</h1>{page.html}</body></html>"
    )
