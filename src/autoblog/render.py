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
_IMG_TAG = re.compile(r"<img\b([^>]*?)\s*/?>")
_ATTR = re.compile(r'(\w+)="([^"]*)"')
IMG_STYLE = "display:block;max-width:100%;height:auto;margin:24px auto;border-radius:12px"
# 블로거 테마는 인용문(blockquote)을 기울임·큰따옴표로 꾸며서 요약·안내 상자로 쓰기 어색하다 → 일반 상자로 바꾼다
BOX_OPEN = ('<div style="background:#f4f7fb;border-left:4px solid #1659b8;border-radius:8px;'
            'padding:14px 18px;margin:20px 0;font-style:normal">')


# 블로거 테마에는 표 꾸밈이 없어 칸 구분이 안 보이고 휴대폰에서 글자가 뒤엉킨다 → 표에 직접 스타일을 붙인다
TABLE_WRAP = '<div style="overflow-x:auto;-webkit-overflow-scrolling:touch;margin:20px 0">'
TABLE_STYLE = "width:100%;border-collapse:collapse;font-size:14px;line-height:1.5;word-break:keep-all"
TH_STYLE = ("background:#f2f5f9;color:#191c22;font-weight:700;text-align:left;padding:8px 10px;"
            "border:1px solid #dde3ec;border-bottom:2px solid #c3cddb")
TD_STYLE = "padding:8px 10px;border:1px solid #e3e7ee;text-align:left;vertical-align:top"


def _fix_tables(out: str) -> str:
    out = re.sub(r"<table>", f'{TABLE_WRAP}<table style="{TABLE_STYLE}">', out).replace("</table>", "</table></div>")
    # 짧은 칸(금액·이름)은 줄바꿈하지 않아야 "약 10만 / 원"처럼 끊기지 않는다. 긴 칸만 줄바꿈한다.
    def cell(tag: str, style: str, limit: int):
        def fix(m: re.Match) -> str:
            text = html.unescape(re.sub(r"<[^>]+>", "", m.group(2)))
            nowrap = ";white-space:nowrap" if len(text.strip()) <= limit else ""
            return f'<{tag} style="{style}{nowrap}">{m.group(2)}</{tag}>'
        return fix

    out = re.sub(r"<th(?:\s[^>]*)?>(?P<c>)(.*?)</th>", cell("th", TH_STYLE, 8), out, flags=re.S)
    out = re.sub(r"<td(?:\s[^>]*)?>(?P<c>)(.*?)</td>", cell("td", TD_STYLE, 12), out, flags=re.S)
    return out


def _fix_images(out: str, image_resolver) -> str:
    """그림에 주소(상대 경로 → CDN)·크기·지연 로딩·반응형 스타일을 붙인다."""
    first = True

    def fix(m: re.Match) -> str:
        nonlocal first
        attrs = dict(_ATTR.findall(m.group(1)))
        src = html.unescape(attrs.get("src", ""))
        size = None
        if image_resolver is not None:
            src, size = image_resolver(src)
        parts = [f'src="{html.escape(src, quote=True)}"', f'alt="{attrs.get("alt", "")}"']
        if size:
            parts.append(f'width="{size[0]}" height="{size[1]}"')
        elif attrs.get("width") and attrs.get("height"):
            parts.append(f'width="{attrs["width"]}" height="{attrs["height"]}"')
        if not first:
            parts.append('loading="lazy"')  # 첫 그림(표지)은 바로, 나머지는 스크롤할 때 불러온다
        first = False
        parts.append('decoding="async"')
        parts.append(f'style="{IMG_STYLE}"')
        return "<img " + " ".join(parts) + ">"

    return _IMG_TAG.sub(fix, out)


def to_html(body: str, affiliate_urls: list[str], site_url: str = "", image_resolver=None) -> str:
    """image_resolver(src) -> (주소, (가로, 세로) | None): 초안 속 그림 경로를 블로그용 주소로 바꾼다."""
    out = md.markdown(body, extensions=["extra", "sane_lists"], output_format="html")
    out = _fix_images(out, image_resolver)
    out = _fix_tables(out)
    out = re.sub(r"<blockquote>\s*", BOX_OPEN, out).replace("</blockquote>", "</div>")
    affiliates = {normalize_url(u) for u in affiliate_urls}
    own = normalize_url(site_url) if site_url else ""

    def fix(m: re.Match) -> str:
        href, rest = m.group(1), re.sub(r'\s+(target|rel)="[^"]*"', "", m.group(2))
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
