/* 주택 양도소득세 계산 엔진 (브라우저용).
 * src/autoblog/calc/capital_gains.py 와 계산 순서가 똑같아야 합니다.
 */
(function (root) {
  "use strict";

  function idiv(a, b) { return Math.floor(a / b); }

  function holdingMonths(acq, sale) {
    var a = acq.split("-").map(Number), s = sale.split("-").map(Number);
    var months = (s[0] - a[0]) * 12 + (s[1] - a[1]) - (s[2] < a[2] ? 1 : 0);
    return Math.max(0, months);
  }

  function tableRate(table, years) {
    var rate = 0;
    for (var k = 0; k < table.length; k++) if (years >= table[k][0]) rate = table[k][1];
    return rate;
  }

  function bracketTax(C, base) {
    var t = C.tax_brackets;
    for (var k = 0; k < t.length; k++) {
      if (t[k][0] === null || base <= t[k][0]) return t[k][1] + idiv((base - t[k][3]) * t[k][2], 100);
    }
  }

  function compute(C, inp) {
    var sale = Math.max(0, Math.floor(Number(inp.sale_price) || 0));
    var acq = Math.max(0, Math.floor(Number(inp.acq_price) || 0));
    var expenses = Math.max(0, Math.floor(Number(inp.expenses) || 0));
    var homes = Math.max(1, Math.floor(Number(inp.homes) || 1));
    var residence = Math.max(0, Math.floor(Number(inp.residence_years) || 0));
    var specialOne = !!inp.special_one_home, regSale = !!inp.regulated_at_sale, regAcq = !!inp.regulated_at_acq;
    var acqDate = String(inp.acq_date), saleDate = String(inp.sale_date);

    var months = holdingMonths(acqDate, saleDate), years = idiv(months, 12);
    var gain = Math.max(0, sale - acq - expenses);
    var oneHome = homes === 1 || specialOne, E = C.exemption;

    var exemptReq = oneHome && years >= E.min_holding_years &&
      (!regAcq || residence >= E.min_residence_years_if_regulated_at_acquisition);
    var surcharge = 0, suspended = false;
    if (!oneHome && regSale) {
      suspended = saleDate <= C.surcharge_suspended_until && years >= 2;
      if (!suspended) surcharge = homes === 2 ? C.surcharge.two_homes : C.surcharge.three_plus;
    }

    var result = {
      gain: gain, holding_months: months, holding_years: years, one_home: oneHome,
      exempt_requirements: exemptReq, fully_exempt: false, high_price: false,
      surcharge: surcharge, surcharge_suspended: suspended,
      taxable_gain: 0, ltd_rate: 0, ltd: 0, income: 0, basic_deduction: 0,
      base: 0, rate_label: "", tax: 0, local_tax: 0, total: 0
    };

    var ratio = 1.0;
    if (exemptReq) {
      if (sale <= E.high_price_threshold) { result.fully_exempt = true; result.rate_label = "1세대 1주택 비과세"; return result; }
      ratio = (sale - E.high_price_threshold) / sale;
      result.high_price = true;
    }

    var taxableGain = Math.floor(gain * ratio), ltdRate;
    if (surcharge) ltdRate = 0;
    else if (oneHome && residence >= 2 && years >= 3) ltdRate = tableRate(C.ltd_table2_holding, years) + tableRate(C.ltd_table2_residence, residence);
    else ltdRate = tableRate(C.ltd_table1, years);
    var ltd = Math.floor(idiv(gain * ltdRate, 100) * ratio);

    var income = Math.max(0, taxableGain - ltd), deduction = Math.min(C.basic_deduction, income), base = income - deduction;

    var general = bracketTax(C, base) + idiv(base * surcharge, 100), shortTax = null, tax, label;
    if (years < 1) shortTax = idiv(base * C.short_term.under_1y, 100);
    else if (years < 2) shortTax = idiv(base * C.short_term.under_2y, 100);
    if (shortTax !== null && shortTax > general) { tax = shortTax; label = "단기 양도 " + (years < 1 ? C.short_term.under_1y : C.short_term.under_2y) + "%"; }
    else if (surcharge) { tax = general; label = "기본세율 + 중과 " + surcharge + "%p"; }
    else { tax = general; label = "기본세율 (6~45%)"; }
    var local = idiv(tax * C.local_tax_pct, 100);

    result.taxable_gain = taxableGain; result.ltd_rate = ltdRate; result.ltd = ltd; result.income = income;
    result.basic_deduction = deduction; result.base = base; result.rate_label = label;
    result.tax = tax; result.local_tax = local; result.total = tax + local;
    return result;
  }

  var api = { compute: compute, holdingMonths: holdingMonths };
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  else root.AutoblogCapitalGains = api;
})(typeof window !== "undefined" ? window : this);
