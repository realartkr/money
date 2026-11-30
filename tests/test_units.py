import json
from types import SimpleNamespace

import httpx2
import pytest

from autoblog.config import ConfigError, WordPressConfig, load_config
from autoblog.llm import ClaudeLLM, LLMError, estimate_usd
from autoblog.publishers import PublishError
from autoblog.publishers.wordpress import WordPressPublisher
from autoblog.quality import plain_length
from autoblog.store import BudgetExceeded, Draft, UsageLedger


def test_config_rejects_unknown_keys(project):
    p = project / "config.yaml"
    p.write_text(p.read_text(encoding="utf-8") + "\nsitee: {}\n", encoding="utf-8")
    with pytest.raises(ConfigError, match="sitee"):
        load_config(p)


def test_draft_roundtrip_keeps_korean(tmp_path):
    d = Draft(meta={"id": "t0001", "status": "draft", "title": "제목: 콜론 포함"}, body="## 본문\n\n내용", path=tmp_path / "a.md")
    d.save()
    back = Draft.load(tmp_path / "a.md")
    assert back.meta == d.meta and back.body == d.body
    assert "제목: 콜론 포함" in (tmp_path / "a.md").read_text(encoding="utf-8")


def test_plain_length_ignores_markup_and_urls():
    assert plain_length("## 가나 다\n\n[링크](https://x.com/aaaa) **굵게**") == len("가나다링크굵게")


def test_budget_ledger(tmp_path):
    ledger = UsageLedger.open(tmp_path / "usage.json")
    ledger.add(1.5)
    ledger.add(0.6)
    assert UsageLedger.open(tmp_path / "usage.json").month_total() == pytest.approx(2.1)
    ledger.ensure_budget(5)
    with pytest.raises(BudgetExceeded):
        ledger.ensure_budget(2)


def test_estimate_usd_includes_search():
    usage = SimpleNamespace(
        input_tokens=1_000_000, output_tokens=100_000, cache_creation_input_tokens=0,
        cache_read_input_tokens=0, server_tool_use=SimpleNamespace(web_search_requests=3),
    )
    assert estimate_usd("claude-opus-5-5", usage) == pytest.approx(4 + 2 + 0.03)


# ── Claude 호출 래퍼: 실제 SDK 객체 모양을 흉내 낸 가짜 클라이언트 ──


class FakeStream:
    def __init__(self, msg):
        self.msg = msg

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def get_final_message(self):
        return self.msg


class FakeClient:
    def __init__(self, messages):
        self.queue = list(messages)
        self.requests = []
        self.beta = SimpleNamespace(messages=SimpleNamespace(stream=self._stream))

    def _stream(self, **kw):
        self.requests.append(json.loads(json.dumps(kw, default=str)))
        return FakeStream(self.queue.pop(0))


def _msg(stop, content):
    usage = SimpleNamespace(input_tokens=1000, output_tokens=1000, cache_creation_input_tokens=0,
                            cache_read_input_tokens=0, server_tool_use=SimpleNamespace(web_search_requests=1))
    return SimpleNamespace(stop_reason=stop, content=content, usage=usage, model="claude-opus-5-5", stop_details=None)


def _llm(tmp_path, client, **cfg):
    from autoblog.config import LLMConfig

    return ClaudeLLM(LLMConfig(**cfg), UsageLedger.open(tmp_path / "u.json"), client=client)


def test_claude_wrapper_resumes_pause_turn_and_collects_sources(tmp_path):
    result_block = SimpleNamespace(type="web_search_tool_result",
                                   content=[SimpleNamespace(url="https://a.kr/1", title="A")])
    client = FakeClient([
        _msg("pause_turn", [SimpleNamespace(type="text", text="조사 1"), result_block]),
        _msg("end_turn", [SimpleNamespace(type="text", text="조사 2")]),
    ])
    out = _llm(tmp_path, client).generate(system="s", prompt="p", web_search=True)
    assert out.text == "조사 1\n조사 2"
    assert out.sources == [{"url": "https://a.kr/1", "title": "A"}]
    assert len(client.requests) == 2
    first = client.requests[0]
    assert first["model"] == "claude-opus-5-5"
    assert first["fallbacks"] == "default" and first["betas"] == ["server-side-fallback-2026-07-01"]
    assert first["tools"][0]["type"] == "web_search_20260209"
    assert first["output_config"] == {"effort": "medium"}
    assert [m["role"] for m in client.requests[1]["messages"]] == ["user", "assistant"]


def test_claude_wrapper_structured_output_and_refusal(tmp_path):
    client = FakeClient([_msg("end_turn", [SimpleNamespace(type="text", text='{"a": 1}')]),
                         _msg("refusal", [])])
    llm = _llm(tmp_path, client, model="claude-haiku-5-5")
    out = llm.generate(system="s", prompt="p", schema={"type": "object"})
    assert out.json() == {"a": 1}
    assert "fallbacks" not in client.requests[0], "Haiku 에는 서버측 폴백이 없다"
    assert client.requests[0]["output_config"]["format"]["type"] == "json_schema"
    with pytest.raises(LLMError, match="거절"):
        llm.generate(system="s", prompt="p")


def test_claude_wrapper_respects_budget(tmp_path):
    client = FakeClient([])
    llm = _llm(tmp_path, client, monthly_budget_usd=1)
    llm.ledger.add(1.0)
    with pytest.raises(BudgetExceeded):
        llm.generate(system="s", prompt="p")
    assert client.requests == []


# ── 워드프레스 ──


def test_wordpress_publish_creates_tags_and_post(tmp_path):
    seen = []

    def handler(req: httpx2.Request):
        seen.append((req.method, req.url.path, req.content.decode() if req.content else ""))
        if req.url.path.endswith("/tags") and req.method == "GET":
            name = req.url.params["search"]
            return httpx2.Response(200, json=[{"id": 7, "name": "원룸"}] if name == "원룸" else [])
        if req.url.path.endswith("/tags") and req.method == "POST":
            return httpx2.Response(201, json={"id": 9})
        if req.url.path.endswith("/posts"):
            return httpx2.Response(201, json={"id": 42, "link": "https://blog.kr/?p=42"})
        return httpx2.Response(404)

    cfg = WordPressConfig(url="https://blog.kr", status="draft", category_ids=[3])
    pub = WordPressPublisher(cfg, "me", "abcd efgh ijkl", transport=httpx2.MockTransport(handler))
    d = Draft(meta={"title": "제목", "slug": "s", "meta_description": "요약", "tags": ["원룸", "절약"]},
              body="", path=tmp_path / "x.md")
    out = pub.publish(d, "<p>본문</p>")
    assert out == {"url": "https://blog.kr/?p=42", "remote_id": 42}
    post = json.loads(seen[-1][2])
    assert post["tags"] == [7, 9] and post["status"] == "draft" and post["categories"] == [3]
    assert seen[-1][1] == "/wp-json/wp/v2/posts"


def test_wordpress_auth_error_is_readable(tmp_path):
    pub = WordPressPublisher(WordPressConfig(url="https://blog.kr"), "me", "pw",
                             transport=httpx2.MockTransport(lambda r: httpx2.Response(401, json={})))
    d = Draft(meta={"title": "t", "tags": []}, body="", path=tmp_path / "x.md")
    with pytest.raises(PublishError, match="인증 실패"):
        pub.publish(d, "")


def test_wordpress_requires_real_url():
    with pytest.raises(PublishError, match="주소"):
        WordPressPublisher(WordPressConfig(url="https://example.com"), "u", "p")


def test_broken_draft_is_skipped_and_status_case_insensitive(tmp_path):
    from autoblog.store import DraftStore

    (tmp_path / "bad.md").write_text("머리말 없음", encoding="utf-8")
    (tmp_path / "bad2.md").write_text("---\nstatus: [깨진\n---\n본문", encoding="utf-8")
    Draft(meta={"id": "t0001", "status": "Approved "}, body="b", path=tmp_path / "ok.md").save()
    drafts = DraftStore(tmp_path).all()
    assert [d.id for d in drafts] == ["t0001"]
    assert drafts[0].status == "approved"


def test_broken_topics_json_has_readable_error(tmp_path):
    from autoblog.store import TopicStore

    (tmp_path / "topics.json").write_text('[{"id": "t0001",}]', encoding="utf-8")
    with pytest.raises(ValueError, match="형식이 깨졌습니다"):
        TopicStore(tmp_path / "topics.json").load()


def test_similar_title_keeps_different_topics():
    from autoblog.quality import similar_title

    assert not similar_title("연말정산 월세 세액공제 받는 조건", "연말정산 의료비 세액공제 받는 조건")
    assert not similar_title("아이폰 배터리 오래 쓰는 법", "갤럭시 배터리 오래 쓰는 법")
    assert similar_title("원룸 전기요금 한 달 평균과 줄이는 법", "원룸 전기요금 한달 평균과 줄이는 법!")
