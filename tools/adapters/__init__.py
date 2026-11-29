"""어떤 게임에 어떤 어댑터를 쓰는지. gm.py 와 나중의 프로그램은 여기서만 찾는다."""

from __future__ import annotations

from core import adapter, catalog

from .civ6 import Civ6Adapter
from .rimworld import RimWorldAdapter
from .victoria3 import Victoria3Adapter

REGISTRY: dict[str, type[adapter.GameAdapter]] = {
    "civ6": Civ6Adapter,
    "victoria3": Victoria3Adapter,
    "rimworld": RimWorldAdapter,
}


class NoAdapter(adapter.AdapterError):
    pass


def get(game: catalog.Game) -> adapter.GameAdapter:
    cls = REGISTRY.get(game.slug)
    if cls is None:
        raise NoAdapter(f"{game.slug} 는 아직 모드 켜기·끄기를 지원하지 않는다(지원: {', '.join(sorted(REGISTRY))})")
    return cls(game)
