import json
from pathlib import Path

import pytest
import yaml

from autoblog.config import load_config
from autoblog.llm import LLMResult
from autoblog.pipeline import App
from autoblog.publishers.html_export import HtmlExportPublisher

SOURCE = "https://www.kepco.co.kr/notice/123"
AFF = "https://link.coupang.com/a/abc123"


def long_body(extra: str = "") -> str:
    para = "전기요금은 사용량 구간에 따라 단가가 달라지므로 구간을 넘지 않게 관리하는 것이 핵심입니다. " * 14
    sections = "\n\n".join(f"## 소제목 {i}\n\n{para}" for i in range(1, 6))
    return f"요약: 대기전력만 줄여도 아낄 수 있습니다.\n\n{sections}\n\n근거: [한전 공지]({SOURCE}){extra}\n\n## 자주 묻는 질문\n\n질문과 답.\n\n## 마무리\n\n끝."


class FakeLLM:
    """실제 API 대신 정해진 응답을 돌려준다."""

    def __init__(self, article_overrides=None):
        self.calls = []
        self.article_overrides = article_overrides or {}

    def generate(self, *, system, prompt, schema=None, web_search=False, max_tokens=32000):
        self.calls.append({"prompt": prompt, "schema": schema, "web_search": web_search})
        if web_search:
            return LLMResult(text="- 누진 구간 정보 (출처: kepco)", sources=[{"url": SOURCE, "title": "한전"}], usd=0.05)
        if schema and "topics" in schema["properties"]:
            topics = [
                {"keyword": "원룸 전기요금", "title": "원룸 전기요금 한 달 평균과 줄이는 법", "intent": "방법형", "angle": "실제 고지서 기준"},
                {"keyword": "대기전력 차단", "title": "대기전력 차단으로 아끼는 전기요금 계산", "intent": "정보형", "angle": "가전별 대기전력"},
                {"keyword": "원룸 전기요금", "title": "원룸 전기요금 한달 평균과 줄이는 법!", "intent": "방법형", "angle": "중복"},
            ]
            return LLMResult(text=json.dumps({"topics": topics}, ensure_ascii=False), usd=0.02)
        art = {
            "title": "원룸 전기요금 한 달 평균과 줄이는 법",
            "slug": "Studio Electric Bill!!",
            "meta_description": "원룸 전기요금이 왜 많이 나오는지, 누진 구간과 대기전력을 기준으로 한 달 요금을 줄이는 방법을 정리했습니다. 바로 따라 할 수 있습니다.",
            "tags": ["#전기요금", "원룸", "절약"],
            "body_markdown": long_body(),
            "fact_check": [],
        }
        art.update(self.article_overrides)
        return LLMResult(text=json.dumps(art, ensure_ascii=False), usd=0.2, model="claude-opus-5-5")


@pytest.fixture
def project(tmp_path: Path):
    cfg_src = Path(__file__).resolve().parents[1] / "config.yaml"
    raw = yaml.safe_load(cfg_src.read_text(encoding="utf-8"))
    raw["affiliate"]["links"] = [{"name": "멀티탭", "url": AFF, "keywords": ["전기요금"], "note": ""}]
    (tmp_path / "config.yaml").write_text(yaml.safe_dump(raw, allow_unicode=True), encoding="utf-8")
    return tmp_path


@pytest.fixture
def make_app(project):
    def make(llm=None):
        cfg = load_config(project / "config.yaml")
        return App(cfg=cfg, llm=llm or FakeLLM(), publisher_factory=lambda: HtmlExportPublisher(cfg.exports_dir))

    return make
