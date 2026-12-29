// 글에 넣을 그림(인포그래픽 카드)을 PNG 로 만든다.
//
//   node tools/render_cards.js assets/posts/t0001/cards.json
//
// cards.json 과 같은 폴더에 PNG 가 생긴다. 카드 종류:
//   cover     : 표지 (게시판 표시, 큰 제목, 부제)            → 블로그 목록 썸네일로도 쓰인다
//   stats     : 핵심 숫자 2~4개
//   columns   : 세로 막대그래프 (한 계열, 값 라벨)
//   hbars     : 가로 막대그래프 (항목별 비교)
//   steps     : 단계별 방법 (번호 + 제목 + 설명)
//   checklist : 확인할 점 목록
//   table     : 간단한 표 (head + rows)
//   art       : 일러스트 한 장 (art: 'art/파일.svg' 또는 'art/파일.jpg', caption 선택). cover 에도 art 를 주면 배경으로 깔린다
//   shots     : 실제 화면 사진 1~2장 나란히 (items: [{src: 'raw/파일.png', label: '입력'}], src 는 cards.json 기준 경로)
// 모든 숫자·문구는 cards.json 에 사람이 적는다 (그림이 내용을 지어내지 않는다).
// 글꼴: Pretendard (OFL). 없으면 npm 에서 받아 ~/.fonts 에 설치한다.

const fs = require('fs');
const os = require('os');
const path = require('path');
const { execSync } = require('child_process');
const { chromium } = require('playwright');

const W = 1200;
const C = {
  ink: '#191c22', sub: '#5b6270', faint: '#8a919e', line: '#e3e7ee', bg: '#ffffff', panel: '#f4f7fb',
  brand: '#1659b8', brandDark: '#0c3f8a', accent: '#5fe0d2', bar: '#257de0', barSoft: '#9dc8f7',
};

// 게시판별 색 (spec.theme 또는 card.theme 에 게시판 이름이나 키를 적는다)
const THEMES = {
  gov:  { brand: '#1659b8', brandDark: '#0c3f8a', accent: '#5fe0d2', bar: '#257de0', barSoft: '#9dc8f7', soft: '#eaf2fd' },
  save: { brand: '#14895c', brandDark: '#0b5e3f', accent: '#ffd84d', bar: '#1fa36f', barSoft: '#a6e3c8', soft: '#e7f6ef' },
  it:   { brand: '#5a46d6', brandDark: '#3b2a9e', accent: '#7ee0ff', bar: '#6c5ce7', barSoft: '#c6bff6', soft: '#efedfd' },
  life: { brand: '#e2603a', brandDark: '#a83d1d', accent: '#ffd27a', bar: '#f07a52', barSoft: '#f8c6b3', soft: '#fdf0ea' },
};
const THEME_OF = { '정부지원·세금': 'gov', '생활비 절약': 'save', 'IT·전자기기': 'it', '취미·라이프': 'life' };
const BASE_C = { ...C, soft: '#eaf2fd' };
function useTheme(name) { Object.assign(C, BASE_C, THEMES[THEME_OF[name] || name] || {}); }

function ensureFont() {
  try {
    if (execSync('fc-list', { encoding: 'utf8' }).includes('Pretendard')) return;
  } catch (e) { /* fc-list 없음 → 설치 시도 */ }
  const tmp = fs.mkdtempSync(path.join(os.tmpdir(), 'font-'));
  execSync('npm pack pretendard@1.3.9 --silent', { cwd: tmp, stdio: 'ignore' });
  execSync('tar xzf pretendard-1.3.9.tgz', { cwd: tmp });
  const dir = path.join(os.homedir(), '.fonts');
  fs.mkdirSync(dir, { recursive: true });
  for (const w of ['Regular', 'Medium', 'SemiBold', 'Bold', 'ExtraBold']) {
    fs.copyFileSync(path.join(tmp, 'package/dist/public/static', `Pretendard-${w}.otf`), path.join(dir, `Pretendard-${w}.otf`));
  }
  execSync('fc-cache -f', { stdio: 'ignore' });
}

// highlight: 강조할 항목 번호(0부터) 하나 또는 배열
const isHl = (c, i, dflt) => { const h = c.highlight ?? dflt; return Array.isArray(h) ? h.includes(i) : h === i; };
const esc = s => String(s ?? '').replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;');
// **강조** 만 허용, 줄바꿈은 \n
const rich = s => esc(s).replace(/\*\*(.+?)\*\*/g, '<b>$1</b>').replace(/\n/g, '<br>');

const BASE = () => `
* { box-sizing: border-box; margin: 0; padding: 0; }
body { width: ${W}px; font-family: Pretendard, sans-serif; color: ${C.ink}; background: ${C.bg};
       -webkit-font-smoothing: antialiased; word-break: keep-all; }
.card { width: ${W}px; padding: 64px 72px 52px; background: ${C.bg}; position: relative; }
.card::before { content: ''; position: absolute; left: 0; top: 0; right: 0; height: 10px; background: ${C.brand}; }
.kicker { font-size: 26px; font-weight: 700; color: ${C.brand}; letter-spacing: -0.2px; margin-bottom: 14px; }
h2 { font-size: 50px; font-weight: 800; letter-spacing: -1.2px; line-height: 1.25; }
.lead { font-size: 30px; color: ${C.sub}; margin-top: 16px; line-height: 1.5; letter-spacing: -0.4px; }
.foot { display: flex; justify-content: space-between; align-items: flex-end; gap: 24px; margin-top: 44px;
        padding-top: 22px; border-top: 2px solid ${C.line}; font-size: 22px; color: ${C.faint}; line-height: 1.45; }
.foot .site { font-weight: 700; color: ${C.sub}; white-space: nowrap; }
b { font-weight: 800; color: ${C.brandDark}; }
`;

function foot(card) {
  return `<div class="foot"><div>${card.source ? '출처: ' + rich(card.source) : ''}</div><div class="site">생활 정보 노트</div></div>`;
}

function head(card) {
  return `${card.kicker ? `<div class="kicker">${esc(card.kicker)}</div>` : ''}<h2>${rich(card.title)}</h2>${card.lead ? `<p class="lead">${rich(card.lead)}</p>` : ''}`;
}

let SPEC_DIR = '.';
const dataUri = src => {
  const buf = fs.readFileSync(path.resolve(SPEC_DIR, src));
  const type = /\.jpe?g$/i.test(src) ? 'jpeg' : /\.webp$/i.test(src) ? 'webp' : 'png';
  return `data:image/${type};base64,${buf.toString('base64')}`;
};
// art: SVG 면 그대로 넣고, 그림 파일(png·jpg·webp, 예: tools/gen_image.py 로 만든 것)이면 화면을 꽉 채워 깐다
//      pos: 그림을 잘라 맞출 때 기준 위치 (CSS object-position, 예: 'center 70%')
const artHtml = (rel, pos) => /\.svg$/i.test(rel)
  ? fs.readFileSync(path.resolve(SPEC_DIR, rel), 'utf8')
  : `<img src="${dataUri(rel)}" style="width:100%;height:100%;object-fit:cover;object-position:${pos || 'center'};display:block">`;

const T = {
  shots(c) {
    const n = c.items.length;
    return `<style>
      .shots { display: grid; grid-template-columns: ${n === 1 ? 'minmax(0, 600px)' : `repeat(${n}, 1fr)`}; justify-content: center; gap: 32px; margin-top: 36px; align-items: start; }
      .shot .cap { display: flex; align-items: center; gap: 12px; font-size: 28px; font-weight: 800; margin-bottom: 16px; letter-spacing: -0.5px; }
      .shot .cap span { display: inline-flex; width: 44px; height: 44px; border-radius: 50%; background: ${C.brand}; color: #fff;
                        font-size: 24px; align-items: center; justify-content: center; }
      .shot .frame { border: 3px solid ${C.line}; border-radius: 26px; overflow: hidden; background: #fff;
                     box-shadow: 0 10px 30px rgba(20, 40, 80, .10); max-height: ${c.maxHeight || 760}px; }
      .shot img { display: block; width: 100%; }
      .shot .n { font-size: 24px; color: ${C.sub}; margin-top: 14px; line-height: 1.45; }
    </style>
    <div class="card">${head(c)}<div class="shots">${c.items.map((t, i) => `
      <div class="shot"><div class="cap">${n > 1 ? `<span>${i + 1}</span>` : ''}${esc(t.label)}</div>
      <div class="frame"><img src="${dataUri(t.src)}"></div>${t.note ? `<div class="n">${rich(t.note)}</div>` : ''}</div>`).join('')}
    </div>${foot(c)}</div>`;
  },

  cover(c) {
    // c.art: cards.json 기준 SVG 일러스트 경로 → 배경 전체에 깔고 왼쪽에 어두운 그라데이션을 얹어 글씨를 읽기 쉽게
    const art = c.art ? artHtml(c.art, c.pos) : '';
    return `<style>
      .cover { width: ${W}px; height: 630px; padding: 70px 80px; color: #fff; position: relative; overflow: hidden;
               background: linear-gradient(135deg, ${C.brand} 0%, ${C.brandDark} 100%); display: flex; flex-direction: column; }
      .cover > * { position: relative; z-index: 2; }
      .cover .art { position: absolute; inset: 0; z-index: 0; }
      .cover .art svg { width: 100%; height: 100%; display: block; }
      .cover .shade { position: absolute; inset: 0; z-index: 1;
                      background: linear-gradient(90deg, rgba(10,28,68,.92) 0%, rgba(10,28,68,.78) 38%, rgba(10,28,68,.25) 68%, rgba(10,28,68,0) 85%); }
      .cover .tag { align-self: flex-start; font-size: 28px; font-weight: 700; padding: 10px 24px; border-radius: 999px;
                    background: rgba(255,255,255,.16); border: 2px solid rgba(255,255,255,.35); }
      .cover h1 { margin-top: auto; font-size: ${c.size || 76}px; font-weight: 800; line-height: 1.2; letter-spacing: -2px;
                  text-shadow: ${art ? '0 2px 12px rgba(0,0,0,.35)' : 'none'}; }
      .cover h1 em { font-style: normal; color: ${C.accent}; }
      .cover .bar { width: 120px; height: 10px; border-radius: 5px; background: ${C.accent}; margin: 30px 0 24px; }
      .cover .sub { font-size: 32px; font-weight: 500; opacity: .95; letter-spacing: -0.5px; line-height: 1.45;
                    text-shadow: ${art ? '0 2px 10px rgba(0,0,0,.35)' : 'none'}; }
      .cover .site { position: absolute; right: 80px; top: 76px; font-size: 24px; font-weight: 700; opacity: .85;
                     text-shadow: ${art ? '0 1px 10px rgba(0,0,0,.65)' : 'none'}; }
      .cover .ring { position: absolute; right: -120px; bottom: -160px; width: 520px; height: 520px; border-radius: 50%;
                     border: 70px solid rgba(255,255,255,.07); z-index: 0; }
    </style>
    <div class="cover">${art ? `<div class="art">${art}</div><div class="shade"></div>` : '<div class="ring"></div>'}<div class="site">생활 정보 노트</div>
      <div class="tag">${esc(c.tag)}</div>
      <h1>${esc(c.title).replace(/\[\[(.+?)\]\]/g, '<em>$1</em>').replace(/\n/g, '<br>')}</h1>
      <div class="bar"></div><div class="sub">${rich(c.sub)}</div></div>`;
  },

  art(c) {
    // 일러스트 한 장 (+ 선택: 아래쪽 캡션)
    const art = artHtml(c.art, c.pos);
    return `<style>
      .artcard { width: ${W}px; height: 630px; position: relative; overflow: hidden; }
      .artcard svg { width: 100%; height: 100%; display: block; }
      .artcard .cap { position: absolute; left: 40px; top: 36px; padding: 14px 26px; border-radius: 999px;
                      background: rgba(255,255,255,.92); color: ${C.ink}; font-size: 30px; font-weight: 800; letter-spacing: -0.6px;
                      box-shadow: 0 6px 20px rgba(0,0,0,.18); }
      .artcard .cap b { color: ${C.brand}; }
    </style>
    <div class="artcard">${art}${c.caption ? `<div class="cap">${rich(c.caption)}</div>` : ''}</div>`;
  },

  stats(c) {
    const n = c.items.length;
    const cols = n === 4 ? 2 : n;
    return `<style>
      .grid { display: grid; grid-template-columns: repeat(${cols}, 1fr); gap: 22px; margin-top: 40px; }
      .tile { background: ${C.panel}; border-radius: 20px; padding: 34px 34px 30px; }
      .tile .l { font-size: 27px; font-weight: 600; color: ${C.sub}; letter-spacing: -0.4px; }
      .tile .v { font-size: ${cols >= 3 ? 46 : 66}px; font-weight: 800; letter-spacing: -1.5px; margin-top: 10px; color: ${C.ink}; white-space: nowrap; }
      .tile .v small { font-size: .5em; font-weight: 700; margin-left: 4px; color: ${C.sub}; letter-spacing: 0; }
      .tile .n { font-size: 24px; color: ${C.sub}; margin-top: 10px; line-height: 1.45; }
      .tile.hl { background: ${C.brand}; } .tile.hl .l, .tile.hl .n, .tile.hl .v small { color: rgba(255,255,255,.85); }
      .tile.hl .v { color: #fff; }
    </style>
    <div class="card">${head(c)}<div class="grid">${c.items.map((t, i) => `
      <div class="tile${i === (c.highlight ?? 0) ? ' hl' : ''}"><div class="l">${esc(t.label)}</div>
      <div class="v">${esc(t.value)}${t.unit ? `<small>${esc(t.unit)}</small>` : ''}</div>
      ${t.note ? `<div class="n">${rich(t.note)}</div>` : ''}</div>`).join('')}</div>${foot(c)}</div>`;
  },

  columns(c) {
    const max = Math.max(...c.items.map(t => t.value));
    const H = 330;
    const hl = i => isHl(c, i, c.items.length - 1);
    const cw = c.items.length <= 3 ? 300 : 180;
    return `<style>
      .plot { display: flex; align-items: flex-end; justify-content: space-around; height: ${H + 70}px; margin-top: 40px;
              border-bottom: 3px solid ${C.ink}; padding: 0 20px; }
      .col { display: flex; flex-direction: column; align-items: center; justify-content: flex-end; width: ${cw}px; }
      .col .v { font-size: 34px; font-weight: 800; letter-spacing: -0.8px; margin-bottom: 12px; color: ${C.ink}; }
      .col .v.dim { color: ${C.sub}; font-weight: 700; }
      .col .b { width: ${c.items.length <= 3 ? 130 : 96}px; border-radius: 10px 10px 0 0; background: ${C.barSoft}; }
      .col .b.hl { background: ${C.bar}; }
      .labels { display: flex; justify-content: space-around; padding: 16px 20px 0; }
      .labels div { width: ${cw}px; text-align: center; line-height: 1.35; font-size: 27px; font-weight: 600; color: ${C.sub}; }
      .labels div.hl { color: ${C.ink}; font-weight: 800; }
      .unit { font-size: 22px; color: ${C.faint}; text-align: right; margin-top: 18px; }
    </style>
    <div class="card">${head(c)}
      <div class="plot">${c.items.map((t, i) => `<div class="col"><div class="v${hl(i) ? '' : ' dim'}">${esc(t.display ?? t.value.toLocaleString('ko-KR'))}</div>
        <div class="b${hl(i) ? ' hl' : ''}" style="height:${Math.max(6, Math.round((t.value / max) * H))}px"></div></div>`).join('')}</div>
      <div class="labels">${c.items.map((t, i) => `<div class="${hl(i) ? 'hl' : ''}">${esc(t.label).replace(/\n/g, '<br>')}</div>`).join('')}</div>
      ${c.unit ? `<div class="unit">단위: ${esc(c.unit)}</div>` : ''}${foot(c)}</div>`;
  },

  hbars(c) {
    const max = Math.max(...c.items.map(t => t.value));
    const hl = i => isHl(c, i, 0);
    return `<style>
      .rows { margin-top: 40px; display: flex; flex-direction: column; gap: 30px; }
      .row { display: grid; grid-template-columns: 250px 1fr; align-items: center; gap: 24px; }
      .row .l { font-size: 30px; font-weight: 700; letter-spacing: -0.5px; line-height: 1.3; }
      .row .l small { display: block; font-size: 22px; font-weight: 500; color: ${C.sub}; margin-top: 4px; }
      .track { display: flex; align-items: center; gap: 18px; }
      .track .b { height: 46px; border-radius: 0 10px 10px 0; background: ${C.barSoft}; }
      .track .b.hl { background: ${C.bar}; }
      .track .v { font-size: 34px; font-weight: 800; white-space: nowrap; letter-spacing: -0.6px; }
    </style>
    <div class="card">${head(c)}<div class="rows">${c.items.map((t, i) => `
      <div class="row"><div class="l">${esc(t.label)}${t.note ? `<small>${esc(t.note)}</small>` : ''}</div>
      <div class="track"><div class="b${hl(i) ? ' hl' : ''}" style="width:${Math.max(8, Math.round((t.value / max) * 560))}px"></div>
      <div class="v">${esc(t.display ?? t.value.toLocaleString('ko-KR'))}</div></div></div>`).join('')}</div>${foot(c)}</div>`;
  },

  steps(c) {
    return `<style>
      .steps { margin-top: 40px; display: flex; flex-direction: column; gap: 18px; }
      .step { display: grid; grid-template-columns: 76px 1fr; gap: 26px; align-items: start; background: ${C.panel};
              border-radius: 20px; padding: 28px 34px; }
      .step .num { width: 76px; height: 76px; border-radius: 50%; background: ${C.brand}; color: #fff; font-size: 38px;
                   font-weight: 800; display: flex; align-items: center; justify-content: center; }
      .step .t { font-size: 34px; font-weight: 800; letter-spacing: -0.7px; line-height: 1.3; padding-top: 4px; }
      .step .d { font-size: 27px; color: ${C.sub}; margin-top: 8px; line-height: 1.5; letter-spacing: -0.3px; }
    </style>
    <div class="card">${head(c)}<div class="steps">${c.items.map((s, i) => `
      <div class="step"><div class="num">${i + 1}</div><div><div class="t">${rich(s.title)}</div>
      ${s.text ? `<div class="d">${rich(s.text)}</div>` : ''}</div></div>`).join('')}</div>${foot(c)}</div>`;
  },

  checklist(c) {
    return `<style>
      .checks { margin-top: 36px; display: flex; flex-direction: column; gap: 0; }
      .chk { display: grid; grid-template-columns: 54px 1fr; gap: 22px; padding: 24px 0; border-bottom: 2px solid ${C.line}; }
      .chk:last-child { border-bottom: 0; }
      .chk .ic { width: 54px; height: 54px; border-radius: 14px; background: ${C.brand}; position: relative; }
      .chk .ic::after { content: ''; position: absolute; left: 19px; top: 10px; width: 13px; height: 25px;
                        border: solid #fff; border-width: 0 6px 6px 0; transform: rotate(45deg); }
      .chk .t { font-size: 31px; line-height: 1.5; letter-spacing: -0.4px; padding-top: 4px; }
    </style>
    <div class="card">${head(c)}<div class="checks">${c.items.map(t => `
      <div class="chk"><div class="ic"></div><div class="t">${rich(t)}</div></div>`).join('')}</div>${foot(c)}</div>`;
  },

  // 달력: year, months:[1..], holidays:{"MM-DD":"이름"}, subs:["MM-DD"](대체공휴일), leave:["MM-DD"](연차 추천일)
  calendar(c) {
    const pad = n => String(n).padStart(2, '0');
    const H = c.holidays || {}, S = new Set(c.subs || []), L = new Set(c.leave || []);
    const month = m => {
      const first = new Date(Date.UTC(c.year, m - 1, 1)).getUTCDay();
      const last = new Date(Date.UTC(c.year, m, 0)).getUTCDate();
      let cells = '<div class="e"></div>'.repeat(first);
      for (let d = 1; d <= last; d++) {
        const k = `${pad(m)}-${pad(d)}`, wd = (first + d - 1) % 7;
        const cls = [H[k] || S.has(k) ? 'h' : '', L.has(k) ? 'lv' : '', wd === 0 ? 'sun' : wd === 6 ? 'sat' : ''].join(' ');
        const tag = S.has(k) ? '<i>대체</i>' : L.has(k) ? '<i>연차</i>' : '';
        cells += `<div class="d ${cls}"><span>${d}</span>${tag}</div>`;
      }
      const notes = Object.keys(H).filter(k => k.startsWith(pad(m) + '-')).map(k => [k, `${+k.slice(3)}일 ${esc(H[k])}`])
        .concat([...S].filter(k => k.startsWith(pad(m) + '-')).map(k => [k, `${+k.slice(3)}일 대체공휴일`]))
        .sort((x, y) => x[0] < y[0] ? -1 : 1).map(x => x[1]);
      return `<div class="mon"><div class="mh">${m}월</div><div class="grid">${'일월화수목금토'.split('').map((w, i) =>
        `<div class="w${i === 0 ? ' sun' : i === 6 ? ' sat' : ''}">${w}</div>`).join('')}${cells}</div>
        <div class="nt">${notes.length ? notes.join(' · ') : '공휴일 없음'}</div></div>`;
    };
    return `<style>
      .legend { display: flex; gap: 30px; margin-top: 26px; font-size: 24px; color: ${C.sub}; }
      .legend span { display: inline-flex; align-items: center; gap: 10px; }
      .legend em { width: 26px; height: 26px; border-radius: 7px; display: inline-block; }
      .cal { display: grid; grid-template-columns: 1fr 1fr; gap: 34px 44px; margin-top: 30px; }
      .mh { font-size: 34px; font-weight: 800; color: ${C.brandDark}; margin-bottom: 10px; }
      .grid { display: grid; grid-template-columns: repeat(7, 1fr); gap: 4px; }
      .w { text-align: center; font-size: 20px; font-weight: 700; color: ${C.faint}; padding: 4px 0; }
      .d { height: 58px; border-radius: 9px; display: flex; flex-direction: column; align-items: center; justify-content: center;
           font-size: 26px; font-weight: 600; color: ${C.ink}; line-height: 1; }
      .d i { font-style: normal; font-size: 14px; font-weight: 800; margin-top: 3px; }
      .sun, .h { color: #d9363e; } .sat { color: ${C.bar}; }
      .d.h { background: #fde4e4; color: #c8242c; font-weight: 800; }
      .d.lv { background: #d6f5ef; color: #0b7a6c; font-weight: 800; }
      .nt { font-size: 19px; color: ${C.sub}; margin-top: 8px; line-height: 1.45; min-height: 56px; letter-spacing: -0.3px; }
    </style>
    <div class="card">${head(c)}<div class="legend"><span><em style="background:#fde4e4;border:2px solid #e8888c"></em>공휴일 (대체 = 대체공휴일)</span>
      <span><em style="background:#d6f5ef;border:2px solid #6cc9b9"></em>연차 추천일</span></div>
      <div class="cal">${c.months.map(month).join('')}</div>${foot(c)}</div>`;
  },

  // big: 숫자 하나를 크게 (휴대폰에서도 읽히게 글자를 크게 쓴다)
  //   pre(위 작은 글), value, unit, post(아래 한 줄), chips: ["라벨|값", ...]
  big(c) {
    return `<style>
      .bigc { width: ${W}px; padding: 80px 84px 56px; background: ${C.soft}; position: relative; }
      .bigc .k { display: inline-block; font-size: 34px; font-weight: 800; color: #fff; background: ${C.brand};
                 padding: 10px 26px; border-radius: 999px; }
      .bigc .pre { font-size: 50px; font-weight: 700; margin-top: 46px; letter-spacing: -1px; line-height: 1.3; }
      .bigc .val { font-size: 190px; font-weight: 900; color: ${C.brand}; letter-spacing: -6px; line-height: 1.05; margin-top: 14px; }
      .bigc .val small { font-size: 90px; letter-spacing: -2px; margin-left: 10px; }
      .bigc .post { font-size: 44px; font-weight: 600; color: ${C.sub}; margin-top: 18px; letter-spacing: -0.8px; line-height: 1.4; }
      .bigc .chips { display: flex; flex-direction: column; gap: 18px; margin-top: 50px; }
      .bigc .chip { display: flex; justify-content: space-between; align-items: center; background: #fff; border-radius: 22px;
                    padding: 28px 36px; font-size: 42px; font-weight: 700; letter-spacing: -0.8px; box-shadow: 0 6px 18px rgba(0,0,0,.05); }
      .bigc .chip span:last-child { color: ${C.brand}; font-weight: 900; }
      .bigc .foot { border-top-color: rgba(0,0,0,.08); font-size: 26px; }
    </style>
    <div class="bigc">${c.kicker ? `<div class="k">${esc(c.kicker)}</div>` : ''}
      <div class="pre">${rich(c.pre)}</div>
      <div class="val">${esc(c.value)}${c.unit ? `<small>${esc(c.unit)}</small>` : ''}</div>
      ${c.post ? `<div class="post">${rich(c.post)}</div>` : ''}
      ${c.chips ? `<div class="chips">${c.chips.map(s => { const [a, b] = String(s).split('|'); return `<div class="chip"><span>${rich(a)}</span><span>${rich(b ?? '')}</span></div>`; }).join('')}</div>` : ''}
      ${foot(c)}</div>`;
  },

  // compare: 지금 → 바뀌면 (rows: [[항목, 지금, 바뀌면], ...])
  compare(c) {
    const L = c.labels || ['지금', '바뀌면'];
    return `<style>
      .cmp { margin-top: 44px; display: flex; flex-direction: column; gap: 26px; }
      .cmp .it { background: ${C.panel}; border-radius: 26px; padding: 30px 36px; }
      .cmp .nm { font-size: 36px; font-weight: 800; letter-spacing: -0.6px; }
      .cmp .ln { display: grid; grid-template-columns: 1fr 70px 1fr; align-items: center; margin-top: 18px; }
      .cmp .a, .cmp .b2 { border-radius: 18px; padding: 20px 24px; text-align: center; font-size: 42px; letter-spacing: -1px; }
      .cmp .a { background: #fff; color: ${C.faint}; font-weight: 700; }
      .cmp .b2 { background: ${C.brand}; color: #fff; font-weight: 900; }
      .cmp .a small, .cmp .b2 small { display: block; font-size: 24px; font-weight: 700; margin-bottom: 4px; opacity: .8; letter-spacing: 0; }
      .cmp .b2 b { color: #fff; }
      .cmp .ar { text-align: center; font-size: 46px; font-weight: 900; color: ${C.brand}; }
      .card.cmpc h2 { font-size: 60px; }
    </style>
    <div class="card cmpc">${head(c)}<div class="cmp">${c.rows.map(r => `
      <div class="it"><div class="nm">${rich(r[0])}</div><div class="ln">
        <div class="a"><small>${esc(L[0])}</small>${rich(r[1])}</div><div class="ar">→</div>
        <div class="b2"><small>${esc(L[1])}</small>${rich(r[2])}</div></div></div>`).join('')}</div>${foot(c)}</div>`;
  },

  // bars: 휴대폰용 큰 세로 막대 (items 3~5개: {label, value, display})
  bars(c) {
    const max = Math.max(...c.items.map(t => t.value));
    const hl = i => isHl(c, i, c.items.length - 1);
    const H = 420, n = c.items.length, cw = Math.floor((W - 144) / n);
    return `<style>
      .card.barc h2 { font-size: 60px; }
      .bp { display: flex; align-items: flex-end; height: ${H + 90}px; margin-top: 40px; border-bottom: 4px solid ${C.ink}; }
      .bc { width: ${cw}px; display: flex; flex-direction: column; align-items: center; justify-content: flex-end; }
      .bc .v { font-size: 44px; font-weight: 900; letter-spacing: -1.2px; margin-bottom: 14px; color: ${C.sub}; white-space: nowrap; }
      .bc .v.hl { color: ${C.brand}; font-size: 52px; }
      .bc .b { width: ${Math.min(150, cw - 40)}px; border-radius: 16px 16px 0 0; background: ${C.barSoft}; }
      .bc .b.hl { background: ${C.brand}; }
      .bl { display: flex; padding-top: 18px; }
      .bl div { width: ${cw}px; text-align: center; font-size: 36px; font-weight: 700; color: ${C.sub}; line-height: 1.3; letter-spacing: -0.6px; }
      .bl div.hl { color: ${C.ink}; font-weight: 900; }
      .bn { font-size: 32px; color: ${C.sub}; margin-top: 30px; line-height: 1.5; letter-spacing: -0.5px; }
    </style>
    <div class="card barc">${head(c)}
      <div class="bp">${c.items.map((t, i) => `<div class="bc"><div class="v${hl(i) ? ' hl' : ''}">${esc(t.display ?? t.value)}</div>
        <div class="b${hl(i) ? ' hl' : ''}" style="height:${Math.max(10, Math.round(t.value / max * H))}px"></div></div>`).join('')}</div>
      <div class="bl">${c.items.map((t, i) => `<div class="${hl(i) ? 'hl' : ''}">${esc(t.label).replace(/\n/g, '<br>')}</div>`).join('')}</div>
      ${c.note ? `<div class="bn">${rich(c.note)}</div>` : ''}${foot(c)}</div>`;
  },

  table(c) {
    return `<style>
      table { width: 100%; border-collapse: collapse; margin-top: 36px; font-size: 29px; }
      th { background: ${C.brand}; color: #fff; font-weight: 700; padding: 20px 18px; text-align: center; }
      th:first-child { border-radius: 14px 0 0 0; } th:last-child { border-radius: 0 14px 0 0; }
      td { padding: 20px 18px; border-bottom: 2px solid ${C.line}; text-align: center; letter-spacing: -0.3px; }
      td:first-child { font-weight: 700; text-align: left; white-space: nowrap; }
      tr:nth-child(even) td { background: ${C.panel}; }
      tr.hl td { font-weight: 800; color: ${C.brandDark}; }
    </style>
    <div class="card">${head(c)}<table><thead><tr>${c.head.map(h => `<th>${esc(h)}</th>`).join('')}</tr></thead>
      <tbody>${c.rows.map((r, i) => `<tr class="${i === c.highlight ? 'hl' : ''}">${r.map(x => `<td>${rich(x)}</td>`).join('')}</tr>`).join('')}</tbody></table>${foot(c)}</div>`;
  },
};

(async () => {
  const specPath = process.argv[2];
  if (!specPath) { console.error('사용법: node tools/render_cards.js <cards.json> [파일이름만]'); process.exit(1); }
  const only = process.argv[3];
  const spec = JSON.parse(fs.readFileSync(specPath, 'utf8'));
  const outDir = path.dirname(specPath);
  SPEC_DIR = outDir;
  ensureFont();
  const proxy = process.env.HTTPS_PROXY || process.env.https_proxy;
  const browser = await chromium.launch(proxy ? { proxy: { server: proxy } } : {});
  const page = await browser.newPage({ viewport: { width: W, height: 800 }, deviceScaleFactor: 1 });
  for (const card of spec.cards) {
    if (only && card.file !== only) continue;
    useTheme(card.theme || spec.theme || 'gov');
    const make = T[card.type];
    if (!make) throw new Error(`모르는 카드 종류: ${card.type}`);
    await page.setContent(`<!doctype html><html lang="ko"><head><meta charset="utf-8"><style>${BASE()}</style></head><body>${make(card)}</body></html>`);
    await page.evaluate(() => document.fonts.ready);
    const el = await page.$('body > div:last-of-type');
    const out = path.join(outDir, card.file);
    // 그라데이션 표지는 PNG 가 무거워서 .jpg 로 저장할 수 있다
    await el.screenshot(/\.jpe?g$/i.test(out) ? { path: out, type: 'jpeg', quality: 90 } : { path: out });
    console.log(out, fs.statSync(out).size.toLocaleString(), 'bytes');
  }
  await browser.close();
})().catch(e => { console.error(e.message); process.exit(1); });
