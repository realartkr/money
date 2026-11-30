import json

import httpx2
import pytest

from autoblog import pipeline
from autoblog.config import BloggerConfig, Category, ConfigError, load_config
from autoblog.llm import LLMResult
from autoblog.publishers import PublishError
from autoblog.publishers.blogger import BloggerPublisher
from autoblog.store import Draft, Topic

from conftest import FakeLLM

BOARDS = ["생활비 절약", "IT·전자기기", "정부지원·세금", "취미·라이프"]
WORDS = ["사과", "기차", "우산", "고양이", "바다", "연필", "구름", "자전거", "도서관", "냉장고", "등산", "커피"]


class BoardLLM(FakeLLM):
    """기획 요청에 적힌 게시판별 개수대로 글감을 돌려준다."""

    def generate(self, *, system, prompt, schema=None, web_search=False, max_tokens=32000):
        if schema and "topics" in schema["properties"]:
            self.calls.append({"prompt": prompt, "schema": schema, "web_search": web_search})
            topics = []
            for line in prompt.splitlines():
                for b in BOARDS:
                    if line.startswith(f"- {b} "):
                        n = int(line[len(b) + 3 :].split("개")[0])
                        for i in range(n):
                            w = WORDS[(len(topics) + 5 * len(self.calls)) % len(WORDS)]
                            topics.append({"category": b, "keyword": f"{w} {b}",
                                           "title": f"{w}{len(self.calls)} 이야기: {b}",
                                           "intent": "정보형", "angle": "-"})
            return LLMResult(text=json.dumps({"topics": topics}, ensure_ascii=False), usd=0.01)
        return super().generate(system=system, prompt=prompt, schema=schema, web_search=web_search, max_tokens=max_tokens)


def test_config_has_four_boards_and_blogger(project):
    cfg = load_config(project / "config.yaml")
    assert [c.name for c in cfg.site.categories] == BOARDS
    assert [c.careful for c in cfg.site.categories] == [False, False, True, False]
    assert cfg.publish.target == "blogger"


def test_duplicate_board_names_rejected(project):
    p = project / "config.yaml"
    p.write_text(p.read_text(encoding="utf-8").replace("IT·전자기기", "생활비 절약"), encoding="utf-8")
    with pytest.raises(ConfigError, match="같은 게시판"):
        load_config(p)


def test_allocate_fills_emptiest_boards_first():
    boards = [Category(name=n) for n in "ABCD"]
    alloc = pipeline.allocate(boards, {"A": 3, "B": 0, "C": 1, "D": 0}, 6)
    assert {b.name: n for b, n in alloc} == {"A": 0, "B": 3, "C": 1, "D": 2}


def test_plan_spreads_topics_and_schema_limits_boards(make_app):
    llm = BoardLLM()
    app = make_app(llm)
    added = pipeline.plan_topics(app, 8)
    assert sorted(t.category for t in added) == sorted(BOARDS * 2)
    assert llm.calls[0]["schema"]["properties"]["topics"]["items"]["properties"]["category"]["enum"] == BOARDS


def test_write_rotates_boards_and_careful_rules(make_app):
    llm = BoardLLM()
    app = make_app(llm)
    app.cfg.llm.web_research = False  # 끄더라도 정부지원·세금은 자료조사를 해야 한다
    pipeline.plan_topics(app, 8)
    drafts = []
    for _ in range(4):
        drafts += pipeline.write_next(app, 1)
    assert [d.meta["category"] for d in drafts] == BOARDS, "매일 게시판을 돌아가며 써야 한다"

    research_calls = [c for c in llm.calls if c["web_search"]]
    assert len(research_calls) == 1 and "공식 페이지" in research_calls[0]["prompt"]
    tax = drafts[2]
    assert any("공식 사이트와 대조" in c for c in tax.meta["checks"])
    write_prompt = [c for c in llm.calls if c["schema"] and "body_markdown" in c["schema"]["properties"]][2]["prompt"]
    assert "기준 정보입니다" in write_prompt


def test_tax_board_never_auto_published(make_app):
    app = make_app(BoardLLM())
    app.cfg.publish.auto_publish = True
    pipeline.plan_topics(app, 4)
    drafts = pipeline.write_next(app, 4)
    status = {d.meta["category"]: Draft.load(d.path).status for d in drafts}
    assert status["정부지원·세금"] == "draft"
    assert status["생활비 절약"] == "approved"


def test_daily_run_keeps_writing_when_publisher_not_ready(make_app, project):
    app = make_app(BoardLLM())

    def broken():
        raise PublishError("블로그 주소를 적어 주세요")

    app.publisher_factory = broken
    pipeline.plan_topics(app, 4)
    (d,) = pipeline.write_next(app, 1)
    pipeline.approve(app, d.id)
    pipeline.run_daily(app)
    assert any("발행 건너뜀" in line for line in app.log)
    assert len(app.drafts.all()) == 2, "발행이 실패해도 새 초안은 써야 한다"


# ── 블로거 ──


def _blogger(handler, status="publish"):
    return BloggerPublisher(BloggerConfig(blog_url="https://my.blogspot.com", status=status),
                            "cid", "secret", "rtok", transport=httpx2.MockTransport(handler))


def test_blogger_publish_flow(tmp_path):
    seen = []

    def handler(req):
        seen.append(req)
        if str(req.url).startswith("https://oauth2.googleapis.com/token"):
            form = dict(x.split("=") for x in req.content.decode().split("&"))
            assert form["grant_type"] == "refresh_token" and form["refresh_token"] == "rtok"
            return httpx2.Response(200, json={"access_token": "AT", "expires_in": 3599})
        assert req.headers["authorization"] == "Bearer AT"
        if req.url.path == "/blogger/v3/blogs/byurl":
            assert req.url.params["url"] == "https://my.blogspot.com"
            return httpx2.Response(200, json={"id": "123", "name": "내 블로그", "url": "https://my.blogspot.com/",
                                              "posts": {"totalItems": 5}})
        if req.url.path in ("/blogger/v3/blogs/123/posts/", "/blogger/v3/blogs/123/posts/999"):
            return httpx2.Response(200, json={"id": "999", "url": "https://my.blogspot.com/2026/12/post.html"})
        return httpx2.Response(500)

    pub = _blogger(handler)
    d = Draft(meta={"title": "제목", "slug": "my-post", "category": "정부지원·세금", "tags": ["a", "b"]}, body="", path=tmp_path / "x.md")
    out = pub.publish(d, "<p>본문</p>")
    assert out == {"url": "https://my.blogspot.com/2026/12/post.html", "remote_id": "999"}
    post_req = seen[-1]
    assert post_req.method == "PUT", "새 글은 영어 제목으로 먼저 올린 뒤 한글 제목으로 바꾼다"
    first = [r for r in seen if r.method == "POST" and r.url.path.endswith("/posts/")][0]
    assert first.url.params["isDraft"] == "false"
    body = json.loads(post_req.content)
    assert body["labels"] == ["정부지원·세금"] and body["content"] == "<p>본문</p>"
    assert "글 5개" in pub.check()
    assert sum(1 for r in seen if "oauth2" in str(r.url)) == 1, "토큰은 한 번만 받아야 한다"


def test_blogger_draft_mode_and_expired_token(tmp_path):
    def expired(req):
        return httpx2.Response(400, json={"error": "invalid_grant"})

    with pytest.raises(PublishError, match="프로덕션"):
        _blogger(expired).check()

    def ok(req):
        if "oauth2" in str(req.url):
            return httpx2.Response(200, json={"access_token": "AT"})
        if req.url.path.endswith("/byurl"):
            return httpx2.Response(200, json={"id": "1"})
        assert req.url.params["isDraft"] == "true"
        return httpx2.Response(200, json={"id": "5"})

    d = Draft(meta={"title": "t"}, body="", path=tmp_path / "x.md")
    out = _blogger(ok, status="draft").publish(d, "")
    assert out["url"] == "https://www.blogger.com/blog/post/edit/1/5"


def test_blogger_needs_url_and_keys():
    with pytest.raises(PublishError, match="blog_url"):
        BloggerPublisher(BloggerConfig(blog_url="https://○○.blogspot.com"), "a", "b", "c")
    with pytest.raises(PublishError, match="BLOGGER_REFRESH_TOKEN"):
        BloggerPublisher(BloggerConfig(blog_url="https://x.blogspot.com"), "a", "b", "")


def test_unpublish_reverts_blogger_post(make_app, tmp_path):
    seen = []

    def handler(req):
        if "oauth2" in str(req.url):
            return httpx2.Response(200, json={"access_token": "AT"})
        if req.url.path.endswith("/byurl"):
            return httpx2.Response(200, json={"id": "7"})
        seen.append((req.method, req.url.path))
        return httpx2.Response(200, json={"id": "999", "status": "DRAFT"})

    app = make_app()
    pub = _blogger(handler)
    app.publisher_factory = lambda: pub
    d = Draft(meta={"id": "t0009", "status": "published", "title": "t", "remote_id": "999"}, body="b",
              path=app.cfg.drafts_dir / "t0009-x.md")
    d.save()
    pipeline.unpublish(app, "t0009")
    assert seen == [("POST", "/blogger/v3/blogs/7/posts/999/revert")]
    assert Draft.load(d.path).status == "unpublished"
    with pytest.raises(ValueError, match="올라간 글이 아닙니다"):
        pipeline.unpublish(app, "t0009")
