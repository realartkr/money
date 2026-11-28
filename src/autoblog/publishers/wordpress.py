"""워드프레스 REST API 로 글을 올린다.

인증은 워드프레스 '애플리케이션 비밀번호'를 쓴다 (관리자 → 사용자 → 프로필 맨 아래).
일반 로그인 비밀번호는 쓰지 않는다.
"""

from __future__ import annotations

import httpx2

from ..config import WordPressConfig
from ..store import Draft
from . import PublishError


class WordPressPublisher:
    name = "wordpress"

    def __init__(
        self,
        cfg: WordPressConfig,
        username: str,
        app_password: str,
        transport: httpx2.BaseTransport | None = None,
    ):
        if not cfg.url or "example.com" in cfg.url:
            raise PublishError("config.yaml 의 publish.wordpress.url 에 내 워드프레스 주소를 적어 주세요.")
        if not username or not app_password:
            raise PublishError("WP_USERNAME / WP_APP_PASSWORD 환경변수가 필요합니다 (.env 또는 GitHub Secrets).")
        self.cfg = cfg
        self.http = httpx2.Client(
            base_url=cfg.url.rstrip("/") + "/wp-json/wp/v2",
            auth=(username, app_password.replace(" ", "")),
            timeout=30.0,
            transport=transport,
        )

    def _check(self, r: httpx2.Response, what: str) -> dict:
        if r.status_code in (401, 403):
            raise PublishError(f"워드프레스 인증 실패({r.status_code}). 사용자 이름과 애플리케이션 비밀번호를 확인하세요.")
        if r.status_code == 404:
            raise PublishError("워드프레스 REST API(/wp-json)를 찾지 못했습니다. 주소와 고유주소 설정을 확인하세요.")
        if r.status_code >= 400:
            raise PublishError(f"{what} 실패 ({r.status_code}): {r.text[:300]}")
        return r.json()

    def _tag_id(self, name: str) -> int:
        found = self._check(self.http.get("/tags", params={"search": name, "per_page": 100}), "태그 검색")
        for tag in found:
            if str(tag.get("name", "")).lower() == name.lower():
                return int(tag["id"])
        r = self.http.post("/tags", json={"name": name})
        if r.status_code == 400 and r.json().get("code") == "term_exists":
            return int(r.json()["data"]["term_id"])
        return int(self._check(r, "태그 생성")["id"])

    def publish(self, draft: Draft, body_html: str) -> dict:
        tags = [self._tag_id(t) for t in (draft.meta.get("tags") or []) if str(t).strip()]
        payload = {
            "title": draft.title,
            "content": body_html,
            "excerpt": str(draft.meta.get("meta_description", "")),
            "slug": str(draft.meta.get("slug", "")),
            "status": self.cfg.status,
            "tags": tags,
        }
        if self.cfg.category_ids:
            payload["categories"] = list(self.cfg.category_ids)
        post = self._check(self.http.post("/posts", json=payload), "글 발행")
        return {"url": post.get("link", ""), "remote_id": post.get("id")}
