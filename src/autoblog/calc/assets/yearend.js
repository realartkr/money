/* 연말정산 미리 계산 엔진 (브라우저용).
 * src/autoblog/calc/yearend.py 와 계산 순서·반올림이 똑같아야 합니다.
 */
(function (root) {
  "use strict";

  var FIELDS = ["salary_total", "pension_paid", "insurance_paid", "withheld_tax",
    "spouse", "children_basic", "parents", "elderly70", "disabled", "woman", "single_parent",
    "children_credit", "birth_order",
    "card_credit", "card_debit", "card_culture", "card_market", "card_transit",
    "ins_general", "ins_disabled", "med_general", "med_special", "med_infertility",
    "edu_self", "edu_child", "edu_child_n", "edu_college", "edu_college_n",
    "donation", "hometown", "rent", "pension_savings", "irp", "housing_savings"];

  function idiv(a, b) { return Math.floor(a / b); }
  function pct(x, p) { return idiv(x * p, 100); }

  function earnedIncomeDeduction(Y, salary) {
    var t = Y.earned_income_deduction;
    for (var k = 0; k < t.length; k++) {
      if (t[k][0] === null || salary <= t[k][0]) return Math.min(t[k][1] + pct(salary - t[k][3], t[k][2]), Y.earned_income_deduction_cap, salary);
    }
  }

  function bracketTax(Y, taxable) {
    var t = Y.tax_brackets;
    for (var k = 0; k < t.length; k++) {
      if (t[k][0] === null || taxable <= t[k][0]) return t[k][1] + pct(taxable - t[k][3], t[k][2]);
    }
  }

  function earnedIncomeCredit(Y, calcTax, salary) {
    var E = Y.earned_income_credit, credit;
    if (calcTax <= E.threshold) credit = pct(calcTax, E.low_rate);
    else credit = E.high_base + pct(calcTax - E.threshold, E.high_rate);
    for (var k = 0; k < E.limits.length; k++) {
      var L = E.limits[k];
      if (L[0] === null || salary <= L[0]) return Math.min(credit, Math.max(L[4], L[1] - idiv((salary - L[2]) * L[3][0], L[3][1])));
    }
  }

  function childCredit(Y, n, birthOrder) {
    var C = Y.child_credit, amount = 0;
    if (n === 1) amount = C.one;
    else if (n >= 2) amount = C.two + C.per_extra * (n - 2);
    if (birthOrder >= 1) amount += C.birth[Math.min(birthOrder, 3) - 1];
    return amount;
  }

  function cardDeduction(Y, salary, i) {
    var K = Y.card, r = K.rates, low = salary <= K.split_salary;
    var credit = i.card_credit, debit = i.card_debit, culture = i.card_culture, market = i.card_market, transit = i.card_transit;
    if (!low || salary > K.culture_salary_limit) { credit = credit + culture; culture = 0; }
    var total = credit + debit + culture + market + transit;
    var threshold = idiv(salary * K.threshold_pct, 100);
    if (total <= threshold) return 0;
    var gross = market * r.market + transit * r.transit + culture * r.culture + debit * r.debit + credit * r.credit, sub;
    if (threshold <= credit) sub = threshold * r.credit;
    else if (threshold <= credit + debit + culture) sub = credit * r.credit + (threshold - credit) * r.debit;
    else sub = credit * r.credit + (debit + culture) * r.debit + (threshold - credit - debit - culture) * r.market;
    var ded = idiv(Math.max(0, gross - sub), 100);
    var kids = i.children_basic, band = low ? "low" : "high";
    var limit = kids <= 0 ? K.base_limit[band] : K.child_limit[band][Math.min(kids, 2) - 1];
    if (ded > limit) {
      var pool = idiv(market * r.market + transit * r.transit + (low ? culture * r.culture : 0), 100);
      ded = limit + Math.min(ded - limit, Math.min(pool, K.extra_limit[band]));
    }
    return ded;
  }

  function medicalCredit(Y, salary, i) {
    var M = Y.medical, threshold = idiv(salary * M.threshold_pct, 100);
    var general = Math.min(Math.max(0, i.med_general - threshold), M.general_cap);
    var short = Math.max(0, threshold - i.med_general);
    var special = Math.max(0, i.med_special - short);
    short = Math.max(0, short - i.med_special);
    var infert = Math.max(0, i.med_infertility - short);
    return pct(general + special, M.rate) + pct(infert, M.infertility_rate);
  }

  function hometownCredit(Y, amount) {
    var bands = Y.hometown.bands, credit = 0, prev = 0;
    for (var k = 0; k < bands.length; k++) {
      var part = Math.max(0, Math.min(amount, bands[k][0]) - prev);
      credit += idiv(part * bands[k][1][0], bands[k][1][1]);
      prev = bands[k][0];
    }
    return credit;
  }

  function compute(Y, inp) {
    var i = {};
    for (var f = 0; f < FIELDS.length; f++) i[FIELDS[f]] = Math.max(0, Math.floor(Number(inp[FIELDS[f]]) || 0));
    var S = i.salary_total, P = Y.personal;

    var eid = earnedIncomeDeduction(Y, S), income = S - eid;
    var nBasic = 1 + Math.min(i.spouse, 1) + i.children_basic + i.parents;
    var extra = P.elderly_70 * i.elderly70 + P.disabled * i.disabled;
    if (i.single_parent) extra += P.single_parent;
    else if (i.woman && income <= 30000000) extra += P.woman;
    var personal = Math.min(P.basic * nBasic + extra, income);

    var H = Y.housing_savings;
    var housing = S <= H.salary_limit ? pct(Math.min(i.housing_savings, H.payment_cap), H.rate) : 0;
    var card = cardDeduction(Y, S, i);
    var taxable = Math.max(0, income - personal - i.pension_paid - i.insurance_paid - housing - card);
    var calcTax = bracketTax(Y, taxable);

    var eic = earnedIncomeCredit(Y, calcTax, S);
    var child = childCredit(Y, i.children_credit, i.birth_order);

    var A = Y.pension_account;
    var pensionBase = Math.min(Math.min(i.pension_savings, A.savings_cap) + i.irp, A.total_cap);
    var pensionAcc = pct(pensionBase, S <= A.low_income_salary ? A.rate_low_income : A.rate);

    var I = Y.insurance, E = Y.education, D = Y.donation, R = Y.rent;
    var ins = pct(Math.min(i.ins_general, I.cap), I.rate) + pct(Math.min(i.ins_disabled, I.cap), I.disabled_rate);
    var med = medicalCredit(Y, S, i);
    var eduBase = i.edu_self + Math.min(i.edu_child, E.child_cap * Math.max(1, i.edu_child_n)) + Math.min(i.edu_college, E.college_cap * Math.max(1, i.edu_college_n));
    var edu = pct(eduBase, E.rate);
    var donBase = Math.min(i.donation, pct(income, D.limit_pct_of_income));
    var don = pct(Math.min(donBase, D.high_from), D.rate) + pct(Math.max(0, donBase - D.high_from), D.high_rate);
    var rent = S <= R.salary_limit ? pct(Math.min(i.rent, R.cap), S <= R.low_salary ? R.low_rate : R.rate) : 0;
    var itemized = ins + med + edu + don + rent, useStandard = itemized < Y.standard_credit;
    var special = useStandard ? Y.standard_credit : itemized;
    var hometown = hometownCredit(Y, i.hometown);

    var credits = eic + child + pensionAcc + special + hometown;
    var determined = Math.max(0, calcTax - credits), local = idiv(determined, 10);
    var withheldLocal = idiv(i.withheld_tax, 10);
    var diff = (determined - i.withheld_tax) + (local - withheldLocal);
    diff = Math.trunc(diff / 10) * 10;

    return {
      salary_total: S, earned_income_deduction: eid, earned_income: income,
      personal: personal, pension_paid: i.pension_paid, insurance_paid: i.insurance_paid,
      housing_savings: housing, card: card, taxable: taxable, calc_tax: calcTax,
      earned_income_credit: eic, child_credit: child, pension_account: pensionAcc,
      insurance_credit: ins, medical_credit: med, education_credit: edu, donation_credit: don,
      rent_credit: rent, special_credit: special, used_standard: useStandard, hometown_credit: hometown,
      credits: credits, determined: determined, local: local,
      withheld: i.withheld_tax, withheld_local: withheldLocal, balance: diff
    };
  }

  var api = { compute: compute, FIELDS: FIELDS };
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  else root.AutoblogYearend = api;
})(typeof window !== "undefined" ? window : this);
