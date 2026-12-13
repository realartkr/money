"""기획 → 자료조사 → 작성 → 품질검사 → (검토) → 발행 흐름."""

from __future__ import annotations

import os
import re
from dataclasses import dataclass, field

from . import prompts
from .calc.pages import build_pages
from .calc.rates import available_years
from .calc.registry import PageRegistry
from .config import AffiliateLink, Category, Config
from .images import ImageResolver, image_issues
from .llm import LLM, LLMError
from .publishers import Publisher, PublishError
from .quality import WARN, check_article, has_errors, normalize_text, similar_title
from .render import ensure_disclosure, to_html
from .store import BudgetExceeded, Draft, DraftStore, Topic, TopicStore, now_kst


@dataclass
class App:
    cfg: Config
    llm: LLM
    publisher_factory: object = None  # () -> Publisher, 발행할 때만 만든다
    log: list[str] = field(default_factory=list)

    def __post_init__(self):
        self.topics = TopicStore(self.cfg.data_dir / "topics.json")
        self.drafts = DraftStore(self.cfg.drafts_dir)
        self.pages = PageRegistry(self.cfg.data_dir / "pages.json")

    def say(self, msg: str) -> None:
        self.log.append(msg)
        print(msg, flush=True)

    @property
    def affiliate_urls(self) -> list[str]:
        return [u for link in self.cfg.affiliate.links for u in (link.url, *link.extra_urls) if u]


def _today() -> str:
    d = now_kst()
    return f"{d.year}년 {d.month}월 {d.day}일"


def _slugify(text: str, fallback: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    return slug[:60].strip("-") or fallback


# ───────────────────────── 1. 글감 기획 ─────────────────────────


def allocate(boards: list[Category], waiting: dict[str, int], count: int) -> list[tuple[Category, int]]:
    """대기 글감이 적은 게시판부터 한 개씩 돌아가며 배분한다."""
    have = {b.name: waiting.get(b.name, 0) for b in boards}
    give = {b.name: 0 for b in boards}
    for _ in range(count):
        name = min(boards, key=lambda b: (have[b.name] + give[b.name], boards.index(b))).name
        give[name] += 1
    return [(b, give[b.name]) for b in boards]


def plan_topics(app: App, count: int | None = None) -> list[Topic]:
    count = count or app.cfg.content.topics_per_plan
    boards = app.cfg.site.board_list()
    topics = app.topics.load()
    existing = [t.title for t in topics] + [d.title for d in app.drafts.all()]
    waiting: dict[str, int] = {}
    for t in topics:
        if t.status == "queued":
            waiting[t.category] = waiting.get(t.category, 0) + 1
    allocation = allocate(boards, waiting, count)

    plan = ", ".join(f"{b.name} {n}" for b, n in allocation if n)
    app.say(f"글감 {count}개를 기획합니다 ({plan})...")
    result = app.llm.generate(
        system=prompts.site_system(app.cfg),
        prompt=prompts.plan_prompt(app.cfg, allocation, existing, _today()),
        schema=prompts.topics_schema([b.name for b in boards]),
        max_tokens=16000,
    )
    data = result.json()

    added: list[Topic] = []
    seen_titles = list(existing)
    seen_keywords = {normalize_text(t.keyword) for t in topics}
    for item in data.get("topics", []):
        title, keyword = item["title"].strip(), item["keyword"].strip()
        if not title or normalize_text(keyword) in seen_keywords:
            continue  # 같은 검색어를 두 글이 노리면 서로 순위를 깎아 먹는다
        if any(similar_title(title, s) for s in seen_titles):
            continue
        topic = Topic(
            id=app.topics.next_id(topics),
            keyword=keyword,
            title=title,
            category=app.cfg.site.board(item.get("category", "")).name,
            intent=item.get("intent", "").strip(),
            angle=item.get("angle", "").strip(),
            created_at=now_kst().isoformat(),
        )
        topics.append(topic)
        added.append(topic)
        seen_titles.append(title)
        seen_keywords.add(normalize_text(keyword))

    app.topics.save(topics)
    app.say(f"새 글감 {len(added)}개 추가 (비용 약 ${result.usd:.3f})")
    for t in added:
        app.say(f"  {t.id}  [{t.category}] {t.title}")
    return added


# ───────────────────────── 2. 자료조사 + 작성 ─────────────────────────


def _relevant_links(links: list[AffiliateLink], topic: Topic) -> list[AffiliateLink]:
    text = f"{topic.title} {topic.keyword} {topic.angle} {topic.notes}"
    picked = [l for l in links if not l.keywords or any(k in text for k in l.keywords)]
    return picked[:15]


def write_topic(app: App, topic: Topic) -> Draft:
    cfg = app.cfg
    board = cfg.site.board(topic.category)
    today = _today()
    cost = 0.0
    research_text, sources = "", []

    # 정확성이 중요한 게시판은 설정과 상관없이 항상 자료조사를 한다
    if cfg.llm.web_research or board.careful:
        app.say(f"[{topic.id}] 자료조사 중: [{board.name}] {topic.title}")
        research = app.llm.generate(
            system=prompts.site_system(cfg),
            prompt=prompts.research_prompt(
                title=topic.title,
                keyword=topic.keyword,
                intent=topic.intent,
                angle=topic.angle,
                board=board,
                today=today,
            ),
            web_search=True,
            max_tokens=16000,
        )
        research_text, sources, cost = research.text, research.sources, cost + research.usd

    links = _relevant_links(cfg.affiliate.links, topic)
    own_pages = app.pages.published()
    app.say(f"[{topic.id}] 본문 작성 중...")
    result = app.llm.generate(
        system=prompts.site_system(cfg),
        prompt=prompts.write_prompt(
            cfg,
            board=board,
            title=topic.title,
            keyword=topic.keyword,
            intent=topic.intent,
            angle=topic.angle,
            notes=topic.notes,
            research=research_text,
            sources=sources,
            links=links,
            own_pages=own_pages,
            today=today,
        ),
        schema=prompts.ARTICLE_SCHEMA,
        max_tokens=64000,
    )
    cost += result.usd
    art = result.json()

    body = ensure_disclosure(art["body_markdown"], cfg.affiliate.disclosure, app.affiliate_urls)
    other_titles = [d.title for d in app.drafts.all()]
    issues = check_article(
        title=art["title"],
        meta_description=art["meta_description"],
        body=body,
        fact_check=art["fact_check"],
        min_chars=cfg.content.min_chars,
        allowed_urls={s["url"] for s in sources} | set(app.affiliate_urls) | {p["url"] for p in own_pages},
        allowed_prefixes=[cfg.site.url, cfg.publish.wordpress.url if cfg.publish.target == "wordpress" else ""],
        other_titles=other_titles,
    )
    if board.careful:
        issues.append(f"{WARN} '{board.name}' 게시판 글입니다. 금액·자격·기간을 공식 사이트와 대조한 뒤 승인하세요.")

    slug = _slugify(art["slug"], topic.id)
    draft = Draft(
        meta={
            "id": topic.id,
            "status": "draft",
            "title": art["title"].strip(),
            "slug": slug,
            "category": board.name,
            "keyword": topic.keyword,
            "meta_description": art["meta_description"].strip(),
            "tags": [t.strip().lstrip("#") for t in art["tags"] if t.strip()][:8],
            "created_at": now_kst().isoformat(),
            "model": result.model,
            "cost_usd": round(cost, 4),
            "checks": issues,
            "fact_check": art["fact_check"],
            "sources": [s["url"] for s in sources],
        },
        body=body,
        path=app.drafts.new_path(topic.id, slug),
    )
    draft.save()
    app.say(f"[{topic.id}] 초안 저장: {draft.path.relative_to(cfg.root)} (비용 약 ${cost:.3f})")
    for issue in issues:
        app.say(f"    {issue}")
    return draft


def next_topic(app: App, queue: list[Topic]) -> Topic:
    """지금까지 쓴 글이 가장 적은 게시판의 글감을 고른다 (같으면 먼저 기획된 것)."""
    written: dict[str, int] = {}
    for d in app.drafts.all():
        name = str(d.meta.get("category", ""))
        written[name] = written.get(name, 0) + 1
    order = {b.name: i for i, b in enumerate(app.cfg.site.board_list())}
    return min(
        queue,
        key=lambda t: (written.get(t.category, 0), order.get(t.category, len(order)), queue.index(t)),
    )


def write_next(app: App, count: int | None = None) -> list[Draft]:
    count = count or app.cfg.content.posts_per_run
    written: list[Draft] = []
    for _ in range(count):
        topics = app.topics.load()
        queue = [t for t in topics if t.status == "queued"]
        if not queue:
            app.say("대기 중인 글감이 없습니다. 먼저 `autoblog plan` 을 실행하세요.")
            break
        topic = next_topic(app, queue)
        try:
            draft = write_topic(app, topic)
        except BudgetExceeded:
            raise
        except (LLMError, KeyError, ValueError) as e:
            topic.status, topic.error = "failed", str(e)[:500]
            app.topics.save(topics)
            app.say(f"[{topic.id}] 작성 실패: {e}")
            continue
        topic.status, topic.error = "drafted", ""
        app.topics.save(topics)
        written.append(draft)

        if app.cfg.publish.auto_publish:
            if draft.meta["checks"]:
                app.say(f"[{topic.id}] 검사 항목이 있어 자동 발행하지 않고 검토 대기로 둡니다.")
            else:
                draft.meta["status"] = "approved"
                draft.save()
    return written


# ───────────────────────── 3. 검토 ─────────────────────────


def approve(app: App, key: str, force: bool = False) -> Draft:
    draft = app.drafts.find(key)
    if draft.status == "published":
        raise ValueError(f"{draft.id} 는 이미 발행된 글입니다.")
    errors = [c for c in draft.meta.get("checks") or [] if has_errors([c])]
    if errors and not force:
        raise ValueError(
            "품질검사 오류가 있습니다. 본문을 고친 뒤 checks 를 지우거나, 확인했다면 --force 로 승인하세요:\n  "
            + "\n  ".join(errors)
        )
    draft.meta["status"] = "approved"
    draft.meta["approved_at"] = now_kst().isoformat()
    draft.save()
    return draft


def unpublish(app: App, key: str) -> Draft:
    """올린 글을 블로그에서 내린다. 'page:<페이지 이름 또는 id>' 면 고정 페이지를 내린다."""
    if key.startswith("page:"):
        return unpublish_page(app, key[len("page:"):])
    draft = app.drafts.find(key)
    if draft.status != "published" or not draft.meta.get("remote_id"):
        raise ValueError(f"{draft.id} 는 블로그에 올라간 글이 아닙니다 (상태: {draft.status}).")
    publisher: Publisher = app.publisher_factory()
    publisher.unpublish(str(draft.meta["remote_id"]))
    draft.meta["status"] = "unpublished"
    draft.meta["unpublished_at"] = now_kst().isoformat()
    draft.save()
    app.say(f"[{draft.id}] 블로그에서 내렸습니다: {draft.title}")
    return draft


def unpublish_page(app: App, key: str) -> None:
    """고정 페이지를 내린다 (초안으로 되돌림). key: data/pages.json 의 페이지 이름 또는 블로거 페이지 id."""
    registry = app.pages.load()
    slug = key if key in registry else next((s for s, v in registry.items() if str(v.get("remote_id")) == key), None)
    remote_id = str(registry[slug]["remote_id"]) if slug else key
    if not remote_id.isdigit():
        raise ValueError(f"내릴 페이지를 찾지 못했습니다: {key} (페이지 이름 또는 숫자 id 를 주세요)")
    publisher = app.publisher_factory()
    if not hasattr(publisher, "unpublish_page"):
        raise ValueError(f"{publisher.name} 발행처는 페이지 내리기를 지원하지 않습니다")
    publisher.unpublish_page(remote_id)
    if slug:
        registry[slug]["status"] = "unpublished"
        registry[slug]["unpublished_at"] = now_kst().isoformat()
        app.pages.save(registry)
    app.say(f"페이지를 블로그에서 내렸습니다 (초안으로 되돌림): {slug or ''} id {remote_id}".replace("  ", " "))


def reject(app: App, key: str) -> Draft:
    draft = app.drafts.find(key)
    draft.meta["status"] = "rejected"
    draft.save()
    return draft


# ───────────────────────── 4. 발행 ─────────────────────────


def render_draft(app: App, draft: Draft) -> tuple[str, str]:
    """초안 → (고지문을 붙인 마크다운, 블로그용 HTML). 그림은 커밋에 고정한 CDN 주소로 바꾼다."""
    body = ensure_disclosure(draft.body, app.cfg.affiliate.disclosure, app.affiliate_urls)
    resolver = None
    if app.cfg.publish.assets_url:
        resolver = ImageResolver(app.cfg.root, draft.path.parent, app.cfg.publish.assets_url)
    return body, to_html(body, app.affiliate_urls, app.cfg.site.url, image_resolver=resolver)


def publish_approved(app: App) -> list[Draft]:
    pending = [d for d in app.drafts.all() if d.status == "approved"]
    if not pending:
        app.say("승인된(approved) 초안이 없습니다.")
        return []
    publisher: Publisher = app.publisher_factory()
    done: list[Draft] = []
    for draft in pending:
        try:
            body, body_html = render_draft(app, draft)
            out = publisher.publish(draft, body_html)
        except (PublishError, ValueError) as e:
            app.say(f"[{draft.id}] 발행 실패: {e}")
            continue
        draft.body = body
        draft.meta.update(
            status="published",
            published_at=now_kst().isoformat(),
            published_to=publisher.name,
            published_url=os.path.relpath(out["url"], app.cfg.root) if publisher.name == "html" else out["url"],
        )
        if out.get("remote_id") is not None:
            draft.meta["remote_id"] = out["remote_id"]
        draft.save()
        done.append(draft)
        app.say(f"[{draft.id}] 발행 완료 → {draft.meta['published_url']}")
    return done


def update_published(app: App, keys: list[str]) -> list[Draft]:
    """이미 올린 글을 초안 파일 내용(본문·제목·게시판)으로 고친다. 주소와 게시 날짜는 그대로다."""
    if not keys:
        raise ValueError("고칠 글 id 를 적어 주세요 (예: m0001 또는 m0001,m0002).")
    drafts = [app.drafts.find(k) for k in keys]
    for d in drafts:
        if d.status != "published" or not d.meta.get("remote_id"):
            raise ValueError(f"{d.id} 는 블로그에 올라간 글이 아닙니다 (상태: {d.status}).")
    publisher: Publisher = app.publisher_factory()
    done: list[Draft] = []
    for draft in drafts:
        try:
            body, body_html = render_draft(app, draft)
            out = publisher.update(str(draft.meta["remote_id"]), draft, body_html)
        except (PublishError, ValueError) as e:
            app.say(f"[{draft.id}] 수정 실패: {e}")
            continue
        draft.body = body
        draft.meta["updated_at"] = now_kst().isoformat()
        if out.get("url"):
            draft.meta["published_url"] = out["url"]
        draft.save()
        done.append(draft)
        app.say(f"[{draft.id}] 수정 완료 → {draft.meta.get('published_url', '')}")
    return done


def recheck(app: App, key: str) -> Draft:
    """초안 파일을 직접 고친 뒤 품질검사를 다시 돌려 checks 를 새로 적는다."""
    draft = app.drafts.find(key)
    cfg = app.cfg
    sources = [str(u) for u in draft.meta.get("sources") or []]
    own = [p["url"] for p in app.pages.published()]
    issues = check_article(
        title=draft.title,
        meta_description=str(draft.meta.get("meta_description", "")),
        body=draft.body,
        fact_check=list(draft.meta.get("fact_check") or []),
        min_chars=cfg.content.min_chars,
        allowed_urls=set(sources) | set(app.affiliate_urls) | set(own),
        allowed_prefixes=[cfg.site.url, cfg.publish.wordpress.url if cfg.publish.target == "wordpress" else ""],
        other_titles=[d.title for d in app.drafts.all() if d.path != draft.path],
    )
    issues += image_issues(draft.body, draft.path.parent, cfg.root)
    category = str(draft.meta.get("category", ""))
    board = next((b for b in cfg.site.board_list() if b.name == category), None)
    if board is not None and board.careful:
        issues.append(f"{WARN} '{board.name}' 게시판 글입니다. 금액·자격·기간을 공식 사이트와 대조한 뒤 승인하세요.")
    draft.meta["checks"] = issues
    draft.save()
    app.say(f"[{draft.id}] 검사 {len(issues)}건")
    for issue in issues:
        app.say(f"    {issue}")
    return draft


# ───────────────────────── 5. 하루치 자동 실행 ─────────────────────────


def run_daily(app: App) -> None:
    """GitHub Actions 나 cron 이 매일 부르는 진입점.

    순서: 승인된 글 발행 → 글감이 모자라면 기획 → 새 초안 작성 → (auto_publish 면) 바로 발행
    """
    remind_yearly_rates(app)
    try:
        publish_approved(app)
    except PublishError as e:
        # 발행 설정이 아직 안 됐어도 초안 작성은 계속한다 (승인된 글은 다음 실행 때 다시 시도)
        app.say(f"발행 건너뜀: {e}")

    queued = [t for t in app.topics.load() if t.status == "queued"]
    if len(queued) < app.cfg.content.min_queue:
        plan_topics(app)

    written = write_next(app)
    if app.cfg.publish.auto_publish and any(d.status == "approved" for d in written):
        try:
            publish_approved(app)
        except PublishError as e:
            app.say(f"발행 건너뜀: {e}")


def check_connection(app: App) -> None:
    """발행처 연결만 확인한다. 글은 올리지 않는다."""
    publisher: Publisher = app.publisher_factory()
    app.say(f"[{publisher.name}] {publisher.check()}")


def show_stats(app: App) -> None:
    """블로그 조회수를 보여 준다. 읽기만 하고 아무것도 바꾸지 않는다."""
    publisher: Publisher = app.publisher_factory()
    if not hasattr(publisher, "stats"):
        raise PublishError(f"{publisher.name} 발행처는 조회수를 볼 수 없습니다.")
    app.say(f"[{publisher.name}] {publisher.stats()}")


# ───────────────────────── 6. 계산기·표 고정 페이지 ─────────────────────────


def remind_yearly_rates(app: App) -> None:
    year = now_kst().year
    if year not in available_years():
        app.say(
            f"[알림] {year}년 4대보험·간이세액표 기준 파일이 아직 없습니다. 새 기준이 발표되면 "
            f"src/autoblog/calc/data/{year}.yaml 을 추가하고 `autoblog pages publish` 로 {year}년 연봉표를 올리세요."
        )


def publish_pages(app: App, *, upload: bool = True, year: int | None = None, only: list[str] | None = None) -> list[dict]:
    """계산기·연봉표 페이지를 만들어 pages/ 에 저장하고, upload 면 블로그 고정 페이지로 올린다.

    only: 올릴 페이지 이름(slug) 목록. 비우면 전부.
    """
    out_dir = app.cfg.root / "pages"
    out_dir.mkdir(parents=True, exist_ok=True)
    built = build_pages(year)
    site = app.cfg.site.url or app.cfg.publish.blogger.blog_url
    _add_page_nav(built, site)
    registry = app.pages.load()
    info = _info_pages(app.cfg.root)
    if site:
        posts = [d for d in app.drafts.all() if d.status == "published" and d.meta.get("published_url")]
        built.append(_resources_page(built, site, app.cfg, registry, info, posts))
    built.extend(info)
    if only:
        unknown = set(only) - {p.slug for p in built}
        if unknown:
            raise ValueError(f"없는 페이지 이름: {', '.join(sorted(unknown))} (있는 것: {', '.join(p.slug for p in built)})")
        built = [p for p in built if p.slug in only]
    for page in built:
        (out_dir / f"{page.slug}.html").write_text(page.html + "\n", encoding="utf-8")
        app.say(f"페이지 생성: pages/{page.slug}.html  ({page.title})")
    if not upload:
        return []

    publisher: Publisher = app.publisher_factory()
    done = []
    for page in built:
        old = registry.get(page.slug, {})
        if old.get("remote_id") and page.slug != "resources" and page.slug not in (only or []):
            # 이미 올린 페이지는 그대로 둔다. 고쳐야 할 때(오류 수정 등)는 --only 로 직접 지정한다
            app.say(f"이미 올린 페이지라 그대로 둡니다: {page.title} ({old.get('url', '')})")
            continue
        try:
            out = publisher.upsert_page(page.title, page.html, old.get("remote_id"), slug=page.slug)
        except PublishError as e:
            app.say(f"페이지 발행 실패 ({page.title}): {e}")
            continue
        entry = {
            "title": page.title,
            "description": page.description,
            "url": out.get("url") or old.get("url", ""),
            "remote_id": out.get("remote_id") or old.get("remote_id"),
            "updated_at": now_kst().isoformat(),
        }
        registry[page.slug] = entry
        done.append(entry)
        if entry["url"]:
            app.say(f"페이지 발행 완료: {page.title} → {entry['url']}")
    app.pages.save(registry)
    if publisher.name == "html":
        app.say("HTML 모드: pages/ 폴더의 파일을 블로그 편집기의 HTML 모드에 붙여넣으세요.")
    return done


def _add_page_nav(pages: list, site_url: str) -> None:
    """각 계산기 페이지 맨 아래에 다른 계산기로 가는 바로가기를 붙인다 (블로그 메뉴 대신)."""
    if not site_url:
        return
    base = site_url.rstrip("/")
    for page in pages:
        links = "".join(
            f'<li><a href="{base}/p/{other.slug}.html">{other.title}</a></li>'
            for other in pages
            if other.slug != page.slug
        )
        nav = f'<h2>다른 계산기</h2><ul class="abc-othercalc">{links}</ul>'
        if page.html.endswith("</div>"):
            page.html = page.html[: -len("</div>")] + nav + "</div>"


def _info_pages(root) -> list:
    """블로그 안내 페이지(개인정보 처리방침 등): site_pages/<slug>.html 을 고정 페이지로 올린다.

    파일 맨 위 주석에 제목과 설명을 적는다: <!-- title: 개인정보 처리방침 --> <!-- description: ... -->
    계산기가 아니므로 '다른 계산기' 바로가기나 자료실 카드에는 넣지 않고, 자료실 아래 '블로그 안내'에만 링크한다.
    """
    from .calc.pages import CSS, Page, _compact, _one_line_css

    folder = root / "site_pages"
    pages = []
    for f in sorted(folder.glob("*.html")) if folder.is_dir() else []:
        text = f.read_text(encoding="utf-8")
        meta = dict(re.findall(r"<!--\s*(title|description):\s*(.*?)\s*-->", text))
        if not meta.get("title"):
            raise ValueError(f"site_pages/{f.name} 맨 위에 <!-- title: 제목 --> 이 없습니다")
        body = re.sub(r"<!--.*?-->", "", text, flags=re.S).strip()
        html = _compact(f'<div class="abc"><style>{_one_line_css(CSS)}</style>{body}</div>')
        pages.append(Page(slug=f.stem, title=meta["title"], html=html, description=meta.get("description", "")))
    return pages


def _resources_page(pages: list, site_url: str, cfg: Config, registry: dict | None = None, info: list | None = None,
                    posts: list | None = None):
    """자료실: 계산기·표를 한곳에 모은 페이지. 아래에 게시판별 최근 글, 게시판(라벨), 블로그 안내 바로가기도 붙인다.

    posts: 발행된 글(Draft) 목록. 글이 하나도 없는 게시판은 빈 화면으로 이어지므로 목록에서 뺀다
    (애드센스 '게시자 콘텐츠가 없는 화면' 대응). posts 가 비어 있으면 게시판을 모두 보여 준다.
    """
    import html as _html
    from urllib.parse import quote

    from .calc.pages import CSS, Page, _compact, _one_line_css

    base = site_url.rstrip("/")
    cards = "".join(
        f'<div class="abc-card"><a href="{base}/p/{pg.slug}.html"><b>{_html.escape(pg.title)}</b></a>'
        f'<p class="abc-sub" style="margin:.4em 0 0">{_html.escape(pg.description)}</p></div>'
        for pg in pages
    )
    by_board: dict[str, list] = {}
    for d in sorted(posts or [], key=lambda d: str(d.meta.get("created_at", "")), reverse=True):
        by_board.setdefault(str(d.meta.get("category", "")), []).append(d)
    live = [b for b in cfg.site.board_list() if not by_board or by_board.get(b.name)]
    boards = "".join(
        f'<li><a href="{base}/search/label/{quote(b.name)}">{_html.escape(b.name)}</a> '
        f'<span class="abc-sub">{_html.escape(b.description)}</span></li>'
        for b in live
    )
    recent = "".join(
        f"<h3>{_html.escape(b.name)}</h3><ul>"
        + "".join(f'<li><a href="{_html.escape(str(d.meta["published_url"]))}">{_html.escape(d.title)}</a></li>'
                  for d in by_board[b.name][:5])
        + "</ul>"
        for b in live if by_board.get(b.name)
    )
    recent_html = f"<h2>게시판별 최근 글</h2>{recent}" if recent else ""
    guide = (
        "<h2>계산기 이용 안내</h2><ul>"
        "<li><b>계산 기준</b>: 국가법령정보센터의 법령 원문과 정부 공식 자료에 나온 세율·요율로 계산합니다. "
        "각 계산기 아래에 근거 조문과 기준 확인일을 적어 두었습니다.</li>"
        "<li><b>개인정보</b>: 입력한 금액은 내 브라우저 안에서만 계산되고 어디에도 보내거나 저장하지 않습니다.</li>"
        "<li><b>결과 활용</b>: 결과는 참고용입니다. 실제 신고·납부 전에는 홈택스 모의계산이나 해당 기관에서 한 번 더 확인하세요.</li>"
        "<li><b>기준이 바뀌면</b>: 세법·요율이 바뀌면 기존 페이지를 고치지 않고 새 기준의 계산기를 새로 만들며, "
        "지난 기준 계산기도 이 자료실에 계속 남겨 둡니다.</li></ul>"
    )
    latest = {pg.slug for pg in pages}
    info = info or []
    info_slugs = {pg.slug for pg in info}
    older = sorted(
        (slug, e) for slug, e in (registry or {}).items()
        if slug not in latest and slug not in info_slugs and slug != "resources" and e.get("url")
    )
    old_list = "".join(
        f'<li><a href="{_html.escape(e["url"])}">{_html.escape(e.get("title", slug))}</a></li>' for slug, e in older
    )
    old_html = f"<h2>지난 기준 계산기·표</h2><ul>{old_list}</ul>" if old_list else ""
    info_list = "".join(
        f'<li><a href="{_html.escape((registry or {}).get(pg.slug, {}).get("url") or f"{base}/p/{pg.slug}.html")}">'
        f"{_html.escape(pg.title)}</a></li>"
        for pg in info
    )
    info_html = f"<h2>블로그 안내</h2><ul>{info_list}</ul>" if info_list else ""
    body = (
        f'<div class="abc"><style>{_one_line_css(CSS)}</style>'
        "<p>연봉·세금 계산기와 표를 모았습니다. 모두 현행 법령 원문의 숫자로 계산하고, "
        "입력한 금액은 브라우저 안에서만 계산되어 저장되지 않습니다.</p>"
        f"{cards}{guide}{old_html}{recent_html}<h2>게시판</h2><ul>{boards}</ul>{info_html}</div>"
    )
    return Page(slug="resources", title="자료실", html=_compact(body),
                description="연봉 실수령액·연말정산·양도소득세 계산기와 연봉표 모음")
