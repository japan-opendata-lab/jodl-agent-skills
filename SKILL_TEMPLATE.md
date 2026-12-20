---
name: skill-slug-name
description: >
  スキルの役割を簡潔に記述する。
  Use when the user asks for [English trigger terms].
  [日本語トリガー語句] を依頼されたときに使用。
workflow_stage: analysis  # data | analysis | communication
compatibility:
  - claude-code
  - cursor
  - codex
  - gemini-cli
  - antigravity
license: CC0-1.0
author: Japan Open Data Lab
version: 0.1.0
tags:
  - tag1
  - tag2
  - japan-opendata
---

# スキル表示名

## 目的

このスキルが解決する課題と適用範囲を 2〜3 行で記述する。詳細な数式・背景・API ガイドは `reference.md` に分離し、`SKILL.md` は軽量に保つ。

## 使用する場面

- 使用するリクエスト例 1
- 使用するリクエスト例 2
- 使用しない場面（他スキルへ誘導すべきケース）

## 基本原則

1. **原則 1**: 簡潔な判断ルール
2. **原則 2**: 再現性・出典・欠損に関する規律

## Decision Policy

本スキルは共通ポリシー [`AGENT_POLICY.md`](../../AGENT_POLICY.md) に従う。

**ASK（停止して確認）**:
1. 結論を変える実質的判断項目

**DEFAULT + flag（既定値で進め明示）**:
- 既定値と上書き方法

**DOCUMENT（ログ・冒頭に記録）**:
- 記録すべき前提・件数・出典

**NEVER（厳禁）**:
- 禁止事項

## 選択ルール / ワークフロー（決定木）

```text
分岐条件?
├── YES → 採用手法 A
└── NO  → 採用手法 B（必要なら ASK）
```

## 必須出力チェックリスト

- [ ] チェック項目 1
- [ ] チェック項目 2

## 参照ファイル

- 詳細リファレンス: [`reference.md`](reference.md)
- 実行可能サンプル: [`examples/`](examples/)
