"""Sentences that the app itself says, in the language of the app."""

from __future__ import annotations

import json
from functools import lru_cache

from app.core.config import APP_ROOT


@lru_cache(maxsize=1)
def _sentences() -> dict[str, str]:
    return json.loads((APP_ROOT / "services/api/app/i18n/zh-CN.json").read_text(encoding="utf-8"))


def fixed_copy(key: str, **values: object) -> str:
    sentence = _sentences()[key]
    return sentence.format(**values) if values else sentence
