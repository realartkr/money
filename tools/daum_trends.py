"""다음(Daum) 실시간 트렌드와 뉴스 홈 기사를 수집한다.

사용법:
  python tools/daum_trends.py snapshot OUT.jsonl     # 지금 상태를 한 줄(JSON)로 덧붙여 저장
  python tools/daum_trends.py brief DIR [시간=24]    # DIR 안의 *.jsonl 을 모아 최근 N시간 이슈 요약(JSON)
  python tools/daum_trends.py report DIR [시간=24]   # 검색어별 머문 시간 표(한국어)

- 실시간 트렌드: www.daum.net 홈 페이지 데이터에 들어 있는 1~10위 (10분마다 갱신, 01~06시는 제한 운영)
- 뉴스: news.daum.net 홈에 실린 기사 제목과 시각(기사 id 의 날짜)
표준 라이브러리만 쓴다 (GitHub Actions 에서 설치 없이 실행).
"""

from __future__ import annotations

import glob
import json
import re
import sys
import time
import urllib.request
from datetime import datetime, timedelta, timezone

KST = timezone(timedelta(hours=9))
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0 Safari/537.36"


def fetch(url: str, tries: int = 3) -> str:
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept-Language": "ko-KR,ko;q=0.9"})
    for attempt in range(tries):
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                return r.read().decode("utf-8", errors="replace")
        except Exception:
            if attempt == tries - 1:
                raise
            time.sleep(5 * (attempt + 1))
    raise AssertionError


def _balanced_json(text: str, start: int) -> dict:
    """text[start] 가 '{' 인 JSON 객체를 괄호 짝을 맞춰 잘라 읽는다."""
    depth, in_str, esc = 0, False, False
    for i in range(start, len(text)):
        c = text[i]
        if in_str:
            if esc:
                esc = False
            elif c == "\\":
                esc = True
            elif c == '"':
                in_str = False
        elif c == '"':
            in_str = True
        elif c == "{":
            depth += 1
        elif c == "}":
            depth -= 1
            if depth == 0:
                return json.loads(text[start : i + 1])
    raise ValueError("JSON 끝을 찾지 못했습니다")


def realtime_trends(home_html: str) -> dict:
    i = home_html.find('"uiType":"REALTIME_TREND_TOP"')
    if i < 0:
        raise ValueError("다음 홈에서 실시간 트렌드 영역을 찾지 못했습니다 (화면 구조가 바뀌었을 수 있음)")
    j = home_html.find('"contents":{"data":', i)
    data = _balanced_json(home_html, j + len('"contents":'))["data"]
    return {
        "updated_at": data.get("updatedAt", ""),
        "keywords": [
            {"rank": k.get("displayRank") or k.get("rank"), "keyword": k.get("keyword", ""), "status": k.get("status", "")}
            for k in data.get("keywords", [])
        ],
    }


_NEWS = re.compile(r'id:"([a-z0-9]+)-(\d{17})",type:"(\w+)",title:"((?:[^"\\]|\\.)*)"')


def news_items(news_html: str) -> list[dict]:
    seen, out = set(), []
    for cp, num, typ, title in _NEWS.findall(news_html):
        if num in seen:
            continue
        seen.add(num)
        t = datetime.strptime(num[:14], "%Y%m%d%H%M%S").replace(tzinfo=KST)
        out.append({"time": t.isoformat(), "title": title.replace('\\"', '"'), "url": f"https://v.daum.net/v/{num}", "type": typ})
    return out


def snapshot(out_path: str) -> dict:
    now = datetime.now(KST).replace(microsecond=0)
    snap = {"fetched_at": now.isoformat()}
    try:
        snap["trends"] = realtime_trends(fetch("https://www.daum.net/"))
    except Exception as e:  # 한쪽이 실패해도 다른 쪽은 남긴다
        snap["trends_error"] = str(e)[:200]
    try:
        snap["news"] = news_items(fetch("https://news.daum.net/"))
    except Exception as e:
        snap["news_error"] = str(e)[:200]
    with open(out_path, "a", encoding="utf-8") as f:
        f.write(json.dumps(snap, ensure_ascii=False) + "\n")
    return snap


def _load(directory: str, since: datetime) -> list[dict]:
    snaps = []
    for path in sorted(glob.glob(f"{directory}/*.jsonl")):
        for line in open(path, encoding="utf-8"):
            s = json.loads(line)
            if datetime.fromisoformat(s["fetched_at"]) >= since and (s.get("trends") or {}).get("keywords"):
                snaps.append(s)
    snaps.sort(key=lambda s: s["fetched_at"])
    out = []
    for s in snaps:
        # 같은 시각(10분 안) 중복 기록은 하나로
        if out and datetime.fromisoformat(s["fetched_at"]) - datetime.fromisoformat(out[-1]["fetched_at"]) < timedelta(minutes=10):
            out[-1] = s
        # 다음은 새벽(01~06시)에 순위를 멈춰 두므로, 갱신 시각이 같은 기록은 한 번만 센다 (머문 시간 부풀림 방지)
        elif out and s["trends"].get("updated_at") and s["trends"].get("updated_at") == out[-1]["trends"].get("updated_at"):
            continue
        else:
            out.append(s)
    return out


def brief(directory: str, hours: int = 24) -> dict:
    """최근 N시간 매시간 기록을 모아 검색어별로 얼마나 오래·높이 머물렀는지 계산한다.

    hours_on: 순위에 있었던 기록 수(대략 시간 수), longest_streak: 가장 길게 연속으로 머문 기록 수,
    best_rank/avg_rank: 최고·평균 순위, history: [시각(HH:MM), 순위] 목록, still_on: 가장 최근 기록에도 있는지
    """
    since = datetime.now(KST) - timedelta(hours=hours)
    snaps = _load(directory, since)
    kw: dict[str, dict] = {}
    for idx, s in enumerate(snaps):
        hhmm = s["fetched_at"][11:16]
        for k in s["trends"].get("keywords", []):
            rank = int(k.get("rank") or 99)
            e = kw.setdefault(k["keyword"], {"keyword": k["keyword"], "hours_on": 0, "longest_streak": 0, "_streak": 0,
                                             "_last_idx": -2, "best_rank": 99, "_rank_sum": 0,
                                             "first_seen": s["fetched_at"], "last_seen": s["fetched_at"], "history": []})
            e["hours_on"] += 1
            e["_streak"] = e["_streak"] + 1 if e["_last_idx"] == idx - 1 else 1
            e["longest_streak"] = max(e["longest_streak"], e["_streak"])
            e["_last_idx"] = idx
            e["best_rank"] = min(e["best_rank"], rank)
            e["_rank_sum"] += rank
            e["last_seen"] = s["fetched_at"]
            e["history"].append([hhmm, rank])
    last_idx = len(snaps) - 1
    keywords = []
    for e in kw.values():
        e["avg_rank"] = round(e.pop("_rank_sum") / e["hours_on"], 1)
        e["still_on"] = e.pop("_last_idx") == last_idx
        e.pop("_streak")
        keywords.append(e)
    keywords.sort(key=lambda e: (-e["hours_on"], -e["longest_streak"], e["avg_rank"]))

    news: dict[str, dict] = {}
    for path in sorted(glob.glob(f"{directory}/*.jsonl")):
        for line in open(path, encoding="utf-8"):
            for n in json.loads(line).get("news", []):
                if datetime.fromisoformat(n["time"]) >= since:
                    news.setdefault(n["url"], n)
    return {
        "since": since.isoformat(timespec="minutes"),
        "snapshots": len(snaps),
        "first_snapshot": snaps[0]["fetched_at"] if snaps else None,
        "last_snapshot": snaps[-1]["fetched_at"] if snaps else None,
        "latest_top10": [k["keyword"] for k in snaps[-1]["trends"]["keywords"]] if snaps else [],
        "keywords": keywords,
        "news": sorted(news.values(), key=lambda n: n["time"], reverse=True),
    }


def report(b: dict, top: int = 15) -> str:
    """브리핑에 넣기 좋은 한국어 표."""
    lines = [f"기록 {b['snapshots']}회 ({(b['first_snapshot'] or '')[5:16]} ~ {(b['last_snapshot'] or '')[5:16]})",
             "| 순위 | 검색어 | 머문 시간 | 최장 연속 | 최고/평균 순위 | 처음 등장 | 지금 |", "|---|---|---|---|---|---|---|"]
    for i, e in enumerate(b["keywords"][:top], 1):
        lines.append(f"| {i} | {e['keyword']} | {e['hours_on']}시간 | {e['longest_streak']}시간 | "
                     f"{e['best_rank']}위 / {e['avg_rank']}위 | {e['first_seen'][5:16].replace('T', ' ')} | {'●' if e['still_on'] else ''} |")
    return "\n".join(lines)


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else ""
    if cmd == "snapshot":
        s = snapshot(sys.argv[2])
        print(f"{s['fetched_at']} 트렌드 {len((s.get('trends') or {}).get('keywords', []))}개, 뉴스 {len(s.get('news', []))}개",
              s.get("trends_error", ""), s.get("news_error", ""))
    elif cmd == "brief":
        b = brief(sys.argv[2], int(sys.argv[3]) if len(sys.argv) > 3 else 24)
        print(json.dumps(b, ensure_ascii=False, indent=1))
    elif cmd == "report":
        b = brief(sys.argv[2], int(sys.argv[3]) if len(sys.argv) > 3 else 24)
        print(report(b))
    else:
        print(__doc__)
        sys.exit(1)
