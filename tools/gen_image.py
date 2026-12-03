"""OpenAI 그림 API로 글에 넣을 일러스트를 만든다.

    python tools/gen_image.py OUT.jpg "그림 설명" [--size 1536x1024] [--quality medium] [--model gpt-image-2]

- 키는 코드나 저장소에 두지 않는다. 작업 환경의 네트워크 비밀값으로 저장되어 있고, 프록시가 요청에 넣어 준다.
  (로컬에서 직접 쓸 때만 OPENAI_API_KEY 환경변수를 읽는다)
- 그림 속 한글은 자주 틀리므로 글자는 넣지 않게 지시하고, 제목 같은 글자는 render_cards.js 로 위에 얹는다.
- 실존 인물·브랜드 로고·특정 작품 흉내는 쓰지 않는다.
- 어떤 설명으로 만들었는지 같은 폴더의 prompts.txt 에 남긴다(출처 기록).
"""

from __future__ import annotations

import argparse
import base64
import datetime as dt
import json
import os
import sys
import urllib.request
from pathlib import Path

NO_TEXT = (
    " Absolutely no text, letters, numbers, logos, watermarks or signage anywhere in the image."
    " No real people's likeness, no brand names."
)


def generate(prompt: str, *, model: str, size: str, quality: str, fmt: str) -> bytes:
    body = {
        "model": model,
        "prompt": prompt + NO_TEXT,
        "size": size,
        "quality": quality,
        "n": 1,
        "output_format": fmt,
    }
    key = os.environ.get("OPENAI_API_KEY") or "proxy-injected"
    req = urllib.request.Request(
        "https://api.openai.com/v1/images/generations",
        data=json.dumps(body).encode(),
        headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(req, timeout=300) as r:
            data = json.load(r)
    except urllib.error.HTTPError as e:
        raise SystemExit(f"그림 생성 실패 ({e.code}): {e.read().decode(errors='replace')[:400]}")
    usage = data.get("usage")
    if usage:
        print("usage:", json.dumps(usage))
    return base64.b64decode(data["data"][0]["b64_json"])


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("out")
    ap.add_argument("prompt")
    ap.add_argument("--size", default="1536x1024")
    ap.add_argument("--quality", default="medium")
    ap.add_argument("--model", default="gpt-image-2")
    a = ap.parse_args()
    out = Path(a.out)
    fmt = {".jpg": "jpeg", ".jpeg": "jpeg", ".png": "png", ".webp": "webp"}[out.suffix.lower()]
    img = generate(a.prompt, model=a.model, size=a.size, quality=a.quality, fmt=fmt)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_bytes(img)
    with open(out.parent / "prompts.txt", "a", encoding="utf-8") as f:
        f.write(f"[{dt.date.today()}] {out.name} ({a.model}, {a.size}, {a.quality}, OpenAI 생성)\n{a.prompt}\n\n")
    print(out, len(img), "bytes")


if __name__ == "__main__":
    sys.exit(main())
