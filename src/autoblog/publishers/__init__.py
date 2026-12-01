"""발행 대상. publish(draft, html) 는 {"url": ..., "remote_id": ...} 를 돌려준다."""

from __future__ import annotations

from typing import Protocol

from ..store import Draft


class PublishError(RuntimeError):
    pass


class Publisher(Protocol):
    name: str

    def publish(self, draft: Draft, body_html: str) -> dict: ...

    def update(self, remote_id: str, draft: Draft, body_html: str) -> dict: ...

    def check(self) -> str: ...

    def upsert_page(self, title: str, content_html: str, page_id: str | None = None, slug: str = "") -> dict: ...
