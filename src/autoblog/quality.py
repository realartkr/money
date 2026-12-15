"""발행 전 자동 품질검사.

[오류] 가 하나라도 있으면 자동 발행하지 않는다. 사람이 검토하고 승인할 때는 --force 로 넘길 수 있다.
[주의] 는 검토할 때 눈여겨볼 점이다. 자동 발행(auto_publish)은 [주의]가 있어도 멈춘다.
"""

from __future__ import annotations

import re
from difflib import SequenceMatcher

ERROR = "[오류]"
WARN = "[주의]"

_URL = re.compile(r"https?://[^\s)\]>\"'<]+")
_HYPE = ["무조건", "100%", "백퍼", "완치", "부작용 없", "절대 손해", "최저가 보장", "효과 보장"]


def normalize_text(text: str) -> str:
    """띄어쓰기·문장부호·대소문자를 무시하고 비교하기 위한 형태."""
    return re.sub(r"[\W_]+", "", text.lower())


def similar_title(a: str, b: str) -> bool:
    """거의 같은 제목인지. '월세 세액공제' / '의료비 세액공제' 처럼 핵심어가 다른 글은 통과시킨다."""
    na, nb = normalize_text(a), normalize_text(b)
    if not na or not nb:
        return False
    return na == nb or SequenceMatcher(None, na, nb).ratio() >= 0.9


def normalize_url(url: str) -> str:
    url = url.strip().rstrip(".,;:!?")
    url = url.split("#", 1)[0]
    return url.rstrip("/").lower()


def extract_urls(markdown: str) -> list[str]:
    return [u.rstrip(".,;:!?") for u in _URL.findall(markdown)]


def plain_length(markdown: str) -> int:
    """마크다운 기호와 URL, 공백을 뺀 글자 수 (블로그에서 흔히 쓰는 '공백 제외' 기준)."""
    text = re.sub(r"\]\([^)]*\)", "]", markdown)
    text = _URL.sub("", text)
    text = re.sub(r"[#*_>`|\-\[\]]", "", text)
    return len(re.sub(r"\s", "", text))


def check_article(
    *,
    title: str,
    meta_description: str,
    body: str,
    fact_check: list[str],
    min_chars: int,
    allowed_urls: set[str],
    allowed_prefixes: list[str],
    other_titles: list[str],
    keyword: str = "",
) -> list[str]:
    issues: list[str] = []

    length = plain_length(body)
    if length < min_chars:
        issues.append(f"{ERROR} 본문이 짧습니다: {length}자 (최소 {min_chars}자)")

    h2 = len(re.findall(r"^## ", body, flags=re.MULTILINE))
    if h2 < 3:
        issues.append(f"{WARN} 소제목(##)이 {h2}개뿐입니다. 읽기 쉽게 나눠 주세요.")

    if re.search(r"^# ", body, flags=re.MULTILINE):
        issues.append(f"{WARN} 본문에 H1(#) 제목이 있습니다. 블로그 제목과 겹칩니다.")

    if not 15 <= len(title) <= 40:
        issues.append(f"{WARN} 제목 길이가 {len(title)}자입니다 (15~40자 권장, 검색 결과에서 뒤가 잘립니다).")
    if keyword and keyword.replace(" ", "") not in title.replace(" ", "")[:20]:
        issues.append(f"{WARN} 검색어 '{keyword}'가 제목 앞 20자 안에 없습니다.")

    if not 50 <= len(meta_description) <= 160:
        issues.append(f"{WARN} 요약문(meta_description)이 {len(meta_description)}자입니다 (50~160자 권장).")

    allowed = {normalize_url(u) for u in allowed_urls}
    prefixes = [normalize_url(p) for p in allowed_prefixes if p]
    for url in dict.fromkeys(extract_urls(body)):
        n = normalize_url(url)
        if n in allowed or any(n.startswith(p) for p in prefixes):
            continue
        issues.append(f"{ERROR} 출처 목록에 없는 링크가 있습니다(지어낸 주소일 수 있음): {url}")

    for word in _HYPE:
        if word in body:
            issues.append(f"{WARN} 과장·단정 표현 '{word}'이(가) 있습니다.")

    for other in other_titles:
        if similar_title(title, other):
            issues.append(f"{ERROR} 기존 글과 제목이 거의 같습니다: '{other}'")
            break

    if fact_check:
        issues.append(f"{WARN} 사람이 확인해야 할 내용이 {len(fact_check)}개 있습니다 (fact_check 참고).")

    return issues


def has_errors(issues: list[str]) -> bool:
    return any(i.startswith(ERROR) for i in issues)
