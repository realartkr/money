"""Claude 에게 보내는 지시문과 응답 형식(JSON 스키마)."""

from __future__ import annotations

from .config import AffiliateLink, Config

# ───────────────────────── 공통 ─────────────────────────


def site_system(cfg: Config) -> str:
    s = cfg.site
    return f"""당신은 '{s.name}' 블로그의 기획자이자 필자입니다.

블로그 주제: {s.niche}
주요 독자: {s.audience or '일반 독자'}
문체: {s.tone}

이 블로그는 검색으로 들어온 독자에게 실제로 도움이 되는 글로 신뢰를 쌓는 것이 목표입니다.
검색엔진은 사람에게 도움이 되지 않는 대량 생산 글을 걸러내므로, 양보다 정확성과 쓸모를 우선합니다."""


# ───────────────────────── 글감 기획 ─────────────────────────

TOPICS_SCHEMA = {
    "type": "object",
    "properties": {
        "topics": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "keyword": {"type": "string", "description": "독자가 실제로 검색할 법한 핵심 검색어"},
                    "title": {"type": "string", "description": "글 제목 (40자 안팎)"},
                    "intent": {"type": "string", "description": "정보형 / 비교형 / 방법형 / 구매형 중 하나"},
                    "angle": {"type": "string", "description": "다른 글과 차별되는 이 글만의 관점 한두 문장"},
                },
                "required": ["keyword", "title", "intent", "angle"],
                "additionalProperties": False,
            },
        }
    },
    "required": ["topics"],
    "additionalProperties": False,
}


def plan_prompt(cfg: Config, count: int, existing_titles: list[str], today: str) -> str:
    seeds = "\n".join(f"- {k}" for k in cfg.site.seed_keywords) or "- (없음: 주제에서 직접 떠올리세요)"
    existing = "\n".join(f"- {t}" for t in existing_titles[-200:]) or "- (아직 없음)"
    return f"""오늘은 {today}입니다. 이 블로그에 새로 쓸 글감 {count}개를 기획해 주세요.

출발점 검색어:
{seeds}

이미 기획했거나 쓴 글 (겹치지 않게 하세요):
{existing}

기준:
- 독자가 실제로 검색창에 칠 법한 구체적인 질문이나 고민 하나에 답하는 글
- 너무 넓은 주제(예: "절약 방법")보다 좁고 구체적인 주제(예: "원룸 에어컨 전기요금 한 달 계산법")
- 계절·시기에 맞는 주제를 일부 섞기
- 각 글은 서로 다른 검색어를 노려야 함
- 의학·법률·투자처럼 틀리면 독자가 크게 손해 보는 주제는 피하기"""


# ───────────────────────── 자료조사 ─────────────────────────


def research_prompt(title: str, keyword: str, intent: str, angle: str, today: str) -> str:
    return f"""오늘은 {today}입니다. 아래 블로그 글을 쓰기 전에 자료조사를 해 주세요.

제목: {title}
핵심 검색어: {keyword}
글 성격: {intent}
기획 방향: {angle}

웹 검색으로 최신 정보를 확인하고, 다음을 정리해 주세요.
1. 핵심 사실: 수치, 가격대, 요금, 날짜, 제도·규정 등. 사실마다 출처 URL을 붙이세요.
2. 독자가 자주 묻는 질문과 그 답
3. 흔한 오해나 주의할 점
4. 출처끼리 말이 다르거나 확실하지 않은 부분

확인된 내용만 쓰고, 추측은 쓰지 마세요. 공식 기관·제조사·공신력 있는 매체를 우선하세요."""


# ───────────────────────── 본문 작성 ─────────────────────────

ARTICLE_SCHEMA = {
    "type": "object",
    "properties": {
        "title": {"type": "string", "description": "검색 결과에 보일 제목 (40자 안팎)"},
        "slug": {"type": "string", "description": "URL용 영문 소문자-하이픈 (예: aircon-electric-bill)"},
        "meta_description": {"type": "string", "description": "검색 결과 요약문 80~150자"},
        "tags": {"type": "array", "items": {"type": "string"}, "description": "태그 3~8개"},
        "body_markdown": {"type": "string", "description": "본문 마크다운. 제목(H1) 없이 ## 소제목부터"},
        "fact_check": {
            "type": "array",
            "items": {"type": "string"},
            "description": "발행 전 사람이 확인해야 할 문장이나 수치. 없으면 빈 배열",
        },
    },
    "required": ["title", "slug", "meta_description", "tags", "body_markdown", "fact_check"],
    "additionalProperties": False,
}


def _links_block(links: list[AffiliateLink]) -> str:
    if not links:
        return "(없음: 제휴 링크를 넣지 마세요)"
    lines = []
    for link in links:
        note = f" / {link.note}" if link.note else ""
        lines.append(f"- {link.name}: {link.url}{note}")
    return "\n".join(lines)


def write_prompt(
    cfg: Config,
    *,
    title: str,
    keyword: str,
    intent: str,
    angle: str,
    notes: str,
    research: str,
    sources: list[dict[str, str]],
    links: list[AffiliateLink],
    today: str,
) -> str:
    source_lines = "\n".join(f"- {s['title'] or '(제목 없음)'}: {s['url']}" for s in sources) or "(없음)"
    research = research.strip() or (
        "(자료조사 없음: 널리 알려진 일반 상식만 쓰고, 구체적인 수치·가격·날짜는 fact_check 에 올리세요)"
    )
    notes_block = notes.strip() or "(없음)"
    site_link = f"\n- 이 블로그 주소({cfg.site.url})로 시작하는 내부 링크" if cfg.site.url else ""
    return f"""오늘은 {today}입니다. 아래 기획으로 블로그 글 한 편을 써 주세요.

[기획]
제목 초안: {title}
핵심 검색어: {keyword}
글 성격: {intent}
기획 방향: {angle}

[필자 메모] (블로그 주인이 직접 적은 경험·의견. 있으면 글에 녹이세요)
{notes_block}

[자료조사 메모]
{research}

[자료조사 출처]
{source_lines}

[쓸 수 있는 제휴 링크] (글 내용과 정말 관련 있을 때만 최대 3개, 억지로 넣지 마세요)
{_links_block(links)}

[작성 원칙]
1. 첫 문단에서 검색한 사람이 원하는 답을 바로 요약해 주세요.
2. 구체적인 수치·가격·날짜·규정은 자료조사 메모에 있는 것만 쓰고, 메모에 없는 숫자는 만들지 마세요.
   확신이 없는 문장은 fact_check 에 그대로 옮겨 적으세요.
3. 직접 써 봤다는 체험담, 가짜 후기, 가짜 인용, 가상의 인물 사례를 지어내지 마세요.
   경험담은 [필자 메모]에 있는 것만 쓸 수 있습니다.
4. "무조건", "100%", "최고" 같은 과장과, 건강·법률·투자에 대한 단정적인 조언은 피하세요.
5. 구성: 요약 답 → ## 소제목 4~7개 → (필요하면 표나 체크리스트) → ## 자주 묻는 질문 → ## 마무리
6. 링크는 아래 URL만 쓸 수 있습니다. 그 밖의 URL은 절대 만들지 마세요.
   - [자료조사 출처]의 URL (근거를 밝힐 때)
   - [쓸 수 있는 제휴 링크]의 URL{site_link}
7. 분량은 공백 제외 {cfg.content.min_chars}자 이상. 같은 말을 반복해 분량을 채우지 마세요.
8. 본문에 글 제목(H1)과 광고 고지문은 넣지 마세요. 고지문은 프로그램이 자동으로 붙입니다."""
