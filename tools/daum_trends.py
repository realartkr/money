"""다음(Daum) 실시간 트렌드와 뉴스 홈 기사를 수집한다.

사용법:
  python tools/daum_trends.py snapshot OUT.jsonl     # 지금 상태를 한 줄(JSON)로 덧붙여 저장
  python tools/daum_trends.py brief DIR [시간=24]    # DIR 안의 *.jsonl 을 모아 최근 N시간 이슈 요약 출력

- 실시간 트렌드: www.daum.net 홈 페이지 데이터에 들어 있는 1~10위 (10분마다 갱신, 01~06시는 제한 운영)
- 뉴스: news.daum.net 홈에 실린 기사 제목과 시각(기사 id 의 날짜)
표준 라이브러리만 쓴다 (GitHub Actions 에서 설치 없이 실행).
"""

from __future__ import annotations

import glob
import json
import re
import sys
import urllib.request
from datetime import datetime, timedelta, timezone

KST = timezone(timedelta(hours=9))
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0 Safari/537.36"


def fetch(url: str) -> str:
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept-Language": "ko-KR,ko;q=0.9"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return r.read().decode("utf-8", errors="replace")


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


def brief(directory: str, hours: int = 24) -> dict:
    """최근 N시간 스냅샷을 모아 키워드별 최고 순위·등장 횟수, 시간 안의 뉴스 제목을 정리한다."""
    since = datetime.now(KST) - timedelta(hours=hours)
    kw: dict[str, dict] = {}
    news: dict[str, dict] = {}
    snaps = 0
    for path in sorted(glob.glob(f"{directory}/*.jsonl")):
        for line in open(path, encoding="utf-8"):
            s = json.loads(line)
            if datetime.fromisoformat(s["fetched_at"]) < since:
                continue
            snaps += 1
            for k in (s.get("trends") or {}).get("keywords", []):
                e = kw.setdefault(k["keyword"], {"keyword": k["keyword"], "best_rank": 99, "count": 0,
                                                 "first_seen": s["fetched_at"], "last_seen": s["fetched_at"]})
                e["best_rank"] = min(e["best_rank"], int(k["rank"] or 99))
                e["count"] += 1
                e["last_seen"] = s["fetched_at"]
            for n in s.get("news", []):
                if datetime.fromisoformat(n["time"]) >= since:
                    news.setdefault(n["url"], n)
    keywords = sorted(kw.values(), key=lambda e: (-e["count"], e["best_rank"]))
    return {"since": since.isoformat(timespec="minutes"), "snapshots": snaps, "keywords": keywords,
            "news": sorted(news.values(), key=lambda n: n["time"], reverse=True)}


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else ""
    if cmd == "snapshot":
        s = snapshot(sys.argv[2])
        print(f"{s['fetched_at']} 트렌드 {len((s.get('trends') or {}).get('keywords', []))}개, 뉴스 {len(s.get('news', []))}개",
              s.get("trends_error", ""), s.get("news_error", ""))
    elif cmd == "brief":
        b = brief(sys.argv[2], int(sys.argv[3]) if len(sys.argv) > 3 else 24)
        print(json.dumps(b, ensure_ascii=False, indent=1))
    else:
        print(__doc__)
        sys.exit(1)
