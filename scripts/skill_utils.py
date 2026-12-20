"""`jodl-agent-skills` 共通ユーティリティ。"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parents[1]
SKILLS_DIR = ROOT / "skills"
SLUG_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
WORKFLOW_STAGES = {"data", "analysis", "communication", "writing"}
FRONTMATTER_RE = re.compile(r"\A---\s*\r?\n(.*?)\r?\n---\s*(?:\r?\n|$)", re.DOTALL)


def skill_files() -> list[Path]:
    """`skills/*/SKILL.md` を名前順で返す。"""
    if not SKILLS_DIR.exists():
        return []
    return sorted(SKILLS_DIR.glob("*/SKILL.md"))


def parse_frontmatter(text: str) -> dict[str, Any]:
    """SKILL.md 冒頭の YAML フロントマターを安全に解析して返す。"""
    match = FRONTMATTER_RE.match(text)
    if not match:
        raise ValueError("YAML フロントマター（--- ... ---）が見つかりません。")
    data = yaml.safe_load(match.group(1))
    if not isinstance(data, dict):
        raise ValueError("YAML フロントマターが辞書形式ではありません。")
    return data
