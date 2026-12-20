#!/usr/bin/env python3
"""`jodl-agent-skills/manifest.json` を自動生成する。"""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone

from skill_utils import ROOT, parse_frontmatter, skill_files

JST = timezone(timedelta(hours=9))


def main() -> int:
    skills_payload = []
    for smd in skill_files():
        meta = parse_frontmatter(smd.read_text(encoding="utf-8"))
        support_files = sorted(
            p.name for p in smd.parent.iterdir() if p.name != "SKILL.md"
        )
        skills_payload.append(
            {
                "name": meta["name"],
                "workflow_stage": meta["workflow_stage"],
                "version": str(meta["version"]),
                "license": meta["license"],
                "author": meta["author"],
                "compatibility": meta["compatibility"],
                "tags": meta["tags"],
                "description": " ".join(str(meta["description"]).split()),
                "path": smd.parent.relative_to(ROOT).as_posix(),
                "support_files": support_files,
            }
        )

    manifest = {
        "name": "jodl-agent-skills",
        "description": "Japan Open Data Lab 版 Agent Skills v1（自治体パネル DiD 分析・データ検品・作図）",
        "license": "CC0-1.0",
        "generated_at": datetime.now(JST).isoformat(timespec="seconds"),
        "skill_count": len(skills_payload),
        "skills": skills_payload,
    }
    out_path = ROOT / "manifest.json"
    out_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"生成完了: {out_path} (skill_count={len(skills_payload)})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
