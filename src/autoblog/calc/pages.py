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
from .capital_gains import compute as cg_compute
from .capital_gains import load_capital_gains
from .yearend import compute as yearend_compute
from .yearend import load_yearend
from . import lotto as lotto_calc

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
.abc{--abc-page:#ececec;--abc-ink:#1f2328;--abc-sub:#59636e;--abc-line:#d8dee4;--abc-soft:#f4f6f8;--abc-accent:#0b6bcb;--abc-good:#1a7f37;
 color:var(--abc-ink);background:transparent;font-size:16px;line-height:1.7;max-width:880px;margin:0 auto;padding:4px 0}
.abc *{box-sizing:border-box}
.abc h2{font-size:1.25em;margin:1.6em 0 .6em}
.abc p,.abc li{color:var(--abc-ink)}
.abc>p:first-of-type::first-line{color:var(--abc-ink)}
.abc .abc-nd{display:inline-block;width:0;height:0}
.abc .abc-sub{color:var(--abc-sub);font-size:.92em}
.abc .abc-card{border:1px solid var(--abc-line);border-radius:12px;padding:16px;margin:16px 0;background:#fff}
.abc .abc-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(200px,1fr));gap:12px}
.abc label{display:block;font-weight:600;font-size:.92em;margin-bottom:4px}
.abc input,.abc select{width:100%;font-size:16px;padding:10px 12px;border:1px solid var(--abc-line);border-radius:8px;background:#fff;color:var(--abc-ink)}
.abc .abc-hint{color:var(--abc-sub);font-size:.85em;margin-top:2px;min-height:1.3em}
.abc button{font-size:16px;font-weight:700;padding:12px 18px;border:0;border-radius:8px;background:var(--abc-accent);color:#fff;cursor:pointer;margin-top:12px;width:100%}
.abc .abc-big{font-size:2em;font-weight:800;color:var(--abc-good);margin:4px 0}
.abc .abc-tablewrap{overflow-x:auto;-webkit-overflow-scrolling:touch;border:1px solid var(--abc-line);border-radius:10px;background:#fff}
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
.abc .abc-search{position:sticky;top:0;z-index:5;background:var(--abc-page);padding:8px 0 0}
.abc .abc-seg{display:flex;gap:6px;margin-bottom:6px}
.abc .abc-seg button{margin:0;width:auto;flex:1;padding:6px 8px;font-size:14px;background:var(--abc-soft);color:var(--abc-ink);border:1px solid var(--abc-line)}
.abc .abc-seg button[aria-pressed=true]{background:var(--abc-accent);color:#fff;border-color:var(--abc-accent)}
.abc .abc-searchrow{display:flex;gap:6px}
.abc .abc-searchrow input{flex:1;min-width:0}
.abc .abc-searchrow input{padding:8px 12px}
.abc .abc-searchrow button{margin:0;width:auto;padding:8px 18px}
.abc .abc-found{font-size:.88em;line-height:1.5;color:var(--abc-sub);margin:4px 0 6px;min-height:1.5em}
.abc .abc-found b{color:var(--abc-ink)}
.abc .abc-headwrap{display:none;overflow:hidden;border:1px solid var(--abc-line);border-bottom:0;border-radius:10px 10px 0 0;background:#fff}
.abc .abc-headwrap table{table-layout:fixed}
.abc.abc-js .abc-headwrap{display:block}
.abc.abc-js #abc-box{border-top:0;border-radius:0 0 10px 10px}
.abc.abc-js #abc-table thead th{line-height:0;padding-top:0;padding-bottom:0;border-bottom:0;color:transparent;height:0}
.abc thead th{z-index:2}
.abc thead th:first-child{z-index:3}
.abc tr.abc-hit td{background:#d8f3df}
.abc #abc-table td:nth-child(2),.abc .abc-headwrap th:nth-child(2){position:sticky;left:var(--abc-c1,96px);z-index:1;background:#fff;box-shadow:inset -1px 0 0 var(--abc-line)}
.abc .abc-headwrap th:nth-child(2){background:var(--abc-soft);z-index:3}
.abc #abc-table tr.abc-mark td{background:#fff8e6}
.abc #abc-table tr.abc-hit td{background:#d8f3df}
.abc .abc-jump a{cursor:pointer}
.abc table.abc-kv td{white-space:normal;position:static}
.abc table.abc-kv td:last-child{white-space:nowrap;text-align:right;width:1%}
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
    for i, salary in enumerate(range(start, end + 1, step)):
        r = compute(R, annual_salary=salary, family=1, children=0, on_date=on_date)
        anchor = ""
        if salary % 10_000_000 == 0:
            aid = f"s{salary // 10_000_000}"
            anchor = f' id="{aid}"'
            jumps.append(f'<a href="#{aid}" data-i="{i}">{man(salary).replace(" 원", "")}</a>')
        mark = ' class="abc-mark"' if salary % 10_000_000 == 0 else ""
        rows_html.append(
            f'<tr{mark} data-s="{salary}" data-n="{r["net"]}"><td{anchor}><b>{man(salary)}</b></td>'
            f"<td class=\"abc-net\">{won(r['net'])}</td>"
            f"<td>{won(r['monthly'])}</td><td>{won(r['deductions'])}</td>"
            f"<td>{won(r['pension'])}</td><td>{won(r['health'])}</td><td>{won(r['ltc'])}</td>"
            f"<td>{won(r['employment'])}</td><td>{won(r['income_tax'])}</td><td>{won(r['local_tax'])}</td></tr>"
        )
    first_half = R["pension"]["periods"][0]
    diff = (R["pension"]["periods"][-1]["max"] - first_half["max"]) * R["pension"]["ppm"] // 1_000_000
    sample = compute(R, annual_salary=50_000_000, on_date=on_date)
    title = f"{year}년 연봉 실수령액 표 ({man(start)} ~ {man(end)})"
    search_js = _one_line_js(TABLE_SEARCH_JS)
    body = f"""<div class="abc"><style>{_one_line_css(CSS)}</style>
<p>{year}년 4대보험 요율과 근로소득 간이세액표를 적용해 연봉 {man(start)}부터 {man(end)}까지 {man(step).replace(' 원', '')} 단위로 월 실수령액을 계산한 표입니다.
예를 들어 연봉 5,000만 원이면 매달 약 <b>{won(sample['net'])}원</b>을 받습니다.</p>
<div class="abc-note"><b>표의 조건</b>: 비과세 {won(nontax)}원(식대) · 부양가족 1명(본인) · 8~20세 자녀 없음 · 국민연금 상한은 {first_half['to'][:4]}년 7월 이후 기준.
부양가족·자녀·비과세 금액이 다르면 <b>연봉 실수령액 계산기</b>로 직접 계산해 보세요.</div>
<h2>연봉 구간 바로가기</h2><div class="abc-jump" id="abc-jump">{''.join(jumps)}</div>
<div class="abc-search" id="abc-search">
<div class="abc-seg" role="group" aria-label="검색 기준"><button type="button" data-mode="salary" aria-pressed="true">연봉으로 찾기</button><button type="button" data-mode="net" aria-pressed="false">월 실수령액으로 찾기</button></div>
<div class="abc-searchrow"><input id="abc-q" autocomplete="off" placeholder="예: 5천, 4,500만, 1억2천" aria-label="찾을 금액"><button type="button" id="abc-find">찾기</button></div>
<div class="abc-found" id="abc-found" aria-live="polite">연봉이나 내 월급(실수령액)을 넣으면 해당 줄로 이동합니다.</div>
<div class="abc-headwrap" id="abc-headwrap" aria-hidden="true"></div>
</div>
<div class="abc-tablewrap" id="abc-box"><table id="abc-table">
<thead><tr><th>연봉</th><th>월 실수령액</th><th>월 급여</th><th>공제 합계</th><th>국민연금</th><th>건강보험</th><th>장기요양</th><th>고용보험</th><th>소득세</th><th>지방소득세</th></tr></thead>
<tbody>{''.join(rows_html)}</tbody></table></div>
<p class="abc-sub">단위: 원. 월 급여 = 연봉 ÷ 12 (상여금 없이 매달 같은 금액을 받는다고 가정). 화면을 내려도 검색창과 머리줄은 위에 고정되고, 표를 옆으로 밀어도 연봉 칸은 고정됩니다.</p>
{_basis_html(R)}
<h2>알아두면 좋은 점</h2>
<ul>
<li>1~6월에는 국민연금 기준소득월액 상한이 {won(first_half['max'])}원이라, 월 과세급여가 이보다 많으면 하반기보다 국민연금이 월 최대 {won(diff)}원 적게 빠집니다.</li>
<li>회사가 원천징수 비율을 80%나 120%로 정했다면 소득세가 그만큼 달라집니다. 차이는 연말정산에서 정산됩니다.</li>
<li>실제 급여명세서는 회사의 비과세 항목(자가운전보조금, 육아수당 등)과 상여금 지급 방식에 따라 다를 수 있습니다.</li>
</ul>
{_sources_html(R)}
<p class="abc-sub">기준 확인일: {R['checked_at']} · 이 표는 참고용 추정치이며, 정확한 금액은 회사 급여명세서를 확인하세요.</p>
<script>{search_js}</script>
</div>"""
    return Page(
        slug=f"salary-table-{year}",
        title=title,
        html=_compact(body),
        description=f"{year}년 기준 연봉 {man(start)}~{man(end)} 월 실수령액과 4대보험·소득세 공제액 표 (연봉·월급으로 검색)",
    )


# 연봉표 검색: 연봉 → 해당 줄, 월 실수령액 → 그 금액을 받는 연봉 줄 (표 안의 data-s, data-n 값을 사용)
TABLE_SEARCH_JS = """
(function(){
  var root = document.getElementById("abc-search").parentNode;
  var box = document.getElementById("abc-box"), bar = document.getElementById("abc-search");
  var table = document.getElementById("abc-table"), headwrap = document.getElementById("abc-headwrap");
  var headTable = document.createElement("table");
  headTable.appendChild(table.tHead.cloneNode(true));
  headwrap.appendChild(headTable);
  root.className += " abc-js";
  function syncWidths(){
    var src = table.tHead.rows[0].cells, dst = headTable.tHead.rows[0].cells;
    headTable.style.width = table.offsetWidth + "px";
    root.style.setProperty("--abc-c1", src[0].getBoundingClientRect().width + "px");
    for (var c = 0; c < src.length; c++) { var w = src[c].getBoundingClientRect().width + "px"; dst[c].style.width = w; dst[c].style.minWidth = w; dst[c].style.maxWidth = w; }
    headwrap.scrollLeft = box.scrollLeft;
  }
  box.addEventListener("scroll", function(){ headwrap.scrollLeft = box.scrollLeft; });
  window.addEventListener("resize", syncWidths);
  syncWidths();
  var q = document.getElementById("abc-q"), found = document.getElementById("abc-found");
  var trs = box.querySelectorAll("tbody tr"), rows = [], mode = "salary", timer = null, last = null;
  for (var i = 0; i < trs.length; i++) rows.push({ tr: trs[i], s: Number(trs[i].getAttribute("data-s")), n: Number(trs[i].getAttribute("data-n")) });
  function fmt(n){ return (Math.round(n) || 0).toLocaleString("ko-KR"); }
  function manStr(n){
    var e = Math.floor(n / 100000000), m = Math.round((n % 100000000) / 10000), out = "";
    if (m === 10000) { e += 1; m = 0; }
    if (e) out += e + "억 ";
    if (m) out += fmt(m) + "만 ";
    return (out || "0 ") + "원";
  }
  function parseAmount(raw){
    var s = String(raw).replace(/[\\s,원]/g, "");
    if (!s) return 0;
    if (!/[억만천]/.test(s)) {
      var n = Number(s);
      if (!isFinite(n) || n <= 0) return 0;
      return n < 100000 ? Math.round(n * 10000) : Math.round(n);
    }
    var total = 0, rest = s, i = rest.indexOf("억");
    if (i >= 0) { total += (Number(rest.slice(0, i)) || 0) * 100000000; rest = rest.slice(i + 1); }
    if (rest) {
      var j = rest.indexOf("만"), part = j >= 0 ? rest.slice(0, j) : rest, k = part.indexOf("천"), v = 0;
      if (k >= 0) v = (k === 0 ? 1 : (Number(part.slice(0, k)) || 0)) * 1000 + (Number(part.slice(k + 1)) || 0);
      else v = Number(part) || 0;
      total += v * 10000;
    }
    return Math.round(total);
  }
  function go(idx){
    var r = rows[idx];
    if (last) last.classList.remove("abc-hit");
    r.tr.classList.add("abc-hit"); last = r.tr;
    box.scrollLeft = 0; headwrap.scrollLeft = 0;
    var y = window.pageYOffset + r.tr.getBoundingClientRect().top - bar.offsetHeight - 6;
    window.scrollTo(0, Math.max(0, y));
  }
  function find(){
    var t = parseAmount(q.value);
    if (!t) { found.textContent = "금액을 숫자로 넣어 주세요. 예: 5천, 4,500만, 350만, 1억2천"; return; }
    var first = rows[0], lastRow = rows[rows.length - 1], idx;
    if (mode === "salary") {
      var step = rows[1].s - first.s;
      idx = Math.min(rows.length - 1, Math.max(0, Math.round((t - first.s) / step)));
      var r = rows[idx], note = (t < first.s || t > lastRow.s) ? " (표 범위 밖이라 가장 가까운 줄로 이동)" : "";
      found.innerHTML = "연봉 <b>" + manStr(t) + "</b> → 월 실수령액 <b>" + fmt(r.n) + "원</b>" + (r.s !== t ? " (" + manStr(r.s) + " 줄)" : "") + note;
    } else {
      if (t <= first.n) { idx = 0; found.innerHTML = "월 " + fmt(t) + "원은 표의 가장 낮은 연봉(" + manStr(first.s) + ", 월 " + fmt(first.n) + "원)보다 적습니다."; }
      else if (t >= lastRow.n) { idx = rows.length - 1; found.innerHTML = "월 " + fmt(t) + "원은 표의 가장 높은 연봉(" + manStr(lastRow.s) + ", 월 " + fmt(lastRow.n) + "원)보다 많습니다."; }
      else {
        var hi = 0;
        while (rows[hi].n < t) hi++;
        var lo = hi - 1, a = rows[lo], b = rows[hi];
        var est = a.s + (t - a.n) / (b.n - a.n) * (b.s - a.s);
        est = Math.round(est / 100000) * 100000;
        idx = (t - a.n) <= (b.n - t) ? lo : hi;
        found.innerHTML = "월 실수령액 <b>" + fmt(t) + "원</b>을 받으려면 연봉 약 <b>" + manStr(est) + "</b> (" + manStr(rows[idx].s) + " 줄: 월 " + fmt(rows[idx].n) + "원)";
      }
    }
    go(idx);
  }
  var segs = bar.querySelectorAll("[data-mode]");
  for (var k = 0; k < segs.length; k++) segs[k].addEventListener("click", function(){
    mode = this.getAttribute("data-mode");
    for (var m = 0; m < segs.length; m++) segs[m].setAttribute("aria-pressed", segs[m] === this ? "true" : "false");
    q.placeholder = mode === "salary" ? "예: 5천, 4,500만, 1억2천" : "예: 350만, 3,500,000";
    if (q.value) find(); else q.focus();
  });
  document.getElementById("abc-find").addEventListener("click", find);
  q.addEventListener("keydown", function(e){ if (e.key === "Enter") { e.preventDefault(); find(); } });
  q.addEventListener("input", function(){ clearTimeout(timer); timer = setTimeout(function(){ if (q.value) find(); }, 500); });
  var chips = document.querySelectorAll("#abc-jump a[data-i]");
  for (var c = 0; c < chips.length; c++) chips[c].addEventListener("click", function(e){ e.preventDefault(); go(Number(this.getAttribute("data-i"))); });
})();
"""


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
<div class="abc-tablewrap" style="margin-top:12px"><table class="abc-kv"><tbody id="abc-breakdown"></tbody></table></div>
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
        slug=salary_calculator_slug(R["year"]),
        title=f"연봉 실수령액 계산기 ({R['year']}년 기준)",
        html=_compact(body),
        description=f"{R['year']}년 4대보험·간이세액표 기준 연봉 실수령액 계산기",
    )


# ───────────────────────── 연말정산 계산기 ─────────────────────────


def yearend_estimates(R: dict, annual: int, nontax_monthly: int, family: int, children_8_20: int) -> dict:
    """연봉으로 1년간 원천징수된 소득세·4대보험을 추정 (상반기·하반기 국민연금 상한 반영)."""
    year = R["year"]
    h1 = compute(R, annual_salary=annual, nontaxable_monthly=nontax_monthly, family=family, children=children_8_20, on_date=f"{year}-03-01")
    h2 = compute(R, annual_salary=annual, nontaxable_monthly=nontax_monthly, family=family, children=children_8_20, on_date=f"{year}-09-01")
    return {
        "salary_total": max(0, annual - nontax_monthly * 12),
        "pension_paid": 6 * (h1["pension"] + h2["pension"]),
        "insurance_paid": 6 * (h1["health"] + h1["ltc"] + h1["employment"] + h2["health"] + h2["ltc"] + h2["employment"]),
        "withheld_tax": 6 * (h1["income_tax"] + h2["income_tax"]),
    }


YEAREND_FIELDS_UI = [
    # (섹션, [(id, 라벨, 도움말, 종류)])  종류: money / count / check / select
    ("기본 정보", True, [
        ("annual", "연봉 (원)", "세전 연봉", "money"),
        ("nontax", "월 비과세액 (원)", "식대 등. 모르면 20만 원", "money"),
        ("withheld_tax", "기납부 소득세 (연간)", "원천징수영수증 '기납부세액'의 소득세. 비우면 자동 추정", "money"),
        ("pension_paid", "국민연금 (연간 본인부담)", "비우면 자동 추정", "money"),
        ("insurance_paid", "건강·장기요양·고용보험 (연간)", "비우면 자동 추정", "money"),
    ]),
    ("부양가족", True, [
        ("spouse", "배우자 공제 (연 소득 100만 원 이하)", "", "check"),
        ("children_basic", "20세 이하 자녀 수", "기본공제 대상 자녀", "count"),
        ("children_credit", "자녀세액공제 대상 자녀 수", "", "count"),
        ("birth_order", "올해 태어나거나 입양한 아이", "", "birth"),
        ("parents", "60세 이상 부모님 수", "연 소득 100만 원 이하, 생계를 같이하는 분", "count"),
        ("elderly70", "그중 70세 이상", "경로우대 추가공제", "count"),
        ("disabled", "장애인 수", "본인·가족 중", "count"),
        ("single_parent", "한부모 (배우자 없이 자녀 부양)", "", "check"),
        ("woman", "부녀자 공제 대상 여성", "근로소득금액 3천만 원 이하", "check"),
    ]),
    ("카드·현금영수증 사용액 (연간)", False, [
        ("card_credit", "신용카드", "", "money"),
        ("card_debit", "체크카드·현금영수증", "", "money"),
        ("card_market", "전통시장", "", "money"),
        ("card_transit", "대중교통", "", "money"),
        ("card_culture", "도서·공연·영화·박물관·체육시설", "총급여 7천만 원 이하만 30%", "money"),
    ]),
    ("보험료·의료비·교육비 (연간)", False, [
        ("ins_general", "보장성 보험료", "100만 원 한도 12%", "money"),
        ("ins_disabled", "장애인전용 보험료", "100만 원 한도 15%", "money"),
        ("med_special", "의료비: 본인·65세 이상·6세 이하·장애인", "한도 없음", "money"),
        ("med_general", "의료비: 그 외 가족", "700만 원 한도", "money"),
        ("med_infertility", "난임시술비", "30%", "money"),
        ("edu_self", "교육비: 본인 (대학원 포함)", "", "money"),
        ("edu_child", "교육비: 취학 전·초중고 자녀", "1명당 300만 원 한도", "money"),
        ("edu_child_n", "취학 전·초중고 자녀 수", "", "count"),
        ("edu_college", "교육비: 대학생 자녀", "1명당 900만 원 한도", "money"),
        ("edu_college_n", "대학생 자녀 수", "", "count"),
    ]),
    ("월세·연금저축·기부금 (연간)", False, [
        ("rent", "월세 (연간 합계)", "무주택 세대주, 총급여 8천만 원 이하", "money"),
        ("pension_savings", "연금저축 납입액", "600만 원 한도", "money"),
        ("irp", "IRP(퇴직연금) 납입액", "연금저축과 합산 900만 원 한도", "money"),
        ("housing_savings", "주택청약종합저축 납입액", "무주택 세대주·배우자, 총급여 7천만 원 이하", "money"),
        ("donation", "기부금 (종교단체 외 일반기부금)", "", "money"),
        ("hometown", "고향사랑기부금", "", "money"),
    ]),
]


def yearend_calculator_page(year: int) -> Page:
    R = load_rates(year)
    Y = load_yearend(year)
    salary_js = _one_line_js((ASSETS / "salary.js").read_text(encoding="utf-8"))
    yearend_js = _one_line_js((ASSETS / "yearend.js").read_text(encoding="utf-8"))
    r_data = json.dumps({k: R[k] for k in (
        "year", "rows", "top", "high", "child", "pension", "health_ppm", "ltc_ppm", "employment_ppm", "nontaxable_default"
    )}, ensure_ascii=False, separators=(",", ":"))
    y_data = json.dumps({k: v for k, v in Y.items() if k != "sources"}, ensure_ascii=False, separators=(",", ":"))

    # 예시: 연봉 5,000만 원, 본인 1명, 신용카드 1,500만 원
    ex_in = yearend_estimates(R, 50_000_000, R["nontaxable_default"], 1, 0)
    ex_in.update(card_credit=15_000_000)
    ex = yearend_compute(Y, ex_in)
    ex_word = f"약 {won(-ex['balance'])}원 환급" if ex["balance"] < 0 else f"약 {won(ex['balance'])}원 추가 납부"

    sections = []
    for title, opened, fields in YEAREND_FIELDS_UI:
        items = []
        for fid, label, help_text, kind in fields:
            hint = f'<div class="abc-hint">{html.escape(help_text)}</div>' if help_text else '<div class="abc-hint"></div>'
            if kind == "check":
                items.append(f'<div><label><input type="checkbox" id="ye-{fid}" style="width:auto;margin-right:6px">{html.escape(label)}</label>{hint}</div>')
            elif kind == "count":
                opts = "".join(f'<option value="{n}">{n}명</option>' for n in range(0, 7))
                items.append(f'<div><label for="ye-{fid}">{html.escape(label)}</label><select id="ye-{fid}">{opts}</select>{hint}</div>')
            elif kind == "birth":
                opts = '<option value="0">없음</option><option value="1">첫째</option><option value="2">둘째</option><option value="3">셋째 이상</option>'
                items.append(f'<div><label for="ye-{fid}">{html.escape(label)}</label><select id="ye-{fid}">{opts}</select>{hint}</div>')
            else:
                value = {"annual": "50000000", "nontax": str(R["nontaxable_default"])}.get(fid, "")
                ph = "자동" if fid in ("withheld_tax", "pension_paid", "insurance_paid") else "0"
                items.append(
                    f'<div><label for="ye-{fid}">{html.escape(label)}</label>'
                    f'<input id="ye-{fid}" inputmode="numeric" value="{value}" placeholder="{ph}">{hint}</div>'
                )
        open_attr = " open" if opened else ""
        sections.append(
            f'<details class="abc-card"{open_attr}><summary><b>{html.escape(title)}</b></summary>'
            f'<div class="abc-grid" style="margin-top:12px">{"".join(items)}</div></details>'
        )

    ui_js = _one_line_js(YEAREND_UI_JS)
    child_note = html.escape(Y["child_credit"]["eligible_note"])
    body = f"""<div class="abc"><style>{_one_line_css(CSS)}.abc details summary{{cursor:pointer;font-size:1.05em}}.abc .abc-bad{{color:#c2410c}}</style>
<p>{year}년 귀속 근로소득 연말정산(2027년 1~2월)에서 <b>얼마를 돌려받을지, 더 낼지</b> 미리 계산합니다.
연봉과 부양가족만 넣어도 1년간 떼인 세금을 추정해 바로 결과를 보여 주고, 카드·의료비·월세 등을 넣을수록 정확해집니다.
(예: 연봉 5,000만 원, 신용카드 1,500만 원 사용, 다른 공제 없음 → {ex_word})</p>
<div class="abc-note"><b>{year}년 귀속에서 바뀐 점</b>: 자녀세액공제 대상 나이가 <b>8세 이상에서 9세 이상</b>으로 바뀌었고, 2017년생은 대상에서 빠집니다({child_note}).
자녀가 있으면 신용카드 소득공제 한도가 늘어납니다(총급여 7천만 원 이하: 1명 350만 원, 2명 이상 400만 원).</div>
{''.join(sections)}
<div class="abc-card" aria-live="polite">
<div class="abc-sub" id="ye-label">예상 결과</div>
<div class="abc-big" id="ye-result">-</div>
<div class="abc-sub" id="ye-sub"></div>
<div class="abc-tablewrap" style="margin-top:12px"><table class="abc-kv"><tbody id="ye-breakdown"></tbody></table></div>
<p class="abc-sub" id="ye-tip"></p>
</div>
<noscript><p>이 계산기는 자바스크립트가 필요합니다.</p></noscript>
<h2>이 계산기가 반영하지 않는 것</h2>
<ul>
<li>근로소득 외 다른 소득, 중소기업 취업자 소득세 감면, 주택임차차입금·장기주택저당차입금 이자 공제, 이월된 기부금</li>
<li>기부금은 종교단체 외 일반기부금 기준입니다. 정치자금 기부금은 따로 계산됩니다.</li>
<li>회사가 원천징수 비율을 80%·120%로 정했거나 중간에 이직했다면 '기납부 소득세'에 원천징수영수증 금액을 넣어야 정확합니다.</li>
</ul>
{_yearend_sources_html(Y)}
<p class="abc-sub">기준 확인일: {Y['checked_at']} · 참고용 계산 결과이며, 실제 세액은 홈택스 연말정산 간소화 자료와 회사 정산 결과를 따릅니다.</p>
<script>window.__ABC_SALARY_R__={r_data};window.__ABC_YEAREND_Y__={y_data};</script>
<script>{salary_js}</script>
<script>{yearend_js}</script>
<script>{ui_js}</script>
</div>"""
    return Page(
        slug=f"yearend-calculator-{year}",
        title=f"{year}년 귀속 연말정산 계산기 (환급액 미리 보기)",
        html=_compact(body),
        description=f"{year}년 귀속 연말정산 환급액·추가 납부액 미리 계산 (자녀세액공제 9세 기준 등 최신 세법 반영)",
    )


def _yearend_sources_html(Y: dict) -> str:
    items = "".join(
        f'<li><a href="{html.escape(s["url"])}" target="_blank" rel="noopener">{html.escape(s["name"])}</a></li>'
        for s in Y.get("sources", [])
    )
    return f"<h2>계산 근거 (공식 출처)</h2><ul class=\"abc-sub\">{items}</ul>"


YEAREND_UI_JS = """
(function(){
  var R = window.__ABC_SALARY_R__, Y = window.__ABC_YEAREND_Y__, S = window.AutoblogSalary, E = window.AutoblogYearend;
  function $(id){ return document.getElementById("ye-" + id); }
  function num(id){ var el = $(id); return el ? Math.max(0, Math.floor(Number(String(el.value).replace(/[^0-9]/g, "")) || 0)) : 0; }
  function raw(id){ var el = $(id); return el ? String(el.value).replace(/[^0-9]/g, "") : ""; }
  function chk(id){ var el = $(id); return el && el.checked ? 1 : 0; }
  function fmt(n){ return (Math.round(n) || 0).toLocaleString("ko-KR"); }
  function estimate(annual, nontax, family, kids){
    var a = { annualSalary: annual, nontaxableMonthly: nontax, family: family, children: kids };
    a.onDate = R.year + "-03-01"; var h1 = S.compute(R, a);
    a.onDate = R.year + "-09-01"; var h2 = S.compute(R, a);
    return {
      salary_total: Math.max(0, annual - nontax * 12),
      pension_paid: 6 * (h1.pension + h2.pension),
      insurance_paid: 6 * (h1.health + h1.ltc + h1.employment + h2.health + h2.ltc + h2.employment),
      withheld_tax: 6 * (h1.income_tax + h2.income_tax)
    };
  }
  function run(){
    var annual = num("annual"), nontax = num("nontax");
    var family = 1 + chk("spouse") + num("children_basic") + num("parents");
    var est = estimate(annual, nontax, family, num("children_credit"));
    var inp = { salary_total: est.salary_total };
    var autoKeys = ["withheld_tax", "pension_paid", "insurance_paid"];
    for (var a = 0; a < autoKeys.length; a++) {
      var k = autoKeys[a], typed = raw(k);
      inp[k] = typed === "" ? est[k] : Number(typed);
      $(k).placeholder = "자동: " + fmt(est[k]);
    }
    for (var f = 0; f < E.FIELDS.length; f++) {
      var key = E.FIELDS[f];
      if (inp[key] !== undefined) continue;
      var el = $(key);
      inp[key] = !el ? 0 : (el.type === "checkbox" ? (el.checked ? 1 : 0) : num(key));
    }
    var r = E.compute(Y, inp);
    var refund = r.balance < 0;
    $("label").textContent = refund ? "예상 환급액 (소득세 + 지방소득세)" : (r.balance > 0 ? "추가로 낼 세금 (소득세 + 지방소득세)" : "예상 결과");
    $("result").textContent = fmt(Math.abs(r.balance)) + "원";
    $("result").className = "abc-big" + (r.balance > 0 ? " abc-bad" : "");
    $("sub").textContent = "결정세액 " + fmt(r.determined + r.local) + "원 − 이미 낸 세금 " + fmt(r.withheld + r.withheld_local) + "원";
    var rows = [
      ["총급여", r.salary_total], ["근로소득공제", -r.earned_income_deduction], ["근로소득금액", r.earned_income],
      ["인적공제", -r.personal], ["국민연금 공제", -r.pension_paid], ["건강·고용보험 공제", -r.insurance_paid],
      ["주택청약 공제", -r.housing_savings], ["신용카드 등 공제", -r.card], ["과세표준", r.taxable],
      ["산출세액", r.calc_tax], ["근로소득세액공제", -r.earned_income_credit], ["자녀세액공제", -r.child_credit],
      ["연금계좌세액공제", -r.pension_account],
      [r.used_standard ? "표준세액공제" : "특별세액공제(보험·의료·교육·기부·월세)", -r.special_credit],
      ["고향사랑기부금", -r.hometown_credit], ["결정세액(소득세)", r.determined], ["지방소득세", r.local],
      ["기납부 소득세", r.withheld], ["기납부 지방소득세", r.withheld_local]
    ];
    var h = "";
    for (var i = 0; i < rows.length; i++) {
      if (rows[i][1] === 0 && i > 2 && rows[i][0].indexOf("세액") < 0 && rows[i][0] !== "과세표준") continue;
      var strong = rows[i][0] === "과세표준" || rows[i][0] === "결정세액(소득세)";
      h += "<tr><td>" + (strong ? "<b>" + rows[i][0] + "</b>" : rows[i][0]) + "</td><td>" + (rows[i][1] < 0 ? "−" + fmt(-rows[i][1]) : fmt(rows[i][1])) + "원</td></tr>";
    }
    $("breakdown").innerHTML = h;
    var need = Math.floor(r.salary_total / 4), spent = inp.card_credit + inp.card_debit + inp.card_culture + inp.card_market + inp.card_transit;
    $("tip").textContent = spent > 0 && spent <= need ? "카드 사용액이 총급여의 25%(" + fmt(need) + "원)를 넘어야 신용카드 공제가 시작됩니다." :
      (r.used_standard ? "보험료·의료비·교육비·기부금·월세 공제 합계가 13만 원보다 적어 표준세액공제 13만 원을 적용했습니다." : "");
  }
  var inputs = document.querySelectorAll(".abc input, .abc select");
  for (var i = 0; i < inputs.length; i++) { inputs[i].addEventListener("input", run); inputs[i].addEventListener("change", run); }
  run();
})();
"""


# ───────────────────────── 주택 양도소득세 계산기 ─────────────────────────


def capital_gains_calculator_page(year: int) -> Page:
    C = load_capital_gains(year)
    js = _one_line_js((ASSETS / "capital_gains.js").read_text(encoding="utf-8"))
    c_data = json.dumps({k: v for k, v in C.items() if k not in ("sources", "regulated_areas_note")},
                        ensure_ascii=False, separators=(",", ":"))
    ex = cg_compute(C, dict(sale_price=2_000_000_000, acq_price=1_000_000_000, homes=1, residence_years=10,
                            acq_date=f"{year - 10}-01-01", sale_date=f"{year}-01-02"))
    ex2 = cg_compute(C, dict(sale_price=800_000_000, acq_price=500_000_000, homes=2, regulated_at_sale=True,
                             acq_date=f"{year - 10}-01-01", sale_date=f"{year}-11-30"))
    until = C["surcharge_suspended_until"]
    until_kr = f"{int(until[:4])}년 {int(until[5:7])}월 {int(until[8:10])}일"
    years_opts = "".join(f'<option value="{n}">{n}년{" 이상" if n == 10 else ""}</option>' for n in range(0, 11))
    ui_js = _one_line_js(CG_UI_JS)
    body = f"""<div class="abc"><style>{_one_line_css(CSS)}.abc .abc-bad{{color:#c2410c}}.abc .abc-warn{{background:#fff4e5;border-radius:10px;padding:10px 12px;margin-top:10px;font-size:.92em}}</style>
<p>집을 팔 때 내는 <b>양도소득세와 지방소득세</b>를 {year}년 현행 세법으로 계산합니다. 1세대 1주택 비과세와 12억 원 초과 고가주택,
장기보유특별공제(최대 80%), 2년 미만 단기 세율, 조정대상지역 다주택 중과까지 반영합니다.</p>
<div class="abc-note"><b>다주택자 중과 유예가 끝났습니다.</b> 보유 2년 이상 주택이라도 {until_kr} 이후 조정대상지역 주택을 팔면
기본세율에 20%p(2주택)·30%p(3주택 이상)가 더해지고 장기보유특별공제를 받지 못합니다.
(예: 2주택자가 10년 보유한 조정대상지역 주택을 3억 원 남기고 팔면 세금이 약 {won(ex2['total'])}원)</div>
<div class="abc-card"><div class="abc-grid">
<div><label for="cg-sale">양도가액 (판 가격)</label><input id="cg-sale" inputmode="numeric" value="1500000000"><div class="abc-hint" id="cg-sale-h"></div></div>
<div><label for="cg-acq">취득가액 (산 가격)</label><input id="cg-acq" inputmode="numeric" value="800000000"><div class="abc-hint" id="cg-acq-h"></div></div>
<div><label for="cg-exp">필요경비</label><input id="cg-exp" inputmode="numeric" value="0" placeholder="0"><div class="abc-hint">취득세·중개수수료·법무사 비용·확장 공사 등</div></div>
<div><label for="cg-acqdate">취득일</label><input id="cg-acqdate" type="date" value="{year - 6}-03-01"><div class="abc-hint"></div></div>
<div><label for="cg-saledate">양도일 (잔금일)</label><input id="cg-saledate" type="date" value="{year}-12-01"><div class="abc-hint" id="cg-hold"></div></div>
<div><label for="cg-res">이 집에 실제로 산 기간</label><select id="cg-res">{years_opts}</select><div class="abc-hint">보유기간 중 거주한 기간</div></div>
<div><label for="cg-homes">팔 때 우리 세대 주택 수</label><select id="cg-homes"><option value="1">1주택</option><option value="2">2주택</option><option value="3">3주택 이상</option></select><div class="abc-hint">입주권·분양권 포함</div></div>
<div><label><input type="checkbox" id="cg-special" style="width:auto;margin-right:6px">일시적 2주택 등 1주택 특례</label><div class="abc-hint">이사·상속·혼인 등으로 비과세 특례를 받는 경우</div></div>
<div><label><input type="checkbox" id="cg-regsale" style="width:auto;margin-right:6px">지금 조정대상지역에 있는 집</label><div class="abc-hint">다주택 중과 판단</div></div>
<div><label><input type="checkbox" id="cg-regacq" style="width:auto;margin-right:6px">살 때 조정대상지역이었던 집</label><div class="abc-hint">1주택 비과세에 2년 거주 필요</div></div>
</div></div>
<div class="abc-card" aria-live="polite">
<div class="abc-sub" id="cg-label">내야 할 세금 (양도소득세 + 지방소득세)</div>
<div class="abc-big" id="cg-result">-</div>
<div class="abc-sub" id="cg-sub"></div>
<div id="cg-warn"></div>
<div class="abc-tablewrap" style="margin-top:12px"><table class="abc-kv"><tbody id="cg-breakdown"></tbody></table></div>
</div>
<noscript><p>이 계산기는 자바스크립트가 필요합니다.</p></noscript>
<h2>계산 방법</h2>
<ul>
<li><b>1세대 1주택 비과세</b>: 2년 이상 보유(살 때 조정대상지역이었다면 2년 이상 거주)하면 양도가액 12억 원까지 세금이 없습니다.
12억 원을 넘으면 넘는 비율만큼만 과세합니다. (예: 20억 원에 팔고 10억 원에 산 집을 10년 보유·거주했다면 약 {won(ex['total'])}원)</li>
<li><b>장기보유특별공제</b>: 3년 이상 보유하면 양도차익의 6%(3년)~30%(15년 이상)를 빼 줍니다.
1세대 1주택이고 2년 이상 거주했다면 보유 연 4%(최대 40%) + 거주 연 4%(최대 40%), 최대 80%까지 빼 줍니다.</li>
<li><b>세율</b>: 1년 미만 보유 70%, 2년 미만 60%, 그 이상은 기본세율 6~45%. 조정대상지역 다주택은 +20%p/+30%p.</li>
<li><b>기본공제</b>: 1년에 한 번 250만 원. <b>지방소득세</b>: 양도소득세의 10%.</li>
</ul>
<h2>조정대상지역</h2>
<p class="abc-sub">{html.escape(C['regulated_areas_note'])}</p>
<h2>이 계산기가 반영하지 않는 것</h2>
<ul>
<li>중과 배제 예외(지방 저가주택, 장기임대주택, 상속·혼인 합가 등), 조세특례 감면, 같은 해 여러 채를 판 경우 합산 과세</li>
<li>일시적 2주택 등 특례 요건 충족 여부는 직접 판단해 체크해야 합니다.</li>
<li>세금은 금액이 커서 작은 차이도 중요합니다. 실제 신고 전에는 홈택스 모의계산이나 세무사 상담을 받으세요.</li>
</ul>
{_yearend_sources_html(C)}
<p class="abc-sub">기준 확인일: {C['checked_at']} · 참고용 계산 결과입니다.</p>
<script>window.__ABC_CG__={c_data};</script>
<script>{js}</script>
<script>{ui_js}</script>
</div>"""
    return Page(
        slug=f"capital-gains-calculator-{year}",
        title=f"주택 양도소득세 계산기 ({year}년 기준, 다주택 중과 반영)",
        html=_compact(body),
        description=f"{year}년 현행 세법 기준 주택 양도소득세 계산기: 1세대1주택 비과세·고가주택·장기보유특별공제·다주택 중과",
    )


CG_UI_JS = """
(function(){
  var C = window.__ABC_CG__, E = window.AutoblogCapitalGains;
  function $(id){ return document.getElementById("cg-" + id); }
  function num(id){ return Math.max(0, Math.floor(Number(String($(id).value).replace(/[^0-9]/g, "")) || 0)); }
  function fmt(n){ return (Math.round(n) || 0).toLocaleString("ko-KR"); }
  function hangul(n){
    if (!n) return "";
    var e = Math.floor(n / 100000000), m = Math.floor((n % 100000000) / 10000), s = "";
    if (e) s += e + "억 ";
    if (m) s += fmt(m) + "만 ";
    return s + "원";
  }
  var d = new Date(), t = d.getFullYear() + "-" + ("0" + (d.getMonth() + 1)).slice(-2) + "-" + ("0" + d.getDate()).slice(-2);
  $("saledate").value = t;
  function run(){
    $("sale-h").textContent = hangul(num("sale")); $("acq-h").textContent = hangul(num("acq"));
    var acqDate = $("acqdate").value, saleDate = $("saledate").value;
    if (!acqDate || !saleDate) return;
    var r = E.compute(C, {
      sale_price: num("sale"), acq_price: num("acq"), expenses: num("exp"), homes: num("homes"),
      residence_years: num("res"), special_one_home: $("special").checked, regulated_at_sale: $("regsale").checked,
      regulated_at_acq: $("regacq").checked, acq_date: acqDate, sale_date: saleDate
    });
    $("hold").textContent = "보유기간 " + Math.floor(r.holding_months / 12) + "년 " + (r.holding_months % 12) + "개월";
    $("result").textContent = fmt(r.total) + "원";
    $("result").className = "abc-big" + (r.total > 0 ? " abc-bad" : "");
    $("sub").textContent = r.fully_exempt ? "1세대 1주택 비과세 대상입니다 (양도가액 12억 원 이하)." : ("적용 세율: " + r.rate_label);
    var warn = "";
    if (r.surcharge) warn = "조정대상지역 다주택 중과 대상입니다 (+" + r.surcharge + "%p, 장기보유특별공제 없음). 중과 유예는 " + C.surcharge_suspended_until + "에 끝났습니다.";
    else if (r.surcharge_suspended) warn = "중과 유예 기간(" + C.surcharge_suspended_until + "까지) 안에 판 경우로 계산했습니다.";
    else if (r.one_home && !r.exempt_requirements) warn = "1주택이지만 비과세 요건(2년 보유" + ($("regacq").checked ? "·2년 거주" : "") + ")을 채우지 못해 과세됩니다.";
    $("warn").innerHTML = warn ? '<div class="abc-warn">' + warn + "</div>" : "";
    var rows = [["양도차익", r.gain]];
    if (r.high_price) rows.push(["12억 원 초과분 과세 (고가주택)", r.taxable_gain]);
    if (!r.fully_exempt) {
      rows.push(["장기보유특별공제 (" + r.ltd_rate + "%)", -r.ltd], ["양도소득금액", r.income], ["기본공제", -r.basic_deduction],
                ["과세표준", r.base], ["양도소득세", r.tax], ["지방소득세", r.local_tax]);
    }
    var h = "";
    for (var i = 0; i < rows.length; i++) {
      var v = rows[i][1], strong = rows[i][0] === "과세표준" || rows[i][0] === "양도소득세";
      h += "<tr><td>" + (strong ? "<b>" + rows[i][0] + "</b>" : rows[i][0]) + "</td><td>" + (v < 0 ? "−" + fmt(-v) : fmt(v)) + "원</td></tr>";
    }
    $("breakdown").innerHTML = h;
  }
  var els = document.querySelectorAll(".abc input, .abc select");
  for (var i = 0; i < els.length; i++) { els[i].addEventListener("input", run); els[i].addEventListener("change", run); }
  run();
})();
"""


# ───────────────────────── 로또·복권 당첨금 실수령액 계산기 ─────────────────────────


def lotto_calculator_page() -> Page:
    L = lotto_calc
    js = _one_line_js((ASSETS / "lotto.js").read_text(encoding="utf-8"))
    ui_js = _one_line_js(LOTTO_UI_JS)
    examples = [50_000, 2_000_000, 2_500_000, 50_000_000, 100_000_000, 300_000_000, 1_000_000_000,
                2_000_000_000, 3_000_000_000]
    rows = "".join(
        f"<tr><td>{man(r['prize']) if r['prize'] >= 10_000 else won(r['prize']) + '원'}</td><td>{won(r['total'])}원</td>"
        f"<td class=\"abc-net\">{won(r['net'])}원</td><td>{r['rate']:.1f}%</td></tr>"
        for r in (L.compute(x) for x in examples)
    )
    chips = "".join(
        f'<a data-v="{v}">{label}</a>'
        for v, label in [(50_000, "5만 원"), (1_500_000, "150만 원"), (50_000_000, "5,000만 원"),
                         (1_000_000_000, "10억 원"), (2_000_000_000, "20억 원"), (3_000_000_000, "30억 원")]
    )
    ex1 = L.compute(2_000_000_000)
    sources = "".join(
        f'<li><a href="{html.escape(s["url"])}" target="_blank" rel="noopener">{html.escape(s["name"])}</a></li>'
        for s in L.SOURCES
    )
    body = f"""<div class="abc"><style>{_one_line_css(CSS)}</style>
<p>로또·즉석복권 등 <b>복권 당첨금</b>을 넣으면 떼는 세금(소득세 + 지방소득세)과 <b>실제로 받는 금액</b>을 바로 계산합니다.
200만 원 이하는 세금이 없고, 넘으면 3억 원까지 22%, 3억 원을 넘는 부분은 33%를 뗍니다.</p>
<div class="abc-card"><div class="abc-grid">
<div><label for="lt-prize">당첨금</label><input id="lt-prize" inputmode="numeric" value="2000000000"><div class="abc-hint" id="lt-prize-h"></div></div>
<div><label for="lt-exp">필요경비 (선택)</label><input id="lt-exp" inputmode="numeric" value="0" placeholder="0"><div class="abc-hint">당첨된 복권을 산 돈 (예: 로또 1게임 1,000원)</div></div>
</div>
<div class="abc-jump">{chips}</div></div>
<div class="abc-card" aria-live="polite">
<div class="abc-sub">실제로 받는 금액</div>
<div class="abc-big" id="lt-result">-</div>
<div class="abc-sub" id="lt-sub"></div>
<div id="lt-warn"></div>
<div class="abc-tablewrap" style="margin-top:12px"><table class="abc-kv"><tbody id="lt-breakdown"></tbody></table></div>
</div>
<noscript><p>이 계산기는 자바스크립트가 필요합니다. 아래 표를 참고하세요.</p></noscript>
<h2>계산 방법</h2>
<ul>
<li><b>200만 원 이하</b>: 세금이 없습니다 (소득세법 제84조). 200만 원을 넘으면 넘는 부분이 아니라 <b>당첨금 전체</b>에 세금이 붙습니다.</li>
<li><b>소득세</b>: 3억 원까지 20%, 3억 원을 넘는 부분 30% (소득세법 제129조).</li>
<li><b>지방소득세</b>: 소득세의 10% (지방세법 제103조의13). 그래서 실제로는 22%·33%를 뗍니다.</li>
<li><b>빠른 계산</b>: 3억 원이 넘으면 세금 ≈ 당첨금 × 33% − 3,300만 원. (예: 20억 원 → 세금 {won(ex1['total'])}원, 실수령 {won(ex1['net'])}원)</li>
<li>세금은 당첨금을 받을 때 떼는 것으로 끝납니다(분리과세). 종합소득세 신고에 다시 넣지 않습니다.</li>
</ul>
<h2>당첨금별 실수령액 표</h2>
<div class="abc-tablewrap"><table><thead><tr><th>당첨금</th><th>세금 합계</th><th>실수령액</th><th>실제 세율</th></tr></thead><tbody>{rows}</tbody></table></div>
<p class="abc-sub">필요경비 없이 계산했습니다. 세금의 10원 미만은 버립니다.</p>
<h2>이 계산기가 반영하지 않는 것</h2>
<ul>
<li><b>연금복권처럼 나눠 받는 당첨금</b>: 200만 원 기준은 나눠 받는 금액을 모두 합쳐 판단합니다(소득세법 제84조). 매달 떼는 세금은 이 계산기와 다를 수 있습니다.</li>
<li>받은 당첨금을 가족 등에게 주면 별도로 증여세를 따져야 합니다.</li>
<li>당첨금은 지급 개시일부터 <b>1년</b> 안에 받아야 합니다. 지나면 복권기금으로 넘어갑니다(복권 및 복권기금법 제9조).</li>
</ul>
<h2>계산 근거 (공식 출처)</h2><ul class="abc-sub">{sources}</ul>
<p class="abc-sub">기준 확인일: {L.CHECKED_AT} · 참고용 계산 결과이며, 실제 원천징수액은 지급처 계산을 따릅니다.</p>
<script>{js}</script>
<script>{ui_js}</script>
</div>"""
    return Page(
        slug="lotto-tax-calculator",
        title="로또·복권 당첨금 실수령액 계산기 (세금 22%·33% 자동 계산)",
        html=_compact(body),
        description="로또·복권 당첨금을 넣으면 소득세·지방소득세와 실수령액을 바로 계산 (200만 원 비과세, 3억 원 초과분 33%)",
    )


LOTTO_UI_JS = """
(function(){
  var E = window.AutoblogLotto;
  function $(id){ return document.getElementById("lt-" + id); }
  function num(id){ return Math.max(0, Math.floor(Number(String($(id).value).replace(/[^0-9]/g, "")) || 0)); }
  function fmt(n){ return (Math.round(n) || 0).toLocaleString("ko-KR"); }
  function hangul(n){
    if (!n) return "";
    var e = Math.floor(n / 100000000), m = Math.floor((n % 100000000) / 10000), w = n % 10000, s = "";
    if (e) s += e + "억 ";
    if (m) s += fmt(m) + "만 ";
    if (w && !e) s += fmt(w);
    return s.replace(/ $/, "") + "원";
  }
  function run(){
    var r = E.compute(num("prize"), num("exp"));
    $("prize-h").textContent = hangul(r.prize);
    $("result").textContent = fmt(r.net) + "원";
    $("sub").textContent = r.tax_free ? "200만 원 이하라 세금이 없습니다." :
      ("세금 " + fmt(r.total) + "원 (" + hangul(r.total) + ") · 실제 세율 " + r.rate.toFixed(1) + "%");
    var warn = "";
    if (!r.tax_free && r.net < 2000000) warn = "200만 원을 조금 넘어 당첨금 전체에 22%가 붙었습니다. 200만 원을 받을 때보다 적게 받습니다.";
    $("warn").innerHTML = warn ? '<div class="abc-note" style="margin-top:10px">' + warn + "</div>" : "";
    var rows = [["당첨금", r.prize]];
    if (!r.tax_free) {
      if (r.expense) rows.push(["필요경비", -r.expense]);
      rows.push(["소득세 (3억 원까지 20%)", -r.tax_base]);
      if (r.tax_high) rows.push(["소득세 (3억 원 넘는 부분 30%)", -r.tax_high]);
      rows.push(["지방소득세 (소득세의 10%)", -r.local_tax], ["세금 합계", -r.total]);
    }
    rows.push(["실수령액", r.net]);
    var h = "";
    for (var i = 0; i < rows.length; i++) {
      var v = rows[i][1], strong = rows[i][0] === "실수령액" || rows[i][0] === "세금 합계";
      h += "<tr><td>" + (strong ? "<b>" + rows[i][0] + "</b>" : rows[i][0]) + "</td><td>" + (v < 0 ? "\\u2212" + fmt(-v) : fmt(v)) + "원</td></tr>";
    }
    $("breakdown").innerHTML = h;
  }
  var chips = document.querySelectorAll(".abc .abc-jump a[data-v]");
  for (var j = 0; j < chips.length; j++) chips[j].addEventListener("click", function(){ $("prize").value = this.getAttribute("data-v"); run(); });
  var els = document.querySelectorAll(".abc input");
  for (var i = 0; i < els.length; i++) els[i].addEventListener("input", run);
  run();
})();
"""


def _js_ascii(js: str) -> str:
    """스크립트 속 한글·기호를 \\uXXXX 로 바꾼다.

    블로거는 저장할 때 '·', '−' 같은 기호를 &#183; 처럼 HTML 문자 참조로 바꾸는데, <script> 안에서는
    이것이 풀리지 않아 화면에 '&#183;' 이 그대로 보인다. 자바스크립트 문자열·정규식은 \\u 이스케이프를
    똑같이 해석하므로 ASCII 로만 쓰면 블로거가 건드릴 것이 없다.
    """
    out = []
    for ch in js:
        code = ord(ch)
        if code < 128:
            out.append(ch)
        elif code <= 0xFFFF:
            out.append(f"\\u{code:04x}")
        else:  # 이모지 등은 UTF-16 대리쌍으로
            code -= 0x10000
            out.append(f"\\u{0xD800 + (code >> 10):04x}\\u{0xDC00 + (code & 0x3FF):04x}")
    return "".join(out)


def _ascii_scripts(html: str) -> str:
    return re.sub(r"(<script[^>]*>)(.*?)(</script>)", lambda m: m.group(1) + _js_ascii(m.group(2)) + m.group(3),
                  html, flags=re.DOTALL)


def _compact(body: str) -> str:
    """HTML 태그 사이 줄바꿈을 없앤다 (블로거의 자동 <br> 변환 대비).

    블로거 테마가 본문 첫 글자를 크게(드롭캡)·첫 줄을 주황색으로 꾸미는데, 계산기 페이지에서는 어색하다.
    첫 문단 맨 앞에 크기 0 인 inline-block 을 두면 브라우저가 첫 글자 꾸미기를 하지 않는다 (CSS 규칙상
    '앞에 다른 내용이 있는 줄'에는 ::first-letter 가 생기지 않음).
    """
    body = re.sub(r">\s*\n\s*<", "><", body).replace("\n", " ")
    body = _ascii_scripts(body)
    return re.sub(r"(</style>\s*<p>)", r'\1<span class="abc-nd" aria-hidden="true"></span>', body, count=1)


def salary_calculator_slug(year: int) -> str:
    """2026년판은 처음 만든 주소(/p/salary-calculator.html)를 그대로 쓰고, 그 뒤 연도는 새 주소로 새 페이지를 만든다."""
    return "salary-calculator" if year <= 2026 else f"salary-calculator-{year}"


def build_pages(year: int | None = None) -> list[Page]:
    """종류별로 최신 기준 한 페이지씩 만든다 (연봉 계산기·연봉표·연말정산 계산기·양도세 계산기).

    지난 기준 페이지는 다시 만들거나 고치지 않는다. 새 기준이 나오면 새 주소의 새 페이지가 생기고,
    자료실과 메뉴의 링크만 새 페이지로 바꾼다 (운영 원칙: 올린 글·페이지는 작성일 기준으로 둔다).
    """
    years = available_years()
    latest = year or years[-1]
    pages = [salary_calculator_page(latest), salary_table_page(latest)]
    data_dir = Path(__file__).parent / "data"
    yearend_years = sorted(int(p.stem.split("_")[1]) for p in data_dir.glob("yearend_*.yaml"))
    yearend_years = [y for y in yearend_years if y in years and y <= latest]
    if yearend_years:
        pages.append(yearend_calculator_page(yearend_years[-1]))
    cg_years = sorted(int(p.stem.split("_")[-1]) for p in data_dir.glob("capital_gains_*.yaml"))
    cg_years = [y for y in cg_years if y <= latest]
    if cg_years:
        pages.append(capital_gains_calculator_page(cg_years[-1]))
    pages.append(lotto_calculator_page())
    return pages


def preview_document(page: Page) -> str:
    """로컬에서 열어 보기 위한 단독 HTML."""
    return (
        '<!doctype html><html lang="ko"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width, initial-scale=1">'
        f"<title>{html.escape(page.title)}</title>"
        '<style>body{margin:0;padding:16px;background:#fff;font-family:-apple-system,"Apple SD Gothic Neo","Malgun Gothic",sans-serif}</style>'
        f"</head><body><h1 style=\"max-width:880px;margin:0 auto 8px;font-size:1.6em\">{html.escape(page.title)}</h1>{page.html}</body></html>"
    )
