"""Claude 에게 보내는 지시문과 응답 형식(JSON 스키마)."""

from __future__ import annotations

from .config import AffiliateLink, Category, Config

# ───────────────────────── 공통 ─────────────────────────


def site_system(cfg: Config) -> str:
    s = cfg.site
    boards = "\n".join(f"- {c.name}: {c.description}" for c in s.board_list())
    return f"""당신은 '{s.name}' 블로그의 기획자이자 필자입니다.

블로그 주제: {s.niche}
주요 독자: {s.audience or '일반 독자'}
문체: {s.tone}

게시판:
{boards}

이 블로그는 검색으로 들어온 독자에게 실제로 도움이 되는 글로 신뢰를 쌓는 것이 목표입니다.
검색엔진은 사람에게 도움이 되지 않는 대량 생산 글을 걸러내므로, 양보다 정확성과 쓸모를 우선합니다."""


# 틀리면 독자가 손해 보는 게시판(careful)에 붙는 추가 규칙
CAREFUL_RESEARCH = """
[이 게시판은 정확성이 특히 중요합니다]
- 정부·공공기관(gov.kr, 국세청, 복지로, 각 부처 등) 공식 페이지를 먼저 찾고, 블로그·카페 글은 근거로 쓰지 마세요.
- 금액, 자격 조건, 신청 기간, 제출 서류는 반드시 공식 출처로 확인하고 몇 년 기준인지 함께 적으세요.
- 올해 기준 정보를 찾지 못했으면 그렇다고 분명히 적으세요."""

CAREFUL_WRITE = """
9. 이 글은 '{board}' 게시판 글로, 틀리면 독자가 손해를 봅니다.
   - 첫 문단 바로 아래에 "※ 이 글은 {today} 기준 정보입니다. 신청 전 공식 사이트에서 최신 내용을 꼭 확인하세요." 를 넣으세요.
   - 금액·자격·기간·서류는 공식 출처가 있는 것만 쓰고, 해당 문장 끝에 출처 링크를 붙이세요.
   - 올해 기준인지 확실하지 않은 내용은 전부 fact_check 에 올리세요.
   - 개인 상황에 따라 달라지는 내용은 "해당 기관에 문의" 로 안내하고 단정하지 마세요."""


# ───────────────────────── 글감 기획 ─────────────────────────


def topics_schema(board_names: list[str]) -> dict:
    return {
        "type": "object",
        "properties": {
            "topics": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "category": {"type": "string", "enum": board_names, "description": "게시판 이름"},
                        "keyword": {"type": "string", "description": "독자가 실제로 검색할 법한 핵심 검색어"},
                        "title": {"type": "string", "description": "글 제목 (40자 안팎)"},
                        "intent": {"type": "string", "description": "정보형 / 비교형 / 방법형 / 구매형 중 하나"},
                        "angle": {"type": "string", "description": "다른 글과 차별되는 이 글만의 관점 한두 문장"},
                    },
                    "required": ["category", "keyword", "title", "intent", "angle"],
                    "additionalProperties": False,
                },
            }
        },
        "required": ["topics"],
        "additionalProperties": False,
    }


def plan_prompt(cfg: Config, allocation: list[tuple[Category, int]], existing_titles: list[str], today: str) -> str:
    total = sum(n for _, n in allocation)
    lines = []
    for board, n in allocation:
        if n <= 0:
            continue
        kw = ", ".join(board.keywords + cfg.site.seed_keywords) or "(없음: 게시판 설명에서 직접 떠올리세요)"
        lines.append(f"- {board.name} {n}개 / 다루는 글: {board.description} / 출발점 검색어: {kw}")
    existing = "\n".join(f"- {t}" for t in existing_titles[-200:]) or "- (아직 없음)"
    return f"""오늘은 {today}입니다. 이 블로그에 새로 쓸 글감 {total}개를 기획해 주세요.

게시판별 개수:
{chr(10).join(lines)}

이미 기획했거나 쓴 글 (겹치지 않게 하세요):
{existing}

기준:
- 독자가 실제로 검색창에 칠 법한 구체적인 질문이나 고민 하나에 답하는 글
- 너무 넓은 주제(예: "절약 방법")보다 좁고 구체적인 주제(예: "원룸 에어컨 전기요금 한 달 계산법")
- 계절·시기에 맞는 주제를 일부 섞기 (연말정산 시즌, 여름 냉방비 등)
- 각 글은 서로 다른 검색어를 노려야 함
- 건강·법률 상담, 투자 종목 추천처럼 개인에게 단정적인 조언을 해야 하는 주제는 피하기"""


# ───────────────────────── 자료조사 ─────────────────────────


def research_prompt(
    *, title: str, keyword: str, intent: str, angle: str, board: Category, today: str
) -> str:
    extra = CAREFUL_RESEARCH if board.careful else ""
    return f"""오늘은 {today}입니다. 아래 블로그 글을 쓰기 전에 자료조사를 해 주세요.

게시판: {board.name}
제목: {title}
핵심 검색어: {keyword}
글 성격: {intent}
기획 방향: {angle}

웹 검색으로 최신 정보를 확인하고, 다음을 정리해 주세요.
1. 핵심 사실: 수치, 가격대, 요금, 날짜, 제도·규정 등. 사실마다 출처 URL을 붙이세요.
2. 독자가 자주 묻는 질문과 그 답
3. 흔한 오해나 주의할 점
4. 출처끼리 말이 다르거나 확실하지 않은 부분

확인된 내용만 쓰고, 추측은 쓰지 마세요. 공식 기관·제조사·공신력 있는 매체를 우선하세요.{extra}"""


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
    board: Category,
    title: str,
    keyword: str,
    intent: str,
    angle: str,
    notes: str,
    research: str,
    sources: list[dict[str, str]],
    links: list[AffiliateLink],
    today: str,
    own_pages: list[dict] | None = None,
) -> str:
    pages_block = "\n".join(f"- {p['title']}: {p['url']} ({p.get('description', '')})" for p in (own_pages or [])) or "(없음)"
    source_lines = "\n".join(f"- {s['title'] or '(제목 없음)'}: {s['url']}" for s in sources) or "(없음)"
    research = research.strip() or (
        "(자료조사 없음: 널리 알려진 일반 상식만 쓰고, 구체적인 수치·가격·날짜는 fact_check 에 올리세요)"
    )
    notes_block = f"\n[필자 메모] (블로그 주인이 직접 적은 경험·의견. 글에 녹이세요)\n{notes.strip()}\n" if notes.strip() else ""
    site_link = f"\n   - 이 블로그 주소({cfg.site.url})로 시작하는 내부 링크" if cfg.site.url else ""
    careful = CAREFUL_WRITE.format(board=board.name, today=today) if board.careful else ""
    return f"""오늘은 {today}입니다. 아래 기획으로 블로그 글 한 편을 써 주세요.

[기획]
게시판: {board.name} ({board.description})
제목 초안: {title}
핵심 검색어: {keyword}
글 성격: {intent}
기획 방향: {angle}
{notes_block}
[자료조사 메모]
{research}

[자료조사 출처]
{source_lines}

[쓸 수 있는 제휴 링크] (글 내용과 정말 관련 있을 때만 최대 3개, 억지로 넣지 마세요)
{_links_block(links)}

[이 블로그의 계산기·표] (글 주제와 직접 관련 있으면 본문에 1개까지 "직접 계산해 보기" 식으로 링크하세요)
{pages_block}

[작성 원칙]
1. 맨 위에 "요약" 굵은 글씨와 3~5줄 글머리표로 검색한 사람이 원하는 답(날짜·금액·대상)을 먼저 주세요.
   그다음 바로 핵심 표 1개를 두어, 요약과 표만 봐도 궁금한 것이 풀리게 하세요.
2. 구체적인 수치·가격·날짜·규정은 자료조사 메모에 있는 것만 쓰고, 메모에 없는 숫자는 만들지 마세요.
   확신이 없는 문장은 fact_check 에 그대로 옮겨 적으세요.
3. 직접 써 봤다는 체험담, 가짜 후기, 가짜 인용, 가상의 인물 사례를 지어내지 마세요.
   1인칭 경험 대신 "이런 경우에는 ~" 처럼 독자 상황별로 안내하세요.
4. "무조건", "100%", "최고" 같은 과장과, 건강·법률·투자에 대한 단정적인 조언은 피하세요.
5. 구성: 요약(글머리표) → 핵심 표 → 짧은 ## 소제목 3~5개 → ## 자주 묻는 질문 → ## 참고 자료
   - 앞부분은 짧게: 문단은 2~3문장, 같은 내용을 표·목록·문장으로 반복하지 마세요.
   - 그림 카드와 같은 내용의 표나 목록을 카드 바로 아래에 다시 쓰지 마세요(카드 아래에는 한두 문장 해설만).
   - 분량이 모자라면 앞부분을 늘리지 말고, 맨 뒤 "## 참고 자료"에 근거 법령·규정 요약, 상세 표, 계산 근거처럼
     더 알고 싶은 사람용 자료를 붙이세요.
6. 링크는 아래 URL만 쓸 수 있습니다. 그 밖의 URL은 절대 만들지 마세요.
   - [자료조사 출처]의 URL (근거를 밝힐 때)
   - [쓸 수 있는 제휴 링크]의 URL
   - [이 블로그의 계산기·표]의 URL{site_link}
7. 분량은 공백 제외 {cfg.content.min_chars}자 이상(참고 자료 포함). 같은 말을 반복해 분량을 채우지 마세요.
   첫 문단 아래에 "※ 이 글은 {today} 기준 정보입니다"를 넣고, "나중에 이 글을 고치겠다" 같은 약속은 쓰지 마세요(올린 글은 고치지 않습니다).
8. 본문에 글 제목(H1)과 광고 고지문은 넣지 마세요. 고지문은 프로그램이 자동으로 붙입니다.{careful}"""
