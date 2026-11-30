"""마크다운 본문을 블로그에 올릴 HTML 로 바꾼다."""

from __future__ import annotations

import html
import re

import markdown as md

from .quality import extract_urls, normalize_url


def uses_affiliate(body: str, affiliate_urls: list[str]) -> bool:
    wanted = {normalize_url(u) for u in affiliate_urls}
    return any(normalize_url(u) in wanted for u in extract_urls(body))


def ensure_disclosure(body: str, disclosure: str, affiliate_urls: list[str]) -> str:
    """제휴 링크가 있으면 본문 맨 위에 고지문을 붙인다 (이미 있으면 그대로)."""
    disclosure = disclosure.strip()
    if not disclosure or disclosure in body or not uses_affiliate(body, affiliate_urls):
        return body
    return f"> {disclosure}\n\n{body.lstrip()}"


_A_TAG = re.compile(r'<a href="([^"]+)"([^>]*)>')


def to_html(body: str, affiliate_urls: list[str], site_url: str = "") -> str:
    out = md.markdown(body, extensions=["extra", "sane_lists"], output_format="html")
    affiliates = {normalize_url(u) for u in affiliate_urls}
    own = normalize_url(site_url) if site_url else ""

    def fix(m: re.Match) -> str:
        href, rest = m.group(1), m.group(2)
        n = normalize_url(html.unescape(href))
        if own and n.startswith(own):
            return m.group(0)
        if n in affiliates:
            # 검색엔진 지침: 대가를 받는 링크는 rel="sponsored" 로 표시한다
            rel = "sponsored nofollow noopener"
        else:
            rel = "noopener"
        return f'<a href="{href}"{rest} target="_blank" rel="{rel}">'

    return _A_TAG.sub(fix, out)


def standalone_page(title: str, meta_description: str, body_html: str, tags: list[str], category: str = "") -> str:
    """네이버·티스토리 편집기에 붙여넣기 좋게 만든 단독 HTML 페이지."""
    t = html.escape(title)
    d = html.escape(meta_description)
    tag_line = " ".join(f"#{html.escape(x)}" for x in tags)
    return f"""<!doctype html>
<html lang="ko">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="description" content="{d}">
<title>{t}</title>
<style>
  body {{ max-width: 760px; margin: 40px auto; padding: 0 16px; line-height: 1.8;
         font-family: -apple-system, "Apple SD Gothic Neo", "Malgun Gothic", sans-serif; color: #222; }}
  blockquote {{ margin: 0 0 24px; padding: 12px 16px; background: #f5f5f5; border-left: 4px solid #999; }}
  table {{ border-collapse: collapse; width: 100%; }}
  th, td {{ border: 1px solid #ddd; padding: 8px; }}
  .meta {{ color: #666; font-size: 14px; }}
</style>
</head>
<body>
<!-- 아래 '본문 시작'부터 '본문 끝'까지 브라우저에서 드래그해 복사한 뒤 블로그 편집기에 붙여넣으세요. -->
<h1>{t}</h1>
<p class="meta">게시판: {html.escape(category)}<br>요약: {d}<br>태그: {tag_line}</p>
<hr>
<!-- 본문 시작 -->
{body_html}
<!-- 본문 끝 -->
</body>
</html>
"""
