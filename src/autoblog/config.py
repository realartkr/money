"""config.yaml 을 읽어 설정 객체로 만든다. 빠진 항목은 기본값으로 채운다."""

from __future__ import annotations

import os
from dataclasses import dataclass, field, fields, is_dataclass
from pathlib import Path
from typing import Any

import yaml


@dataclass
class Category:
    """게시판 하나. 블로거에서는 라벨, 워드프레스에서는 카테고리가 된다."""

    name: str = ""
    description: str = ""
    keywords: list[str] = field(default_factory=list)
    # 틀리면 독자가 손해 보는 분야(지원금·세금 등): 공식 출처 우선, 기준일 명시, 자동 발행 금지
    careful: bool = False


@dataclass
class SiteConfig:
    name: str = "내 블로그"
    url: str = ""
    niche: str = ""
    audience: str = ""
    tone: str = "친근하지만 과장 없이, 근거와 숫자로 설명하는 말투"
    seed_keywords: list[str] = field(default_factory=list)
    categories: list[Category] = field(default_factory=list)

    def board_list(self) -> list[Category]:
        """게시판 목록. 설정에 없으면 주제 전체를 하나의 게시판으로 본다."""
        return self.categories or [Category(name="일반", description=self.niche)]

    def board(self, name: str) -> Category:
        for c in self.board_list():
            if c.name == name:
                return c
        return self.board_list()[0]


@dataclass
class LLMConfig:
    model: str = "claude-opus-5-5"
    effort: str = "medium"
    web_research: bool = True
    max_searches: int = 5
    fallbacks: bool = True
    monthly_budget_usd: float = 20.0


@dataclass
class ContentConfig:
    min_chars: int = 2500
    posts_per_run: int = 1
    topics_per_plan: int = 10
    min_queue: int = 3


@dataclass
class AffiliateLink:
    name: str = ""
    url: str = ""
    keywords: list[str] = field(default_factory=list)
    note: str = ""
    # (선택) 같은 상품의 다른 파트너스 주소: 사진 배너 링크, 배너 이미지(coupangcdn) 등.
    # 본문에 사진 배너 HTML 을 넣을 때 허용 링크·제휴 링크로 인정한다
    extra_urls: list[str] = field(default_factory=list)


@dataclass
class AffiliateConfig:
    disclosure: str = (
        "이 포스팅은 쿠팡 파트너스 활동의 일환으로, 이에 따른 일정액의 수수료를 제공받습니다."
    )
    links: list[AffiliateLink] = field(default_factory=list)


@dataclass
class WordPressConfig:
    url: str = ""
    status: str = "publish"
    category_ids: list[int] = field(default_factory=list)


@dataclass
class BloggerConfig:
    blog_url: str = ""
    status: str = "publish"
    location: str = ""          # 글 위치 이름 (비우면 넣지 않음)
    location_lat: float = 0.0
    location_lng: float = 0.0


@dataclass
class PublishConfig:
    target: str = "html"
    auto_publish: bool = False
    wordpress: WordPressConfig = field(default_factory=WordPressConfig)
    blogger: BloggerConfig = field(default_factory=BloggerConfig)
    # 글 속 그림 주소: {sha}=그림이 든 커밋, {path}=저장소 안 경로 (공개 저장소 + jsDelivr CDN)
    assets_url: str = ""


@dataclass
class Config:
    site: SiteConfig = field(default_factory=SiteConfig)
    llm: LLMConfig = field(default_factory=LLMConfig)
    content: ContentConfig = field(default_factory=ContentConfig)
    affiliate: AffiliateConfig = field(default_factory=AffiliateConfig)
    publish: PublishConfig = field(default_factory=PublishConfig)
    root: Path = field(default_factory=Path.cwd)

    @property
    def data_dir(self) -> Path:
        return self.root / "data"

    @property
    def drafts_dir(self) -> Path:
        return self.root / "drafts"

    @property
    def exports_dir(self) -> Path:
        return self.root / "exports"


class ConfigError(ValueError):
    pass


_NESTED = {
    "site": SiteConfig,
    "llm": LLMConfig,
    "content": ContentConfig,
    "affiliate": AffiliateConfig,
    "publish": PublishConfig,
    "wordpress": WordPressConfig,
    "blogger": BloggerConfig,
}

# 목록 항목: (상위 설정, 항목 이름) → 각 원소의 설정 클래스
_LISTS = {
    (AffiliateConfig, "links"): AffiliateLink,
    (SiteConfig, "categories"): Category,
}


def _build(cls, raw: Any, where: str):
    if raw is None:
        return cls()
    if not isinstance(raw, dict):
        raise ConfigError(f"'{where}' 항목은 목록이 아니라 키: 값 형태여야 합니다.")
    known = {f.name: f for f in fields(cls)}
    unknown = set(raw) - set(known)
    if unknown:
        raise ConfigError(f"'{where}'에 알 수 없는 항목이 있습니다: {', '.join(sorted(unknown))}")
    kwargs = {}
    for name, value in raw.items():
        if name in _NESTED and is_dataclass(_NESTED[name]):
            kwargs[name] = _build(_NESTED[name], value, f"{where}.{name}")
        elif (cls, name) in _LISTS:
            kwargs[name] = [
                _build(_LISTS[(cls, name)], item, f"{where}.{name}[{i}]")
                for i, item in enumerate(value or [])
            ]
        else:
            kwargs[name] = value
    return cls(**kwargs)


def load_config(path: str | Path = "config.yaml") -> Config:
    path = Path(path).resolve()
    if not path.exists():
        raise ConfigError(f"설정 파일을 찾을 수 없습니다: {path}")
    raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    if not isinstance(raw, dict):
        raise ConfigError("config.yaml 형식이 올바르지 않습니다.")
    raw.pop("root", None)
    cfg = _build(Config, raw, "config")
    cfg.root = path.parent
    _validate(cfg)
    return cfg


def _validate(cfg: Config) -> None:
    if not cfg.site.niche.strip():
        raise ConfigError("site.niche(블로그 주제)를 config.yaml에 적어 주세요.")
    if cfg.llm.effort not in {"low", "medium", "high", "xhigh", "max"}:
        raise ConfigError("llm.effort 는 low / medium / high / xhigh / max 중 하나여야 합니다.")
    if cfg.publish.target not in {"html", "wordpress", "blogger"}:
        raise ConfigError("publish.target 은 html / wordpress / blogger 중 하나여야 합니다.")
    for name in ("wordpress", "blogger"):
        if getattr(cfg.publish, name).status not in {"publish", "draft"}:
            raise ConfigError(f"publish.{name}.status 는 publish 또는 draft 여야 합니다.")
    names = [c.name.strip() for c in cfg.site.categories]
    if any(not n for n in names):
        raise ConfigError("site.categories 의 게시판마다 name 을 적어 주세요.")
    if len(set(names)) != len(names):
        raise ConfigError("site.categories 에 이름이 같은 게시판이 있습니다.")
    for link in cfg.affiliate.links:
        if not link.url.startswith(("http://", "https://")):
            raise ConfigError(f"제휴 링크 '{link.name}'의 url이 올바르지 않습니다: {link.url!r}")


def load_dotenv(path: Path) -> None:
    """.env 파일의 KEY=VALUE 를 환경변수로 읽는다. 이미 설정된 값은 덮어쓰지 않는다."""
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        key, value = key.strip(), value.strip().strip('"').strip("'")
        if key and value and key not in os.environ:
            os.environ[key] = value
