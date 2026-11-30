"""파일 기반 저장소.

모든 상태를 사람이 읽고 고칠 수 있는 텍스트 파일로 둔다. 그래서 GitHub 웹/앱에서
초안을 열어 고치고 status 를 approved 로 바꾸는 것만으로 검토가 끝난다.

- data/topics.json  : 글감 대기열
- data/usage.json   : 월별 API 사용액
- drafts/*.md       : 초안 (맨 위 YAML 머리말 + 마크다운 본문)
"""

from __future__ import annotations

import json
import re
import sys
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import yaml

KST = ZoneInfo("Asia/Seoul")


def now_kst() -> datetime:
    return datetime.now(KST).replace(microsecond=0)


def _write_text_atomic(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    tmp.replace(path)


# ───────────────────────── 글감 ─────────────────────────


@dataclass
class Topic:
    id: str
    keyword: str
    title: str
    category: str = ""  # 게시판 이름
    intent: str = ""
    angle: str = ""
    notes: str = ""  # (선택) 직접 경험·의견 메모를 적어 두면 글에 반영된다
    status: str = "queued"  # queued | drafted | skipped | failed
    created_at: str = ""
    error: str = ""


class TopicStore:
    def __init__(self, path: Path):
        self.path = path

    def load(self) -> list[Topic]:
        if not self.path.exists():
            return []
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8") or "[]")
        except json.JSONDecodeError as e:
            raise ValueError(f"{self.path.name} 형식이 깨졌습니다 ({e.lineno}번째 줄 근처). 쉼표·따옴표를 확인하세요.") from e
        return [Topic(**{k: v for k, v in item.items() if k in Topic.__dataclass_fields__}) for item in raw]

    def save(self, topics: list[Topic]) -> None:
        text = json.dumps([asdict(t) for t in topics], ensure_ascii=False, indent=2)
        _write_text_atomic(self.path, text + "\n")

    def next_id(self, topics: list[Topic]) -> str:
        nums = [int(t.id[1:]) for t in topics if re.fullmatch(r"t\d+", t.id)]
        return f"t{(max(nums) + 1) if nums else 1:04d}"


# ───────────────────────── 초안 ─────────────────────────

DRAFT_STATUSES = ("draft", "approved", "published", "unpublished", "rejected")
_FM = re.compile(r"\A---\n(.*?)\n---\n?(.*)\Z", re.DOTALL)


@dataclass
class Draft:
    meta: dict[str, Any]
    body: str
    path: Path

    @property
    def id(self) -> str:
        return str(self.meta.get("id", ""))

    @property
    def status(self) -> str:
        return str(self.meta.get("status", "draft")).strip().lower()

    @property
    def title(self) -> str:
        return str(self.meta.get("title", ""))

    def save(self) -> None:
        head = yaml.safe_dump(self.meta, allow_unicode=True, sort_keys=False, width=1000)
        _write_text_atomic(self.path, f"---\n{head}---\n\n{self.body.strip()}\n")

    @classmethod
    def load(cls, path: Path) -> "Draft":
        text = path.read_text(encoding="utf-8").replace("\r\n", "\n")
        m = _FM.match(text)
        if not m:
            raise ValueError(f"{path.name}: 맨 위에 '---'로 감싼 머리말이 없습니다.")
        meta = yaml.safe_load(m.group(1)) or {}
        if not isinstance(meta, dict):
            raise ValueError(f"{path.name}: 머리말 형식이 올바르지 않습니다.")
        return cls(meta=meta, body=m.group(2).strip(), path=path)


class DraftStore:
    def __init__(self, directory: Path):
        self.dir = directory

    def all(self) -> list[Draft]:
        if not self.dir.exists():
            return []
        drafts = []
        for p in sorted(self.dir.glob("*.md")):
            try:
                drafts.append(Draft.load(p))
            except (ValueError, yaml.YAMLError) as e:
                # 초안 하나가 깨져도 나머지 글의 발행·작성은 계속한다
                print(f"[건너뜀] {p.name}: 머리말을 읽지 못했습니다 ({e})", file=sys.stderr)
        return drafts

    def find(self, key: str) -> Draft:
        """id(t0001) 또는 파일 이름으로 초안을 찾는다."""
        for d in self.all():
            if key in (d.id, d.path.name, d.path.stem):
                return d
        raise KeyError(f"초안을 찾을 수 없습니다: {key}")

    def new_path(self, topic_id: str, slug: str) -> Path:
        return self.dir / f"{topic_id}-{slug}.md"


# ───────────────────────── 사용액 ─────────────────────────


class BudgetExceeded(RuntimeError):
    pass


@dataclass
class UsageLedger:
    path: Path
    months: dict[str, dict[str, float]] = field(default_factory=dict)

    @classmethod
    def open(cls, path: Path) -> "UsageLedger":
        months = {}
        if path.exists():
            months = json.loads(path.read_text(encoding="utf-8") or "{}")
        return cls(path=path, months=months)

    @staticmethod
    def month_key() -> str:
        return now_kst().strftime("%Y-%m")

    def month_total(self) -> float:
        return float(self.months.get(self.month_key(), {}).get("usd", 0.0))

    def add(self, usd: float) -> None:
        m = self.months.setdefault(self.month_key(), {"usd": 0.0, "calls": 0})
        m["usd"] = round(m.get("usd", 0.0) + usd, 4)
        m["calls"] = int(m.get("calls", 0)) + 1
        _write_text_atomic(self.path, json.dumps(self.months, ensure_ascii=False, indent=2) + "\n")

    def ensure_budget(self, budget_usd: float) -> None:
        spent = self.month_total()
        if budget_usd > 0 and spent >= budget_usd:
            raise BudgetExceeded(
                f"이번 달 API 사용액이 상한에 도달했습니다 (${spent:.2f} / ${budget_usd:.2f}). "
                "config.yaml의 llm.monthly_budget_usd 를 올리거나 다음 달까지 기다리세요."
            )
