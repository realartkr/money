/* 복권 당첨금(일시금) 세금 계산: src/autoblog/calc/lotto.py 와 같은 계산 */
window.AutoblogLotto = {
  compute: function (prize, expense) {
    prize = Math.max(0, Math.floor(prize || 0));
    expense = Math.min(Math.max(0, Math.floor(expense || 0)), prize);
    if (prize <= 2000000) {
      return { prize: prize, expense: expense, income: 0, tax_base: 0, tax_high: 0, tax: 0, local_tax: 0, total: 0,
               net: prize, rate: 0, tax_free: true };
    }
    var income = prize - expense, low = Math.min(income, 300000000), high = Math.max(0, income - 300000000);
    var taxBase = Math.floor(low * 20 / 100), taxHigh = Math.floor(high * 30 / 100);
    var tax = Math.floor((taxBase + taxHigh) / 10) * 10;
    var local = Math.floor(Math.floor(tax * 10 / 100) / 10) * 10;
    var total = tax + local;
    return { prize: prize, expense: expense, income: income, tax_base: taxBase, tax_high: taxHigh, tax: tax,
             local_tax: local, total: total, net: prize - total, rate: total / prize * 100, tax_free: false };
  }
};
