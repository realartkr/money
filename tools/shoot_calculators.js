// 블로그에 올라간 계산기의 실제 화면(입력·결과)을 찍어 글 속 사진 재료로 저장한다.
//   node tools/shoot_calculators.js assets/posts/m0003/raw
// 휴대폰 너비(480px)에서 2배 해상도로 찍는다.
const fs = require('fs');
const { chromium } = require('playwright');

const SITE = 'https://realartstock.blogspot.com';
// [페이지, 파일 이름, 찍을 영역(.abc 안 CSS 선택자), 최대 높이(px)]
const SHOTS = [
  ['salary-calculator', 'salary-input.png', '.abc-card:nth-of-type(1)', 640],
  ['salary-calculator', 'salary-result.png', '#abc-net', 520, true],
  ['salary-table-2026', 'table-search.png', null, 640],
  ['yearend-calculator-2026', 'yearend-input.png', 'details.abc-card', 600],
  ['yearend-calculator-2026', 'yearend-result.png', '#ye-result', 600, true],
  ['capital-gains-calculator-2026', 'cg-input.png', '.abc-card', 600],
  ['capital-gains-calculator-2026', 'cg-result.png', '#cg-result', 520, true],
];

(async () => {
  const outDir = process.argv[2];
  fs.mkdirSync(outDir, { recursive: true });
  const proxy = process.env.HTTPS_PROXY || process.env.https_proxy;
  const b = await chromium.launch(proxy ? { proxy: { server: proxy } } : {});
  const p = await b.newPage({ viewport: { width: 480, height: 1000 }, deviceScaleFactor: 2 });
  let current = '';
  for (const [slug, file, sel, maxH, useCard] of SHOTS) {
    if (slug !== current) {
      for (let i = 0; i < 3; i++) {
        try { await p.goto(`${SITE}/p/${slug}.html?v=${Date.now()}`, { waitUntil: 'load', timeout: 60000 }); break; }
        catch (e) { if (i === 2) throw e; await p.waitForTimeout(3000); }
      }
      await p.waitForTimeout(1500);
      current = slug;
    }
    const box = await p.evaluate(([sel, useCard]) => {
      const root = document.querySelector('.abc');
      let el;
      if (!sel) {  // 연봉표: 검색 탭부터
        el = [...root.querySelectorAll('button, [role=tab]')].find(e => /연봉으로 찾기/.test(e.textContent));
        el = el && el.parentElement;
      } else {
        el = root.querySelector(sel);
        if (useCard) el = el.closest('.abc-card');  // 결과 숫자를 담은 카드 전체
      }
      const r = el.getBoundingClientRect();
      return { x: r.x, y: r.y + scrollY, w: r.width, h: r.height };
    }, [sel, useCard]);
    const clip = { x: Math.max(0, box.x - 10), y: box.y - 10, width: Math.min(480, box.w + 20), height: sel ? Math.min(maxH, box.h + 20) : maxH };
    await p.screenshot({ path: `${outDir}/${file}`, fullPage: true, clip });
    console.log(file, JSON.stringify(clip));
  }
  await b.close();
})().catch(e => { console.error(e.message); process.exit(1); });
