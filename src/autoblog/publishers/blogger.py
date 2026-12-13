"""구글 블로거(Blogger) API v3 로 글을 올린다.

비밀번호 대신 구글이 발급하는 3가지 값을 쓴다 (README 의 '블로거 연결하기' 참고).
  BLOGGER_CLIENT_ID, BLOGGER_CLIENT_SECRET : 구글 클라우드에서 만든 OAuth 클라이언트
  BLOGGER_REFRESH_TOKEN                    : 내 블로그에 글쓰기를 허용하고 받은 키
"""

from __future__ import annotations

import html
import re

import httpx2

from ..config import BloggerConfig
from ..store import Draft
from . import PublishError

TOKEN_URL = "https://oauth2.googleapis.com/token"
API = "https://www.googleapis.com/blogger/v3"
LABELS_MAX_CHARS = 200  # 블로거는 한 글의 라벨 전체 길이를 제한한다
_FIRST_IMG = re.compile(r'<img\b[^>]*?\bsrc="([^"]+)"')


def _cover(body_html: str) -> list[dict]:
    """본문 첫 그림을 글의 대표 이미지(목록 썸네일)로 지정한다."""
    m = _FIRST_IMG.search(body_html)
    return [{"url": html.unescape(m.group(1))}] if m else []


class BloggerPublisher:
    name = "blogger"

    def __init__(
        self,
        cfg: BloggerConfig,
        client_id: str,
        client_secret: str,
        refresh_token: str,
        transport: httpx2.BaseTransport | None = None,
        boards: list[str] | None = None,
    ):
        # 게시판 이름들: 글을 고칠 때 게시판 라벨만 바꾸고, 운영자가 블로거에서 직접 단 라벨(예: 자료실)은 남긴다
        self.boards = set(boards or [])
        if not cfg.blog_url or "○○" in cfg.blog_url or not cfg.blog_url.startswith("http"):
            raise PublishError("config.yaml 의 publish.blogger.blog_url 에 내 블로그 주소를 적어 주세요.")
        missing = [
            n
            for n, v in (
                ("BLOGGER_CLIENT_ID", client_id),
                ("BLOGGER_CLIENT_SECRET", client_secret),
                ("BLOGGER_REFRESH_TOKEN", refresh_token),
            )
            if not v
        ]
        if missing:
            raise PublishError(f"블로거 연결 키가 없습니다: {', '.join(missing)} (.env 또는 GitHub Secrets)")
        self.cfg = cfg
        self._creds = (client_id, client_secret, refresh_token)
        self.http = httpx2.Client(timeout=30.0, transport=transport)
        self._token: str | None = None
        self._blog: dict | None = None

    # ── 인증 ──

    def _access_token(self) -> str:
        if self._token:
            return self._token
        client_id, client_secret, refresh_token = self._creds
        r = self.http.post(
            TOKEN_URL,
            data={
                "client_id": client_id,
                "client_secret": client_secret,
                "refresh_token": refresh_token,
                "grant_type": "refresh_token",
            },
        )
        if r.status_code >= 400:
            err = (r.json() if r.headers.get("content-type", "").startswith("application/json") else {}).get("error")
            if err == "invalid_grant":
                raise PublishError(
                    "블로거 연결이 만료됐습니다. 구글 클라우드의 앱 상태가 '테스트'면 7일마다 만료되니 "
                    "'프로덕션'으로 게시한 뒤 BLOGGER_REFRESH_TOKEN 을 다시 발급하세요. "
                    "(구글 비밀번호를 바꿔도 만료됩니다)"
                )
            if err == "invalid_client":
                raise PublishError("BLOGGER_CLIENT_ID / BLOGGER_CLIENT_SECRET 이 올바르지 않습니다.")
            raise PublishError(f"구글 인증 실패 ({r.status_code}): {r.text[:200]}")
        self._token = r.json()["access_token"]
        return self._token

    def _api(self, method: str, path: str, **kw) -> dict:
        r = self.http.request(
            method, API + path, headers={"Authorization": f"Bearer {self._access_token()}"}, **kw
        )
        if r.status_code == 403:
            raise PublishError(
                "블로거 API 접근이 거부됐습니다. 구글 클라우드에서 'Blogger API v3' 를 사용 설정했는지, "
                "키를 발급한 구글 계정이 이 블로그의 관리자인지 확인하세요."
            )
        if r.status_code == 404:
            raise PublishError(f"블로그를 찾지 못했습니다. publish.blogger.blog_url 을 확인하세요: {self.cfg.blog_url}")
        if r.status_code >= 400:
            raise PublishError(f"블로거 API 오류 ({r.status_code}): {r.text[:300]}")
        return r.json()

    def blog(self) -> dict:
        if self._blog is None:
            self._blog = self._api("GET", "/blogs/byurl", params={"url": self.cfg.blog_url})
        return self._blog

    # ── 발행 ──

    @staticmethod
    def labels_for(draft: Draft) -> list[str]:
        """게시판(라벨)만 붙인다. 태그까지 라벨로 넣으면 게시판 메뉴가 어지러워진다."""
        category = str(draft.meta.get("category") or "").strip()
        return [category[:LABELS_MAX_CHARS]] if category else []

    def location(self) -> dict:
        """config 의 위치(예: 서울). 비어 있으면 넣지 않는다 (블로거 편집 화면 지도에 엉뚱한 곳이 찍히는 것 방지)."""
        if not self.cfg.location:
            return {}
        return {"location": {"name": self.cfg.location, "lat": self.cfg.location_lat, "lng": self.cfg.location_lng}}

    def set_location(self, remote_id: str) -> dict:
        """올린 글의 위치만 바꾼다 (본문·제목·라벨은 그대로)."""
        if not self.location():
            raise PublishError("config.yaml 의 publish.blogger.location 이 비어 있습니다.")
        blog_id = self.blog()["id"]
        post = self._api("PATCH", f"/blogs/{blog_id}/posts/{remote_id}", json=self.location())
        return {"url": post.get("url", ""), "location": (post.get("location") or {}).get("name", "")}

    def publish(self, draft: Draft, body_html: str) -> dict:
        blog_id = self.blog()["id"]
        body = {
            "kind": "blogger#post",
            "title": draft.title,
            "content": body_html,
            "labels": self.labels_for(draft),
        } | self.location()
        if _cover(body_html):
            body["images"] = _cover(body_html)
        is_draft = self.cfg.status == "draft"
        slug = str(draft.meta.get("slug") or "").strip()
        first = dict(body, title=slug.replace("-", " ")) if slug and not is_draft else body
        post = self._api(
            "POST",
            f"/blogs/{blog_id}/posts/",
            params={"isDraft": "true" if is_draft else "false"},
            json=first,
        )
        if first is not body:
            # 블로거는 처음 게시할 때의 제목으로 주소를 정한다: 영어 slug 로 주소를 정한 뒤 한글 제목으로 바꾼다
            post = self._api("PUT", f"/blogs/{blog_id}/posts/{post['id']}", json=dict(body, id=post["id"]))
        url = post.get("url") or f"https://www.blogger.com/blog/post/edit/{blog_id}/{post.get('id')}"
        return {"url": url, "remote_id": post.get("id")}

    def update(self, remote_id: str, draft: Draft, body_html: str) -> dict:
        """올린 글의 제목·본문·게시판만 고친다 (PATCH: 주소·게시 날짜·댓글, 직접 단 라벨은 그대로)."""
        blog_id = self.blog()["id"]
        labels = self.labels_for(draft)
        current = self._api("GET", f"/blogs/{blog_id}/posts/{remote_id}", params={"fields": "labels"})
        labels += [x for x in current.get("labels", []) if x not in labels and x not in self.boards]
        post = self._api(
            "PATCH",
            f"/blogs/{blog_id}/posts/{remote_id}",
            json={"title": draft.title, "content": body_html, "labels": labels}
            | self.location()
            | ({"images": _cover(body_html)} if _cover(body_html) else {}),
        )
        return {"url": post.get("url", ""), "remote_id": post.get("id", remote_id)}

    def upsert_page(self, title: str, content_html: str, page_id: str | None = None, slug: str = "") -> dict:
        """고정 페이지(계산기 등)를 만들거나 고친다.

        블로거는 처음 게시할 때의 제목으로 주소를 정한다. 한글 제목이면 '/p/blog-page_12.html' 처럼
        뜻 없는 주소가 되므로, 새 페이지는 영어 제목(slug)으로 먼저 만들어 주소를 정한 뒤 한글 제목으로 바꾼다.
        """
        blog_id = self.blog()["id"]
        body = {"kind": "blogger#page", "title": title, "content": content_html}
        if page_id:
            page = self._api("PUT", f"/blogs/{blog_id}/pages/{page_id}", json=body)
        elif slug:
            # 같은 주소의 페이지가 이미 있으면(관리 화면에서 직접 만든 것 포함) 새로 만들지 않는다.
            # 그대로 만들면 블로거가 '/p/slug_0123.html' 처럼 다른 주소로 중복 페이지를 만든다.
            taken = self._page_at(blog_id, slug)
            if taken:
                raise PublishError(
                    f"블로그에 이미 같은 주소의 페이지가 있어 새로 만들지 않았습니다: {taken.get('url')} "
                    f"(id {taken.get('id')}, 제목 '{taken.get('title')}'). 그 페이지를 고치려면 data/pages.json 의 "
                    f"'{slug}' 항목에 이 id 와 주소를 적은 뒤 다시 실행하세요."
                )
            first = dict(body, title=slug.replace("-", " "))
            page = self._api("POST", f"/blogs/{blog_id}/pages", params={"isDraft": "false"}, json=first)
            if f"/p/{slug}_" in page.get("url", ""):
                # 목록에서 못 본 같은 주소 페이지가 있었다는 뜻 → 방금 만든 중복을 바로 내린다
                self._api("POST", f"/blogs/{blog_id}/pages/{page['id']}/revert")
                raise PublishError(
                    f"'/p/{slug}.html' 주소가 이미 쓰이고 있어 블로거가 다른 주소({page.get('url')})를 줬습니다. "
                    "중복을 막으려고 방금 만든 페이지는 초안으로 되돌렸습니다."
                )
            page = self._api("PUT", f"/blogs/{blog_id}/pages/{page['id']}", json=dict(body, id=page["id"]))
        else:
            page = self._api("POST", f"/blogs/{blog_id}/pages", params={"isDraft": "false"}, json=body)
        return {"url": page.get("url", ""), "remote_id": page.get("id")}

    def _page_at(self, blog_id: str, slug: str) -> dict | None:
        """'/p/{slug}.html' 주소를 쓰는 페이지(게시·초안 모두)가 있으면 돌려준다."""
        data = self._api(
            "GET", f"/blogs/{blog_id}/pages", params=[("status", "live"), ("status", "draft"), ("fetchBodies", "false")]
        )
        for page in data.get("items") or []:
            if (page.get("url") or "").endswith(f"/p/{slug}.html"):
                return page
        return None

    def unpublish(self, remote_id: str) -> None:
        """올린 글을 블로그에서 내린다 (블로거 '초안'으로 되돌림. 블로거 관리 화면에서 다시 게시할 수 있다)."""
        blog_id = self.blog()["id"]
        self._api("POST", f"/blogs/{blog_id}/posts/{remote_id}/revert")

    def unpublish_page(self, remote_id: str) -> None:
        """고정 페이지를 블로그에서 내린다 (초안으로 되돌림. 블로거 관리 화면 '페이지'에서 다시 게시할 수 있다)."""
        blog_id = self.blog()["id"]
        self._api("POST", f"/blogs/{blog_id}/pages/{remote_id}/revert")

    def check(self) -> str:
        b = self.blog()
        posts = (b.get("posts") or {}).get("totalItems", 0)
        return f"연결 성공: '{b.get('name', '')}' ({b.get('url', '')}, 글 {posts}개)"

    def stats(self) -> str:
        """블로그 전체 조회수 (최근 7일·30일·전체). 읽기만 한다. 글별 조회수는 블로거 API 가 주지 않는다."""
        blog_id = self.blog()["id"]
        data = self._api(
            "GET", f"/blogs/{blog_id}/pageviews", params=[("range", "7DAYS"), ("range", "30DAYS"), ("range", "all")]
        )
        names = {"SEVEN_DAYS": "최근 7일", "THIRTY_DAYS": "최근 30일", "ALL_TIME": "전체"}
        parts = [f"{names.get(c.get('timeRange'), c.get('timeRange'))} {int(c.get('count', 0)):,}회" for c in data.get("counts") or []]
        return "조회수: " + (", ".join(parts) if parts else "자료 없음")
