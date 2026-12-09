"""블로그에 올린 고정 페이지(계산기·표) 목록: data/pages.json

다시 올릴 때 같은 페이지를 고치도록 페이지 id 를 기억하고,
새 글을 쓸 때 관련 계산기로 링크를 걸 수 있도록 주소를 알려 준다.
"""

from __future__ import annotations

import json
from pathlib import Path


class PageRegistry:
    def __init__(self, path: Path):
        self.path = path

    def load(self) -> dict[str, dict]:
        if not self.path.exists():
            return {}
        return json.loads(self.path.read_text(encoding="utf-8") or "{}")

    def save(self, pages: dict[str, dict]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps(pages, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    def published(self) -> list[dict]:
        """주소가 있는(실제로 올라간) 페이지들."""
        return [dict(slug=k, **v) for k, v in self.load().items() if v.get("url") and v.get("status") != "unpublished"]
