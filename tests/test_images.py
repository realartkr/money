import json
import struct
import subprocess
import zlib

import httpx2
import pytest

from autoblog import pipeline
from autoblog.config import BloggerConfig
from autoblog.images import ImageResolver, image_issues, image_size, markdown_images
from autoblog.publishers.blogger import BloggerPublisher
from autoblog.render import to_html
from autoblog.store import Draft

from conftest import long_body

CDN = "https://cdn.jsdelivr.net/gh/realartkr/money@{sha}/{path}"


def png(w, h):
    ihdr = struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)
    chunk = lambda t, d: struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d))
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) + chunk(b"IEND", b"")


def jpeg(w, h):
    app0 = b"\xff\xe0" + struct.pack(">H", 16) + b"JFIF\x00\x01\x01\x00\x00\x01\x00\x01\x00\x00"
    sof0 = b"\xff\xc0" + struct.pack(">HBHHB", 11, 8, h, w, 1) + b"\x01\x11\x00"
    return b"\xff\xd8" + app0 + sof0 + b"\xff\xd9"


def test_image_size_png_and_jpeg(tmp_path):
    (tmp_path / "a.png").write_bytes(png(1200, 630))
    (tmp_path / "b.jpg").write_bytes(jpeg(800, 450))
    (tmp_path / "c.gif").write_bytes(b"GIF89a....")
    assert image_size(tmp_path / "a.png") == (1200, 630)
    assert image_size(tmp_path / "b.jpg") == (800, 450)
    assert image_size(tmp_path / "c.gif") is None
    assert image_size(tmp_path / "none.png") is None


def test_markdown_images():
    body = '글\n\n![표지 그림](../assets/posts/m1/01.png)\n\n![](https://x.com/a.png "제목")\n'
    assert markdown_images(body) == [("표지 그림", "../assets/posts/m1/01.png"), ("", "https://x.com/a.png")]


def test_to_html_resolves_local_images_and_adds_attrs():
    calls = []

    def resolver(src):
        calls.append(src)
        return "https://cdn.example/" + src.split("/")[-1], (1200, 630)

    body = "![표지](../assets/posts/m1/01.png)\n\n본문\n\n![그래프 \"A\"](../assets/posts/m1/02.png)\n"
    out = to_html(body, [], image_resolver=resolver)
    assert calls == ["../assets/posts/m1/01.png", "../assets/posts/m1/02.png"]
    first, second = out.split("<img ")[1:]
    assert first.startswith('src="https://cdn.example/01.png" alt="표지" width="1200" height="630"')
    assert "loading" not in first and 'loading="lazy"' in second
    assert "max-width:100%" in first and "height:auto" in first
    assert "&quot;A&quot;" in second  # 설명 속 따옴표가 속성을 깨지 않는다


def test_to_html_without_resolver_keeps_remote_images():
    out = to_html("![a](https://x.com/a.png)", [])
    assert 'src="https://x.com/a.png"' in out and "width=" not in out


def test_image_issues(tmp_path):
    root = tmp_path
    (root / "drafts").mkdir()
    (root / "assets").mkdir()
    (root / "assets" / "ok.png").write_bytes(png(10, 10))
    (root / "assets" / "bad.gif").write_bytes(b"GIF89a")
    body = ("![정상](../assets/ok.png)\n![](../assets/ok.png)\n![없음](../assets/none.png)\n"
            "![형식](../assets/bad.gif)\n![밖](../../outside.png)\n![원격](https://x.com/a.png)")
    (tmp_path.parent / "outside.png").write_bytes(png(1, 1))
    issues = image_issues(body, root / "drafts", root)
    assert any("설명(alt)이 비었습니다" in i for i in issues)
    assert any(i.startswith("[오류]") and "none.png" in i for i in issues)
    assert any(i.startswith("[오류]") and "bad.gif" in i for i in issues)
    assert any(i.startswith("[오류]") and "outside.png" in i for i in issues)
    assert not any("ok.png" in i and i.startswith("[오류]") for i in issues)
    assert len(issues) == 4


def test_resolver_pins_commit_of_image(tmp_path, monkeypatch):
    monkeypatch.delenv("GITHUB_SHA", raising=False)
    root = tmp_path
    (root / "drafts").mkdir()
    (root / "assets").mkdir()
    (root / "assets" / "a.png").write_bytes(png(300, 200))
    git = ["git", "-c", "user.email=t@example.com", "-c", "user.name=t"]
    subprocess.run(["git", "init", "-q"], cwd=root, check=True)
    subprocess.run(git + ["add", "."], cwd=root, check=True)
    subprocess.run(git + ["commit", "-qm", "img"], cwd=root, check=True)
    sha = subprocess.run(["git", "rev-parse", "HEAD"], cwd=root, capture_output=True, text=True).stdout.strip()
    # 나중 커밋이 있어도 그림이 마지막으로 바뀐 커밋에 고정된다
    (root / "other.txt").write_text("x")
    subprocess.run(git + ["add", "."], cwd=root, check=True)
    subprocess.run(git + ["commit", "-qm", "other"], cwd=root, check=True)

    r = ImageResolver(root, root / "drafts", CDN)
    url, size = r("../assets/a.png")
    assert url == f"https://cdn.jsdelivr.net/gh/realartkr/money@{sha}/assets/a.png"
    assert size == (300, 200)
    assert r("https://x.com/b.png") == ("https://x.com/b.png", None)
    with pytest.raises(ValueError, match="그림 파일이 없습니다"):
        r("../assets/none.png")

    (root / "assets" / "new.png").write_bytes(png(1, 1))
    with pytest.raises(ValueError, match="커밋되지 않았습니다"):
        r("../assets/new.png")


class FakeUpdater:
    name = "fake"

    def __init__(self):
        self.updated = []
        self.published = []

    def update(self, remote_id, draft, body_html):
        self.updated.append((remote_id, draft.title, body_html))
        return {"url": "https://my.blogspot.com/2026/12/a.html", "remote_id": remote_id}

    def publish(self, draft, body_html):
        self.published.append(draft.id)
        return {"url": "https://my.blogspot.com/x.html", "remote_id": "1"}


def _with_image(app, monkeypatch, status="published", image=True):
    monkeypatch.setenv("GITHUB_SHA", "f" * 40)
    root = app.cfg.root
    (root / "assets" / "posts" / "m0001").mkdir(parents=True, exist_ok=True)
    if image:
        (root / "assets" / "posts" / "m0001" / "01.png").write_bytes(png(1200, 630))
    d = Draft(meta={"id": "m0001", "status": status, "title": "연말정산 가이드", "category": "정부지원·세금",
                    "remote_id": "555", "published_url": "https://my.blogspot.com/old.html",
                    "meta_description": "설명" * 30, "sources": []},
              body="![연말정산 표지](../assets/posts/m0001/01.png)\n\n" + long_body(),
              path=app.cfg.drafts_dir / "m0001-yearend.md")
    d.save()
    return d


def test_update_published_rewrites_post_with_cdn_images(make_app, monkeypatch):
    app = make_app()
    pub = FakeUpdater()
    app.publisher_factory = lambda: pub
    d = _with_image(app, monkeypatch)
    pipeline.update_published(app, ["m0001"])
    (rid, title, html), = pub.updated
    assert rid == "555" and title == "연말정산 가이드"
    assert f'src="https://cdn.jsdelivr.net/gh/realartkr/money@{"f" * 40}/assets/posts/m0001/01.png"' in html
    saved = Draft.load(d.path)
    assert saved.meta["updated_at"] and saved.status == "published"
    assert saved.meta["published_url"] == "https://my.blogspot.com/2026/12/a.html"


def test_update_refuses_unpublished_and_reports_missing_image(make_app, monkeypatch):
    app = make_app()
    pub = FakeUpdater()
    app.publisher_factory = lambda: pub
    _with_image(app, monkeypatch, status="draft")
    with pytest.raises(ValueError, match="올라간 글이 아닙니다"):
        pipeline.update_published(app, ["m0001"])
    _with_image(app, monkeypatch, image=False)
    (app.cfg.root / "assets" / "posts" / "m0001" / "01.png").unlink(missing_ok=True)
    assert pipeline.update_published(app, ["m0001"]) == []
    assert pub.updated == [] and any("수정 실패" in line and "그림 파일이 없습니다" in line for line in app.log)


def test_publish_with_missing_image_is_skipped(make_app, monkeypatch):
    app = make_app()
    pub = FakeUpdater()
    app.publisher_factory = lambda: pub
    d = _with_image(app, monkeypatch, status="approved", image=False)
    assert pipeline.publish_approved(app) == []
    assert pub.published == [] and Draft.load(d.path).status == "approved"


def test_recheck_writes_image_and_careful_board_checks(make_app, monkeypatch):
    app = make_app()
    d = _with_image(app, monkeypatch, status="draft", image=False)
    pipeline.recheck(app, "m0001")
    checks = Draft.load(d.path).meta["checks"]
    assert any(c.startswith("[오류]") and "그림 파일이 없습니다" in c for c in checks)
    assert any("정부지원·세금" in c for c in checks)


def test_blogger_update_uses_patch_and_keeps_address():
    seen = []

    def handler(req):
        if "oauth2" in str(req.url):
            return httpx2.Response(200, json={"access_token": "AT"})
        if req.url.path.endswith("/byurl"):
            return httpx2.Response(200, json={"id": "7"})
        if req.method == "GET":
            # 블로거에 지금 달린 라벨: 옛 게시판 라벨 + 운영자가 직접 단 '자료실'
            return httpx2.Response(200, json={"labels": ["IT·전자기기", "자료실"]})
        seen.append((req.method, req.url.path, json.loads(req.content)))
        return httpx2.Response(200, json={"id": "999", "url": "https://my.blogspot.com/2026/12/x.html"})

    pub = BloggerPublisher(BloggerConfig(blog_url="https://my.blogspot.com"), "cid", "secret", "rtok",
                           transport=httpx2.MockTransport(handler), boards=["생활비 절약", "IT·전자기기"])
    d = Draft(meta={"id": "m1", "title": "새 제목", "category": "생활비 절약"}, body="", path=None)
    out = pub.update("999", d, "<p>본문</p>")
    # 게시판 라벨은 새 게시판으로 바꾸고, 직접 단 '자료실' 라벨은 남긴다
    assert seen == [("PATCH", "/blogger/v3/blogs/7/posts/999",
                     {"title": "새 제목", "content": "<p>본문</p>", "labels": ["생활비 절약", "자료실"]})]
    seen.clear()
    pub.update("999", d, '<p><img src="https://cdn.x/a.jpg?x=1&amp;y=2" alt=""></p><img src="https://cdn.x/b.png">')
    assert seen[0][2]["images"] == [{"url": "https://cdn.x/a.jpg?x=1&y=2"}]
    assert out == {"url": "https://my.blogspot.com/2026/12/x.html", "remote_id": "999"}


def test_blockquote_becomes_plain_box():
    out = to_html("> **요약**\n>\n> - 하나\n", [])
    assert "<blockquote" not in out and out.startswith("<div style=") and "<li>하나</li>" in out


def test_affiliate_banner_is_allowed_and_kept(make_app):
    from autoblog.config import AffiliateLink

    app = make_app()
    app.cfg.affiliate.links = [AffiliateLink(name="멀티탭", url="https://link.coupang.com/a/x1",
                                             extra_urls=["https://link.coupang.com/a/x2", "https://img.coupangcdn.com/b.jpg"])]
    body = long_body('\n\n<div style="text-align:center"><a href="https://link.coupang.com/a/x2" target="_blank" '
                     'referrerpolicy="unsafe-url"><img src="https://img.coupangcdn.com/b.jpg" alt="멀티탭" width="120" '
                     'height="240"></a></div>\n\n[상품](https://link.coupang.com/a/x1)')
    d = Draft(meta={"id": "m0009", "status": "draft", "title": "멀티탭 고르는 법 정리", "category": "IT·전자기기",
                    "meta_description": "설명" * 30, "sources": ["https://www.kepco.co.kr/notice/123"]},
              body=body, path=app.cfg.drafts_dir / "m0009-x.md")
    d.save()
    checks = pipeline.recheck(app, "m0009").meta["checks"]
    assert not any(c.startswith("[오류]") for c in checks), checks
    md_body, html = pipeline.render_draft(app, Draft.load(d.path))
    assert md_body.startswith("> 이 포스팅은 쿠팡 파트너스")
    banner = html[html.index('<a href="https://link.coupang.com/a/x2"'):]
    banner = banner[:banner.index("</a>")]
    assert banner.count("target=") == 1 and 'rel="sponsored nofollow noopener"' in banner
    assert 'referrerpolicy="unsafe-url"' in banner
    assert 'src="https://img.coupangcdn.com/b.jpg"' in banner and 'width="120" height="240"' in banner


def test_blogger_location_is_added_to_posts_and_can_be_set_alone():
    seen = []

    def handler(req):
        if "oauth2" in str(req.url):
            return httpx2.Response(200, json={"access_token": "AT"})
        if req.url.path.endswith("/byurl"):
            return httpx2.Response(200, json={"id": "7"})
        if req.method == "GET":
            return httpx2.Response(200, json={"labels": []})
        seen.append((req.method, json.loads(req.content)))
        return httpx2.Response(200, json={"id": "9", "url": "u", "location": {"name": "대한민국 서울특별시"}})

    cfg = BloggerConfig(blog_url="https://my.blogspot.com", location="대한민국 서울특별시",
                        location_lat=37.5665, location_lng=126.978)
    pub = BloggerPublisher(cfg, "cid", "secret", "rtok", transport=httpx2.MockTransport(handler))
    seoul = {"name": "대한민국 서울특별시", "lat": 37.5665, "lng": 126.978}
    assert pub.set_location("9") == {"url": "u", "location": "대한민국 서울특별시"}
    assert seen[-1] == ("PATCH", {"location": seoul})
    pub.update("9", Draft(meta={"id": "m1", "title": "t", "category": "생활비 절약"}, body="", path=None), "<p>b</p>")
    assert seen[-1][1]["location"] == seoul
