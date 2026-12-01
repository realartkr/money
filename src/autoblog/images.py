"""글 속 그림.

초안 마크다운에는 저장소 안 그림을 상대 경로로 적는다 (GitHub 에서 초안을 열면 그림이 바로 보인다).

    ![미청구 퇴직연금 1,710억 원](../assets/posts/m0004/01-cover.jpg)

블로그에 올릴 때는 그 파일이 들어 있는 커밋으로 고정한 CDN 주소(jsDelivr)로 바꾼다.
커밋으로 고정하므로 나중에 같은 이름의 파일을 고쳐도 이미 올린 글의 그림이 바뀌지 않는다.
"""

from __future__ import annotations

import os
import re
import struct
import subprocess
from pathlib import Path

_MD_IMG = re.compile(r"!\[([^\]]*)\]\(\s*<?([^)\s>]+)>?(?:\s+\"[^\"]*\")?\s*\)")


def is_remote(src: str) -> bool:
    return bool(re.match(r"^(https?:)?//", src))


def markdown_images(body: str) -> list[tuple[str, str]]:
    """본문 마크다운의 그림 [(설명, 경로)]."""
    return [(alt, src) for alt, src in _MD_IMG.findall(body)]


def image_size(path: Path) -> tuple[int, int] | None:
    """PNG·JPEG 의 가로·세로 픽셀 (다른 형식이면 None)."""
    try:
        with open(path, "rb") as f:
            head = f.read(26)
            if head[:8] == b"\x89PNG\r\n\x1a\n":
                w, h = struct.unpack(">II", head[16:24])
                return w, h
            if head[:2] != b"\xff\xd8":
                return None
            f.seek(2)
            while True:
                marker = f.read(2)
                if len(marker) < 2 or marker[0] != 0xFF:
                    return None
                if marker[1] in (0xD8, 0x01) or 0xD0 <= marker[1] <= 0xD7:
                    continue
                (length,) = struct.unpack(">H", f.read(2))
                if 0xC0 <= marker[1] <= 0xCF and marker[1] not in (0xC4, 0xC8, 0xCC):
                    h, w = struct.unpack(">xHH", f.read(5))
                    return w, h
                f.seek(length - 2, 1)
    except (OSError, struct.error):
        return None


def local_path(src: str, base_dir: Path) -> Path:
    return (base_dir / src).resolve()


def image_issues(body: str, base_dir: Path, root: Path) -> list[str]:
    """그림 파일이 실제로 있는지, 설명(alt)이 있는지 확인한다. ("[오류]"/"[주의]" 문장 목록)"""
    issues: list[str] = []
    for alt, src in markdown_images(body):
        if not alt.strip():
            issues.append(f"[주의] 그림 설명(alt)이 비었습니다: {src}")
        if is_remote(src):
            continue
        p = local_path(src, base_dir)
        if not p.is_file():
            issues.append(f"[오류] 그림 파일이 없습니다: {src}")
        elif root.resolve() not in p.parents:
            issues.append(f"[오류] 저장소 밖의 그림입니다: {src}")
        elif image_size(p) is None:
            issues.append(f"[오류] PNG·JPEG 그림만 쓸 수 있습니다: {src}")
    return issues


class ImageResolver:
    """초안 속 상대 경로 그림 → 블로그에 넣을 주소와 크기."""

    def __init__(self, root: Path, base_dir: Path, url_template: str):
        self.root = root.resolve()
        self.base_dir = base_dir
        self.url_template = url_template

    def _commit(self, rel: str) -> str:
        try:
            out = subprocess.run(
                ["git", "log", "-1", "--format=%H", "--", rel],
                cwd=self.root, capture_output=True, text=True, timeout=30,
            ).stdout.strip()
        except (OSError, subprocess.SubprocessError):
            out = ""
        sha = out or os.environ.get("GITHUB_SHA", "")
        if not sha:
            raise ValueError(f"그림이 아직 커밋되지 않았습니다 (커밋·푸시한 뒤 발행하세요): {rel}")
        return sha

    def __call__(self, src: str) -> tuple[str, tuple[int, int] | None]:
        if is_remote(src):
            return src, None
        p = local_path(src, self.base_dir)
        if not p.is_file():
            raise ValueError(f"그림 파일이 없습니다: {src}")
        rel = p.relative_to(self.root).as_posix()
        return self.url_template.format(sha=self._commit(rel), path=rel), image_size(p)
