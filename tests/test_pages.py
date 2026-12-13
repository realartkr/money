import json

import httpx2

from autoblog import pipeline
from autoblog.calc.pages import build_pages, man
from autoblog.config import BloggerConfig
from autoblog.publishers.blogger import BloggerPublisher

from conftest import FakeLLM, long_body


class FakePagePublisher:
    name = "blogger"

    def __init__(self):
        self.calls = []

    def upsert_page(self, title, content_html, page_id=None, slug=""):
        self.calls.append((title, page_id))
        n = page_id or str(100 + len(self.calls))
        return {"url": f"https://my.blogspot.com/p/{n}.html", "remote_id": n}


def test_man_format():
    assert [man(x) for x in (10_000_000, 35_000_000, 100_000_000, 125_000_000)] == [
        "1,000만 원", "3,500만 원", "1억 원", "1억 2,500만 원"]


def test_pages_contain_calculator_and_full_table():
    pages = {p.slug: p for p in build_pages(2026)}
    assert set(pages) == {"salary-calculator", "salary-table-2026", "yearend-calculator-2026", "capital-gains-calculator-2026",
                          "lotto-tax-calculator"}
    cg = pages["capital-gains-calculator-2026"].html
    assert "AutoblogCapitalGains" in cg and "중과 유예가 끝났습니다" in cg and "\n" not in cg
    ye = pages["yearend-calculator-2026"].html
    assert "AutoblogYearend" in ye and "AutoblogSalary" in ye and "9세 이상" in ye and "\n" not in ye
    table = pages["salary-table-2026"].html
    assert table.count("<tr") == 1 + 191  # 머리줄 + 1,000만~2억(100만 단위)
    assert "2억 원" in table and "\n" not in table
    calc = pages["salary-calculator"].html
    assert "window.__ABC_SALARY_R__" in calc and "AutoblogSalary" in calc and "\n" not in calc


def test_publish_pages_keeps_existing_pages(make_app, project):
    """이미 올린 계산기·표는 다시 올리지 않고(작성일 기준으로 둠), 자료실만 새로 고친다."""
    app = make_app()
    pub = FakePagePublisher()
    app.publisher_factory = lambda: pub
    pipeline.publish_pages(app)
    n = len(pub.calls)
    assert all(pid is None for _, pid in pub.calls)
    pipeline.publish_pages(app)
    second = pub.calls[n:]
    assert [t for t, _ in second] == ["자료실"], "두 번째에는 자료실만 고쳐야 한다"
    assert second[0][1] is not None
    saved = json.loads((project / "data" / "pages.json").read_text(encoding="utf-8"))
    assert saved["salary-calculator"]["url"] == "https://my.blogspot.com/p/101.html"
    assert (project / "pages" / "salary-table-2026.html").exists()
    # 오류 수정처럼 꼭 고쳐야 할 때는 이름을 지정하면 기존 페이지를 고친다
    pipeline.publish_pages(app, only=["salary-calculator"])
    assert pub.calls[-1] == ("연봉 실수령액 계산기 (2026년 기준)", "101")


def test_salary_calculator_slug_is_versioned():
    from autoblog.calc.pages import salary_calculator_slug

    assert salary_calculator_slug(2026) == "salary-calculator"
    assert salary_calculator_slug(2027) == "salary-calculator-2027"


def test_resources_page_lists_older_versions(make_app, project):
    app = make_app()
    app.pages.save({"salary-table-2025": {"title": "2025년 연봉 실수령액 표", "url": "https://my.blogspot.com/p/salary-table-2025.html",
                                          "remote_id": "9", "description": "d"}})
    pipeline.publish_pages(app, upload=False)
    html = (project / "pages" / "resources.html").read_text(encoding="utf-8")
    assert "지난 기준 계산기·표" in html and "/p/salary-table-2025.html" in html
    assert html.count('class="abc-card"') == 5


def test_articles_may_link_to_own_calculator(make_app):
    url = "https://my.blogspot.com/p/101.html"
    llm = FakeLLM({"body_markdown": long_body(f"\n\n[연봉 실수령액 계산기]({url})")})
    app = make_app(llm)
    app.pages.save({"salary-calculator": {"title": "연봉 실수령액 계산기", "url": url, "description": "d"}})
    pipeline.plan_topics(app, 2)
    (d,) = pipeline.write_next(app, 1)
    assert not any(url in c for c in d.meta["checks"]), "내 블로그 계산기 링크는 허용돼야 한다"
    write_prompt = llm.calls[-1]["prompt"]
    assert url in write_prompt


def test_blogger_upsert_page_put_when_existing():
    seen = []

    def handler(req):
        seen.append((req.method, req.url.path))
        if "oauth2" in str(req.url):
            return httpx2.Response(200, json={"access_token": "AT"})
        if req.url.path.endswith("/byurl"):
            return httpx2.Response(200, json={"id": "7"})
        return httpx2.Response(200, json={"id": "55", "url": "https://my.blogspot.com/p/x.html"})

    pub = BloggerPublisher(BloggerConfig(blog_url="https://my.blogspot.com"), "a", "b", "c",
                           transport=httpx2.MockTransport(handler))
    assert pub.upsert_page("t", "<p>x</p>")["remote_id"] == "55"
    pub.upsert_page("t", "<p>y</p>", page_id="55")
    assert ("POST", "/blogger/v3/blogs/7/pages") in seen
    assert ("PUT", "/blogger/v3/blogs/7/pages/55") in seen


def test_yearly_reminder(make_app, monkeypatch):
    app = make_app()
    monkeypatch.setattr(pipeline, "available_years", lambda: [2025])
    pipeline.remind_yearly_rates(app)
    assert any("기준 파일이 아직 없습니다" in line for line in app.log)


def test_table_has_search_bar_and_row_data():
    from autoblog.calc.salary import compute
    from autoblog.calc.rates import load_rates

    page = next(p for p in build_pages(2026) if p.slug == "salary-table-2026")
    h = page.html
    for needle in ('id="abc-search"', 'data-mode="salary"', 'data-mode="net"', 'id="abc-q"', 'id="abc-headwrap"', "abc-js"):
        assert needle in h, needle
    R = load_rates(2026)
    net = compute(R, annual_salary=50_000_000, on_date=R["pension"]["periods"][-1]["from"])["net"]
    assert f'data-s="50000000" data-n="{net}"' in h, "검색에 쓰는 연봉·실수령액 값이 각 줄에 있어야 한다"


def test_blogger_new_page_gets_english_address_then_korean_title():
    seen = []

    def handler(req):
        if "oauth2" in str(req.url):
            return httpx2.Response(200, json={"access_token": "AT"})
        if req.url.path.endswith("/byurl"):
            return httpx2.Response(200, json={"id": "7"})
        if req.method == "GET" and req.url.path.endswith("/pages"):
            return httpx2.Response(200, json={"items": [{"id": "9", "url": "https://my.blogspot.com/p/other.html"}]})
        body = json.loads(req.content)
        seen.append((req.method, req.url.path, body["title"]))
        return httpx2.Response(200, json={"id": "55", "url": "https://my.blogspot.com/p/salary-calculator.html"})

    pub = BloggerPublisher(BloggerConfig(blog_url="https://my.blogspot.com"), "a", "b", "c",
                           transport=httpx2.MockTransport(handler))
    out = pub.upsert_page("연봉 실수령액 계산기", "<p>x</p>", slug="salary-calculator")
    assert seen == [("POST", "/blogger/v3/blogs/7/pages", "salary calculator"),
                    ("PUT", "/blogger/v3/blogs/7/pages/55", "연봉 실수령액 계산기")]
    assert out["url"].endswith("/p/salary-calculator.html")


def test_publish_only_selected_page(make_app):
    import pytest as _pytest

    app = make_app()
    pub = FakePagePublisher()
    app.publisher_factory = lambda: pub
    pipeline.publish_pages(app, only=["salary-calculator"])
    assert [t for t, _ in pub.calls] == ["연봉 실수령액 계산기 (2026년 기준)"]
    with _pytest.raises(ValueError, match="없는 페이지"):
        pipeline.publish_pages(app, only=["nope"])


def test_each_page_links_to_other_calculators(make_app, project):
    app = make_app()
    pub = FakePagePublisher()
    app.publisher_factory = lambda: pub
    pipeline.publish_pages(app, upload=False)
    html = (project / "pages" / "salary-calculator.html").read_text(encoding="utf-8")
    assert "다른 계산기" in html and "/p/salary-table-2026.html" in html and "/p/salary-calculator.html" not in html


def test_resources_page_lists_only_calculators(make_app, project):
    app = make_app()
    pub = FakePagePublisher()
    app.publisher_factory = lambda: pub
    pipeline.publish_pages(app, only=["resources"])
    assert [t for t, _ in pub.calls] == ["자료실"]
    html = (project / "pages" / "resources.html").read_text(encoding="utf-8")
    assert html.count('class="abc-card"') == 5
    # 자료실에는 계산기·표만: 게시판(라벨) 링크나 글 목록은 넣지 않는다
    assert "/search/label/" not in html and "게시판" not in html


def test_page_scripts_are_ascii_only():
    """블로거가 스크립트 속 기호(·, −)를 &#183; 로 바꿔 화면에 그대로 보이던 문제 방지."""
    import re

    from autoblog.calc.pages import _js_ascii, build_pages

    for page in build_pages():
        for script in re.findall(r"<script[^>]*>(.*?)</script>", page.html, flags=re.DOTALL):
            assert script.isascii(), page.slug
    assert _js_ascii('a="상·하한 − 😀"') == 'a="\\uc0c1\\u00b7\\ud558\\ud55c \\u2212 \\ud83d\\ude00"'


def test_info_pages_published_but_not_listed_as_calculators(make_app, project):
    """site_pages/ 의 안내 페이지(개인정보 처리방침 등)도 고정 페이지로 올리되, 계산기 바로가기·카드에는 넣지 않는다."""
    (project / "site_pages").mkdir()
    (project / "site_pages" / "privacy-policy.html").write_text(
        "<!-- title: 개인정보 처리방침 -->\n<!-- description: 안내 -->\n<p>첫 문단</p>\n<h2>1. 항목</h2>\n<p>내용</p>\n",
        encoding="utf-8",
    )
    app = make_app()
    pub = FakePagePublisher()
    app.publisher_factory = lambda: pub
    pipeline.publish_pages(app)
    assert ("개인정보 처리방침", None) in pub.calls
    html = (project / "pages" / "privacy-policy.html").read_text(encoding="utf-8")
    assert "<!--" not in html and "\n" not in html.strip() and "다른 계산기" not in html
    resources = (project / "pages" / "resources.html").read_text(encoding="utf-8")
    assert "블로그 안내" not in resources and "privacy-policy" not in resources
    assert resources.count('class="abc-card"') == 5
    calc = (project / "pages" / "salary-calculator.html").read_text(encoding="utf-8")
    assert "privacy-policy" not in calc
    # 두 번째 실행 때 안내 페이지는 이미 올렸으므로 그대로 두고, 자료실의 '지난 기준' 목록에도 넣지 않는다
    n = len(pub.calls)
    pipeline.publish_pages(app)
    assert [t for t, _ in pub.calls[n:]] == ["자료실"]
    resources = (project / "pages" / "resources.html").read_text(encoding="utf-8")
    assert "지난 기준 계산기·표" not in resources


def _page_blogger(existing, created_url="https://my.blogspot.com/p/privacy-policy.html"):
    seen = []

    def handler(req):
        if "oauth2" in str(req.url):
            return httpx2.Response(200, json={"access_token": "AT"})
        if req.url.path.endswith("/byurl"):
            return httpx2.Response(200, json={"id": "7"})
        seen.append((req.method, req.url.path))
        if req.method == "GET" and req.url.path.endswith("/pages"):
            assert ("status", "draft") in req.url.params.multi_items()
            return httpx2.Response(200, json={"items": existing})
        return httpx2.Response(200, json={"id": "55", "url": created_url})

    pub = BloggerPublisher(BloggerConfig(blog_url="https://my.blogspot.com"), "a", "b", "c",
                           transport=httpx2.MockTransport(handler))
    return pub, seen


def test_blogger_refuses_new_page_when_address_taken():
    import pytest as _pytest
    from autoblog.publishers import PublishError

    # 관리 화면에서 직접 만든 같은 주소 페이지가 있으면 새로 만들지 않는다 (중복 페이지 방지)
    pub, seen = _page_blogger([{"id": "481", "title": "개인정보처리방침", "url": "https://my.blogspot.com/p/privacy-policy.html"}])
    with _pytest.raises(PublishError, match="이미 같은 주소의 페이지"):
        pub.upsert_page("개인정보 처리방침", "<p>x</p>", slug="privacy-policy")
    assert not any(m == "POST" for m, _ in seen)


def test_blogger_reverts_page_created_at_suffixed_address():
    import pytest as _pytest
    from autoblog.publishers import PublishError

    pub, seen = _page_blogger([], created_url="https://my.blogspot.com/p/privacy-policy_0163.html")
    with _pytest.raises(PublishError, match="초안으로 되돌렸습니다"):
        pub.upsert_page("개인정보 처리방침", "<p>x</p>", slug="privacy-policy")
    assert ("POST", "/blogger/v3/blogs/7/pages/55/revert") in seen
    assert not any(m == "PUT" for m, _ in seen)


def test_unpublish_page_by_slug_or_id(make_app):
    app = make_app()
    pub, seen = _page_blogger([])
    app.publisher_factory = lambda: pub
    app.pages.save({"privacy-policy": {"title": "p", "url": "https://my.blogspot.com/p/privacy-policy.html", "remote_id": "481"}})
    pipeline.unpublish(app, "page:5112")  # 목록에 없는 중복 페이지는 id 로 내린다
    pipeline.unpublish(app, "page:privacy-policy")
    assert [p for m, p in seen if m == "POST"] == ["/blogger/v3/blogs/7/pages/5112/revert", "/blogger/v3/blogs/7/pages/481/revert"]
    reg = app.pages.load()["privacy-policy"]
    assert reg["status"] == "unpublished"
    assert app.pages.published() == []


def test_lotto_tax_compute_matches_law_examples():
    from autoblog.calc.lotto import compute

    assert compute(2_000_000)["total"] == 0
    r = compute(2_500_000)
    assert (r["tax"], r["local_tax"], r["net"]) == (500_000, 50_000, 1_950_000)
    r = compute(2_000_000_000)
    assert (r["tax"], r["local_tax"], r["net"]) == (570_000_000, 57_000_000, 1_373_000_000)
    assert compute(2_000_000_000, 1_000)["tax"] == 569_999_700


def test_lotto_calculator_page_is_built():
    from autoblog.calc.pages import build_pages

    page = next(p for p in build_pages() if p.slug == "lotto-tax-calculator")
    assert "AutoblogLotto" in page.html and "\n" not in page.html
