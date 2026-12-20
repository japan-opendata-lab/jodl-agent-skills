#!/usr/bin/env python3
"""`jodl-agent-skills` の構造・フロントマター・相対リンク・秘密情報を検証する。"""

from __future__ import annotations

import re
import sys
from pathlib import Path

from skill_utils import ROOT, SLUG_RE, WORKFLOW_STAGES, parse_frontmatter, skill_files

REQUIRED_KEYS = {
    "name",
    "description",
    "workflow_stage",
    "compatibility",
    "license",
    "author",
    "version",
    "tags",
}
TRIGGER_TERMS = ("Use when", "Use for", "使用", "依頼されたとき")
SECRET_PATTERNS = (
    re.compile(r"sk-[A-Za-z0-9]{20,}"),
    re.compile(r"AKIA[0-9A-Z]{16}"),
    re.compile(r"ghp_[A-Za-z0-9]{30,}"),
)
SECRET_ASSIGNMENT_RE = re.compile(
    r"(?i)(api[_-]?key|secret|token)\s*[:=]\s*['\"]([^'\"]{12,})['\"]"
)
SAFE_PLACEHOLDERS = ("your", "example", "placeholder", "dummy", "test", "key_here")
FORBIDDEN_TOKENS = ("japan-demographics-" + "api",)
MD_LINK_RE = re.compile(r"\[[^\]]+\]\(([^)#]+)(?:#[^)]*)?\)")


def _check_secrets_and_forbidden(path: Path, text: str) -> list[str]:
    rel = path.relative_to(ROOT).as_posix()
    errors: list[str] = []
    for pat in SECRET_PATTERNS:
        if pat.search(text):
            errors.append(f"{rel}: 秘密鍵らしい文字列パターンを検出しました。")
    for match in SECRET_ASSIGNMENT_RE.finditer(text):
        val = match.group(2).lower()
        if not any(ph in val for ph in SAFE_PLACEHOLDERS):
            errors.append(f"{rel}: 認証情報の直書き疑いを検出しました（キー名: {match.group(1)}）。")
    for token in FORBIDDEN_TOKENS:
        if token in text:
            errors.append(f"{rel}: 公開禁止トークン '{token}' が含まれています。")
    return errors


def _check_relative_links(md_path: Path, text: str) -> list[str]:
    rel = md_path.relative_to(ROOT).as_posix()
    errors: list[str] = []
    for match in MD_LINK_RE.finditer(text):
        target = match.group(1).strip()
        if not target or target.startswith(("http://", "https://", "mailto:", "file://", "/")):
            continue
        resolved = (md_path.parent / target).resolve()
        if not resolved.exists():
            errors.append(f"{rel}: 相対リンク切れ '{target}'")
    return errors


def check_skill(skill_md: Path) -> list[str]:
    rel = skill_md.relative_to(ROOT).as_posix()
    errors: list[str] = []
    text = skill_md.read_text(encoding="utf-8")

    try:
        meta = parse_frontmatter(text)
    except ValueError as exc:
        return [f"{rel}: {exc}"]

    missing = sorted(REQUIRED_KEYS - set(meta.keys()))
    if missing:
        errors.append(f"{rel}: 必須フロントマターキーが不足: {', '.join(missing)}")

    name = str(meta.get("name", ""))
    if not SLUG_RE.match(name):
        errors.append(f"{rel}: 無効なスラッグ名 '{name}'")
    if name and name != skill_md.parent.name:
        errors.append(
            f"{rel}: name '{name}' とディレクトリ名 '{skill_md.parent.name}' が不一致"
        )

    stage = str(meta.get("workflow_stage", ""))
    if stage not in WORKFLOW_STAGES:
        errors.append(f"{rel}: 未定義の workflow_stage '{stage}'")

    if str(meta.get("license", "")) != "CC0-1.0":
        errors.append(f"{rel}: license は 'CC0-1.0' である必要があります（実測: {meta.get('license')}）")

    desc = str(meta.get("description", ""))
    if not any(term in desc for term in TRIGGER_TERMS):
        errors.append(f"{rel}: description にトリガー語句（Use when / 〜に使用 等）が含まれていません。")

    if not isinstance(meta.get("compatibility"), list) or not meta["compatibility"]:
        errors.append(f"{rel}: compatibility は非空リストである必要があります。")
    if not isinstance(meta.get("tags"), list) or not meta["tags"]:
        errors.append(f"{rel}: tags は非空リストである必要があります。")

    # 3 層構造チェック
    ref_file = skill_md.parent / "reference.md"
    ex_dir = skill_md.parent / "examples"
    if not ref_file.is_file():
        errors.append(f"{rel}: 同梱の reference.md が存在しません。")
    if not ex_dir.is_dir() or not any(ex_dir.iterdir()):
        errors.append(f"{rel}: 同梱の examples/ ディレクトリが空または存在しません。")

    # スキル配下全テキストファイルのリンク・秘密情報検査
    for file_path in sorted(skill_md.parent.rglob("*")):
        if not file_path.is_file():
            continue
        if file_path.suffix.lower() not in {".md", ".py", ".json", ".yaml", ".yml", ".txt"}:
            continue
        content = file_path.read_text(encoding="utf-8")
        errors.extend(_check_secrets_and_forbidden(file_path, content))
        if file_path.suffix.lower() == ".md":
            errors.extend(_check_relative_links(file_path, content))

    return errors


def main() -> int:
    skills = skill_files()
    if not skills:
        print("FAIL: skills/*/SKILL.md が見つかりません。", file=sys.stderr)
        return 1

    all_errors: list[str] = []

    # ルート文書も検査（SKILL_TEMPLATE.md はスキル配下コピー用の雛形のため相対リンク実在検査は対象外）
    for root_md in ("README.md", "AGENT_POLICY.md", "SKILL_TEMPLATE.md", "LICENSE"):
        p = ROOT / root_md
        if not p.is_file():
            all_errors.append(f"{root_md}: ルート必須ファイルが見つかりません。")
        else:
            txt = p.read_text(encoding="utf-8")
            all_errors.extend(_check_secrets_and_forbidden(p, txt))
            if root_md.endswith(".md") and root_md != "SKILL_TEMPLATE.md":
                all_errors.extend(_check_relative_links(p, txt))

    for smd in skills:
        errs = check_skill(smd)
        if errs:
            all_errors.extend(errs)
            print(f"FAIL: {smd.parent.name} ({len(errs)} 件)")
        else:
            print(f"PASS: {smd.parent.name}")

    if all_errors:
        print("\n--- 検出エラー ---", file=sys.stderr)
        for err in all_errors:
            print(f"- {err}", file=sys.stderr)
        return 1

    print(f"\n検証完了: 全 {len(skills)} スキル PASS（エラー 0 件）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
