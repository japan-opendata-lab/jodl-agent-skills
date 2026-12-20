#!/usr/bin/env python3
"""`jodl-agent-skills` を Claude Code / Cursor / Codex / Gemini CLI / Antigravity へ配置する。"""

from __future__ import annotations

import argparse
import shutil
import sys
from pathlib import Path

from skill_utils import skill_files

TARGET_DIRS = {
    "claude": {"project": Path(".claude/skills"), "user": Path.home() / ".claude/skills"},
    "cursor": {"project": Path(".cursor/skills"), "user": Path.home() / ".cursor/skills"},
    "codex": {"project": Path(".codex/skills"), "user": Path.home() / ".codex/skills"},
    "gemini": {"project": Path(".gemini/skills"), "user": Path.home() / ".gemini/skills"},
    "antigravity": {
        "project": Path(".agents/skills"),
        "user": Path.home() / ".gemini/antigravity/skills",
    },
}


def main() -> int:
    parser = argparse.ArgumentParser(description="Agent Skills 配置ヘルパー")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--target", choices=sorted(TARGET_DIRS.keys()), help="配置先エージェント")
    group.add_argument("--dest", type=Path, help="任意の配置先ディレクトリ")
    parser.add_argument(
        "--scope",
        choices=("project", "user"),
        default="project",
        help="配置スコープ（--target 使用時のみ有効、既定: project）",
    )
    parser.add_argument(
        "--skills",
        nargs="+",
        help="配置するスキル名を限定（未指定時は全スキル）",
    )
    parser.add_argument(
        "--overwrite",
        action="store_true",
        help="既存の同名スキルフォルダを上書きする",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="書き込みせずコピー予定のみ表示する",
    )
    args = parser.parse_args()

    dest_root = args.dest if args.dest is not None else TARGET_DIRS[args.target][args.scope]
    selected = set(args.skills) if args.skills else None
    all_skills = skill_files()
    matched = [s.parent for s in all_skills if selected is None or s.parent.name in selected]

    if not matched:
        print("エラー: 該当するスキルがありません。", file=sys.stderr)
        return 1

    print(f"配置先: {dest_root} ({'DRY RUN' if args.dry_run else 'EXECUTE'})")
    for src_dir in matched:
        dst_dir = dest_root / src_dir.name
        if dst_dir.exists() and not args.overwrite:
            print(f"SKIP: {dst_dir}（既存。上書きする場合は --overwrite を指定）")
            continue
        print(f"{'WOULD COPY' if args.dry_run else 'COPY'}: {src_dir} -> {dst_dir}")
        if not args.dry_run:
            dest_root.mkdir(parents=True, exist_ok=True)
            if dst_dir.exists():
                shutil.rmtree(dst_dir)
            shutil.copytree(src_dir, dst_dir)

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
