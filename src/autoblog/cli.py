"""autoblog 명령어.

    autoblog plan              글감 기획
    autoblog write             대기 중인 글감으로 초안 작성
    autoblog list              글감·초안 현황
    autoblog approve t0001     초안 승인 (다음 발행 때 올라감)
    autoblog reject t0001      초안 버리기
    autoblog publish           승인된 초안 발행
    autoblog update m0001      이미 올린 글을 초안 파일 내용으로 고치기 (쉼표로 여러 개)
    autoblog recheck m0004     직접 고친 초안의 품질검사 다시 하기
    autoblog run               하루치 자동 실행 (발행 → 기획 → 작성)
    autoblog usage             이번 달 API 사용액
    autoblog check             발행처 연결 확인 (글은 올리지 않음)
    autoblog pages build       계산기·연봉표 페이지 HTML 만들기 (pages/ 폴더)
    autoblog pages publish     계산기·연봉표를 블로그 고정 페이지로 올리기
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

from . import pipeline
from .calc.rates import RatesError
from .config import ConfigError, load_config, load_dotenv
from .llm import ClaudeLLM, LLMError
from .publishers import PublishError
from .store import BudgetExceeded, UsageLedger


def _publisher_factory(cfg):
    def make():
        if cfg.publish.target == "blogger":
            from .publishers.blogger import BloggerPublisher

            return BloggerPublisher(
                cfg.publish.blogger,
                os.environ.get("BLOGGER_CLIENT_ID", ""),
                os.environ.get("BLOGGER_CLIENT_SECRET", ""),
                os.environ.get("BLOGGER_REFRESH_TOKEN", ""),
                boards=[c.name for c in cfg.site.categories],
            )
        if cfg.publish.target == "wordpress":
            from .publishers.wordpress import WordPressPublisher

            return WordPressPublisher(
                cfg.publish.wordpress,
                os.environ.get("WP_USERNAME", ""),
                os.environ.get("WP_APP_PASSWORD", ""),
            )
        from .publishers.html_export import HtmlExportPublisher

        return HtmlExportPublisher(cfg.exports_dir)

    return make


def build_app(config_path: str) -> pipeline.App:
    cfg = load_config(config_path)
    load_dotenv(cfg.root / ".env")
    ledger = UsageLedger.open(cfg.data_dir / "usage.json")
    return pipeline.App(cfg=cfg, llm=ClaudeLLM(cfg.llm, ledger), publisher_factory=_publisher_factory(cfg))


def cmd_list(app: pipeline.App) -> None:
    topics = app.topics.load()
    queued = [t for t in topics if t.status == "queued"]
    failed = [t for t in topics if t.status == "failed"]
    print(f"글감: 대기 {len(queued)}개 / 전체 {len(topics)}개")
    for t in queued[:10]:
        print(f"  {t.id}  [{t.category}] {t.title}")
    if len(queued) > 10:
        print(f"  ... 외 {len(queued) - 10}개")
    for t in failed:
        print(f"  {t.id}  [실패] {t.title} — {t.error[:80]}")

    labels = {"draft": "검토 대기", "approved": "승인됨", "published": "발행됨", "rejected": "버림"}
    drafts = app.drafts.all()
    print(f"\n초안: {len(drafts)}개")
    for d in drafts:
        checks = d.meta.get("checks") or []
        flag = f"  (검사 {len(checks)}건)" if checks and d.status == "draft" else ""
        board = d.meta.get("category", "")
        print(f"  {d.id}  [{labels.get(d.status, d.status)}] ({board}) {d.title}{flag}")


def cmd_usage(app: pipeline.App) -> None:
    ledger = UsageLedger.open(app.cfg.data_dir / "usage.json")
    budget = app.cfg.llm.monthly_budget_usd
    spent = ledger.month_total()
    print(f"{ledger.month_key()} 사용액(추정): ${spent:.2f} / 상한 ${budget:.2f}")
    for month, m in sorted(ledger.months.items()):
        print(f"  {month}: ${m.get('usd', 0):.2f} ({int(m.get('calls', 0))}회 호출)")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="autoblog", description="AI 블로그 글 자동 생성·발행")
    parser.add_argument("-c", "--config", default="config.yaml", help="설정 파일 경로 (기본: config.yaml)")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("plan", help="글감 기획")
    p.add_argument("-n", type=int, help="기획할 글감 수")
    p = sub.add_parser("write", help="초안 작성")
    p.add_argument("-n", type=int, help="작성할 글 수")
    sub.add_parser("list", help="현황 보기")
    p = sub.add_parser("approve", help="초안 승인")
    p.add_argument("id", help="초안 id (예: t0001) 또는 파일 이름")
    p.add_argument("--force", action="store_true", help="품질검사 오류가 있어도 승인")
    p = sub.add_parser("reject", help="초안 버리기")
    p.add_argument("id")
    sub.add_parser("publish", help="승인된 초안 발행")
    p = sub.add_parser("update", help="올린 글을 초안 파일 내용으로 고치기")
    p.add_argument("ids", help="글 id (쉼표로 여러 개, 예: m0001,m0002)")
    sub.add_parser("relocate", help="올린 글 전부의 위치를 config 의 위치(서울)로 맞추기")
    p = sub.add_parser("recheck", help="초안 품질검사 다시 하기")
    p.add_argument("id")
    p = sub.add_parser("unpublish", help="올린 글 내리기")
    p.add_argument("id", help="글 id (예: t0001)")
    sub.add_parser("run", help="하루치 자동 실행")
    sub.add_parser("usage", help="API 사용액 보기")
    sub.add_parser("check", help="발행처 연결 확인")
    sub.add_parser("stats", help="블로그 조회수 보기 (읽기 전용)")
    p = sub.add_parser("pages", help="계산기·연봉표 페이지 만들기/올리기")
    p.add_argument("action", choices=["build", "publish"], help="build: 파일만 만들기, publish: 블로그에 올리기")
    p.add_argument("--year", type=int, help="기준 연도 (기본: 가장 최신)")
    p.add_argument("--only", default="", help="이 페이지만 (쉼표로 구분, 예: salary-calculator)")

    args = parser.parse_args(argv)
    try:
        app = build_app(args.config)
        if args.cmd == "plan":
            pipeline.plan_topics(app, args.n)
        elif args.cmd == "write":
            pipeline.write_next(app, args.n)
        elif args.cmd == "list":
            cmd_list(app)
        elif args.cmd == "approve":
            d = pipeline.approve(app, args.id, force=args.force)
            print(f"{d.id} 승인: {d.title}\n다음 `autoblog publish` 또는 `autoblog run` 때 발행됩니다.")
        elif args.cmd == "reject":
            d = pipeline.reject(app, args.id)
            print(f"{d.id} 버림: {d.title}")
        elif args.cmd == "unpublish":
            pipeline.unpublish(app, args.id)
        elif args.cmd == "update":
            pipeline.update_published(app, [x.strip() for x in args.ids.split(",") if x.strip()])
        elif args.cmd == "relocate":
            pipeline.relocate_published(app)
        elif args.cmd == "recheck":
            pipeline.recheck(app, args.id)
        elif args.cmd == "publish":
            pipeline.publish_approved(app)
        elif args.cmd == "run":
            pipeline.run_daily(app)
        elif args.cmd == "usage":
            cmd_usage(app)
        elif args.cmd == "check":
            pipeline.check_connection(app)
        elif args.cmd == "stats":
            pipeline.show_stats(app)
        elif args.cmd == "pages":
            only = [x.strip() for x in args.only.split(",") if x.strip()]
            pipeline.publish_pages(app, upload=args.action == "publish", year=args.year, only=only)
    except BudgetExceeded as e:
        print(f"예산 초과로 멈춤: {e}", file=sys.stderr)
        return 2
    except (ConfigError, LLMError, PublishError, RatesError, KeyError, ValueError) as e:
        print(f"오류: {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
