"""exports/ 폴더에 HTML 파일로 저장한다. 네이버 블로그·티스토리처럼 자동 발행 API를
쓰기 어려운 곳은 이 파일을 브라우저로 열어 본문을 복사해 붙여넣는다."""

from __future__ import annotations

from pathlib import Path

from ..render import standalone_page
from ..store import Draft


class HtmlExportPublisher:
    name = "html"

    def __init__(self, out_dir: Path):
        self.out_dir = out_dir

    def publish(self, draft: Draft, body_html: str) -> dict:
        self.out_dir.mkdir(parents=True, exist_ok=True)
        path = self.out_dir / f"{draft.path.stem}.html"
        page = standalone_page(
            draft.title,
            str(draft.meta.get("meta_description", "")),
            body_html,
            list(draft.meta.get("tags") or []),
            str(draft.meta.get("category") or ""),
        )
        path.write_text(page, encoding="utf-8")
        return {"url": str(path), "remote_id": None}

    def update(self, remote_id: str, draft: Draft, body_html: str) -> dict:
        return self.publish(draft, body_html)  # 파일을 새로 써서 다시 붙여넣는다

    def upsert_page(self, title: str, content_html: str, page_id: str | None = None, slug: str = "") -> dict:
        # 붙여넣기용 파일만 만든다 (네이버는 스크립트를 지워서 계산기는 동작하지 않고, 표는 그대로 보입니다)
        return {"url": "", "remote_id": None}

    def unpublish(self, remote_id: str) -> None:
        return None  # HTML 내보내기는 직접 붙여넣은 글이라 블로그에서 직접 지워야 한다

    def check(self) -> str:
        return f"HTML 내보내기: {self.out_dir} 폴더에 저장합니다 (연결 필요 없음)"
