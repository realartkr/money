/* 연봉 실수령액 계산 엔진 (브라우저용).
 * src/autoblog/calc/salary.py 와 계산 순서·반올림이 똑같아야 합니다.
 * 모든 금액은 원 단위 정수이고, 정수 나눗셈은 Math.floor(a / b) 로 합니다 (a < 2^53 이면 정확).
 */
(function (root) {
  "use strict";

  function floor10(x) { return Math.floor(x / 10) * 10; }
  function idiv(a, b) { return Math.floor(a / b); }

  function pensionPeriod(R, onDate) {
    var ps = R.pension.periods, started = [];
    for (var i = 0; i < ps.length; i++) {
      if (ps[i].from <= onDate && onDate <= ps[i].to) return ps[i];
      if (ps[i].from <= onDate) started.push(ps[i]);
    }
    return started.length ? started[started.length - 1] : ps[0];
  }

  function tableTaxUpto11(R, pay, family) {
    var rows = R.rows, col = 1 + family;
    if (pay < rows[0][0] * 1000) return 0;
    if (pay < rows[rows.length - 1][1] * 1000) {
      var lo = 0, hi = rows.length - 1;           // 마지막 '시작값 <= pay' 행 찾기
      while (lo < hi) {
        var mid = (lo + hi + 1) >> 1;
        if (rows[mid][0] * 1000 <= pay) lo = mid; else hi = mid - 1;
      }
      return rows[lo][col];
    }
    var base = R.top[family - 1];
    if (pay === rows[rows.length - 1][1] * 1000) return base;
    for (var k = 0; k < R.high.length; k++) {
      var h = R.high[k];                          // [시작, 끝, 더하는 금액, 분자, 분모]
      if (h[1] === null || pay <= h[1]) return floor10(base + h[2] + idiv((pay - h[0]) * h[3], h[4]));
    }
    throw new Error("unreachable");
  }

  function tableTax(R, pay, family) {
    family = Math.max(1, Math.floor(family));
    if (family <= 11) return tableTaxUpto11(R, pay, family);
    var t11 = tableTaxUpto11(R, pay, 11), t10 = tableTaxUpto11(R, pay, 10);
    return Math.max(0, t11 - (t10 - t11) * (family - 11));
  }

  function childCredit(R, children) {
    if (children <= 0) return 0;
    if (children === 1) return R.child[0];
    return R.child[1] + R.child[2] * (children - 2);
  }

  function compute(R, o) {
    var nontax = (o.nontaxableMonthly === undefined || o.nontaxableMonthly === null) ? R.nontaxable_default : o.nontaxableMonthly;
    var family = Math.max(1, Math.floor(o.family || 1));
    var children = Math.max(0, Math.min(Math.floor(o.children || 0), family));
    var monthly = idiv(Math.floor(o.annualSalary), 12);
    var taxable = Math.max(0, monthly - Math.floor(nontax));

    var period = pensionPeriod(R, o.onDate || (R.year + "-07-01"));
    var base = taxable > 0 ? Math.min(Math.max(idiv(taxable, 1000) * 1000, period.min), period.max) : 0;
    var pension = floor10(idiv(base * R.pension.ppm, 1000000));
    var health = floor10(idiv(taxable * R.health_ppm, 2000000));
    var ltc = floor10(idiv(health * R.ltc_ppm, R.health_ppm));
    var employment = floor10(idiv(taxable * R.employment_ppm, 1000000));

    var incomeTax = floor10(Math.max(0, tableTax(R, taxable, family) - childCredit(R, children)));
    var localTax = floor10(idiv(incomeTax, 10));

    var deductions = pension + health + ltc + employment + incomeTax + localTax;
    var net = monthly - deductions;
    return {
      monthly: monthly, taxable: taxable, pension: pension, health: health, ltc: ltc,
      employment: employment, income_tax: incomeTax, local_tax: localTax,
      deductions: deductions, net: net, net_annual: net * 12,
      pension_period: period.from + " ~ " + period.to
    };
  }

  var api = { compute: compute, tableTax: tableTax };
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  else root.AutoblogSalary = api;
})(typeof window !== "undefined" ? window : this);
