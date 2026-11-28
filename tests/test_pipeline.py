from autoblog import pipeline
from autoblog.store import Draft

from conftest import AFF, FakeLLM, long_body


def test_full_flow_plan_write_approve_publish(make_app, project):
    app = make_app()

    added = pipeline.plan_topics(app, 3)
    assert [t.id for t in added] == ["t0001", "t0002"], "거의 같은 제목은 걸러져야 한다"

    drafts = pipeline.write_next(app, 1)
    assert len(drafts) == 1
    d = drafts[0]
    assert d.path.name == "t0001-studio-electric-bill.md"
    assert d.status == "draft"
    assert d.meta["tags"] == ["전기요금", "원룸", "절약"]
    assert d.meta["checks"] == []
    assert d.meta["cost_usd"] == 0.25
    assert app.topics.load()[0].status == "drafted"

    # 승인 전에는 발행되지 않는다
    assert pipeline.publish_approved(app) == []

    pipeline.approve(app, "t0001")
    published = pipeline.publish_approved(app)
    assert len(published) == 1
    reloaded = Draft.load(d.path)
    assert reloaded.status == "published"
    assert reloaded.meta["published_url"] == "exports/t0001-studio-electric-bill.html"
    html = (project / "exports" / "t0001-studio-electric-bill.html").read_text(encoding="utf-8")
    assert "<h2>소제목 1</h2>" in html
    assert 'rel="noopener"' in html


def test_research_sources_are_passed_to_writer(make_app):
    llm = FakeLLM()
    app = make_app(llm)
    pipeline.plan_topics(app, 2)
    pipeline.write_next(app, 1)
    research_call, write_call = llm.calls[1], llm.calls[2]
    assert research_call["web_search"] is True
    assert "https://www.kepco.co.kr/notice/123" in write_call["prompt"]
    assert AFF in write_call["prompt"], "관련 키워드가 있는 제휴 링크는 작성 지시에 들어가야 한다"


def test_hallucinated_link_blocks_approval(make_app):
    app = make_app(FakeLLM({"body_markdown": long_body("\n\n[가짜](https://made-up.example.org/x)")}))
    pipeline.plan_topics(app, 2)
    (d,) = pipeline.write_next(app, 1)
    assert any("made-up.example.org" in c for c in d.meta["checks"])
    try:
        pipeline.approve(app, d.id)
    except ValueError as e:
        assert "--force" in str(e)
    else:
        raise AssertionError("오류가 있는 초안은 --force 없이 승인되면 안 된다")
    pipeline.approve(app, d.id, force=True)


def test_affiliate_link_gets_disclosure_and_sponsored(make_app, project):
    app = make_app(FakeLLM({"body_markdown": long_body(f"\n\n[멀티탭 보기]({AFF})")}))
    pipeline.plan_topics(app, 2)
    (d,) = pipeline.write_next(app, 1)
    assert d.body.startswith("> 이 포스팅은 쿠팡 파트너스 활동의 일환으로")
    pipeline.approve(app, d.id)
    pipeline.publish_approved(app)
    html = next((project / "exports").glob("*.html")).read_text(encoding="utf-8")
    assert f'<a href="{AFF}" target="_blank" rel="sponsored nofollow noopener">' in html


def test_auto_publish_only_when_checks_clean(make_app):
    app = make_app()
    app.cfg.publish.auto_publish = True
    pipeline.run_daily(app)
    drafts = app.drafts.all()
    assert [d.status for d in drafts] == ["published"]

    short = make_app(FakeLLM({"body_markdown": "## 짧음\n\n짧은 글", "title": "완전히 다른 제목의 짧은 글입니다"}))
    short.cfg.publish.auto_publish = True
    pipeline.write_next(short, 1)
    statuses = sorted(d.status for d in short.drafts.all())
    assert statuses == ["draft", "published"], "검사에 걸린 글은 검토 대기로 남아야 한다"


def test_failed_write_marks_topic_and_continues(make_app):
    from autoblog.llm import LLMError

    class Boom(FakeLLM):
        def generate(self, **kw):
            if kw.get("web_search"):
                raise LLMError("거절됨")
            return super().generate(**kw)

    app = make_app(Boom())
    pipeline.plan_topics(app, 2)
    assert pipeline.write_next(app, 2) == []
    assert [t.status for t in app.topics.load()] == ["failed", "failed"]
