---
name: municipality-panel-did
description: >
  日本の自治体パネルデータ（5 桁 JIS 自治体コード×時点）における差の差法（DiD）分析で、
  処置時期のずれ（段階導入 / staggered adoption）を自動判定し、単純 TWFE を安易に主推定とせず
  Callaway & Sant'Anna (2021) や Sun & Abraham (2021) を優先選択する推定戦略ルールと実装を提供する。
  Use when the user asks for municipality panel DiD, staggered adoption, Callaway-Sant'Anna,
  Sun-Abraham, event study, parallel trends, TWFE diagnostics, or causal inference on regional panel data.
  自治体パネルの差の差法・DiD・段階導入・イベントスタディ・平行トレンド・TWFE 比較を依頼されたときに使用。
workflow_stage: analysis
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
  - did
  - panel-data
  - municipality
  - callaway-santanna
  - sun-abraham
  - event-study
  - causal-inference
  - japan-opendata
---

# 自治体パネル DiD 分析（`municipality-panel-did`）

## 目的

日本の市区町村・自治体パネルデータを用いた差の差法（Difference-in-Differences: DiD）で、**処置時期がずれる場合に単純な二元固定効果（TWFE）を安易に使って負の重みや禁止比較によるバイアスを招く誤りを防ぐ**ための判断手順と再利用可能コードを提供します。収録内容はすべて公表済みの一般的な計量経済学文献に基づきます。

## 使用する場面

- 自治体コード（5 桁文字列）× 年度／時点のパネルで施策・制度導入の効果を DiD 推定するとき
- 段階導入（コホート別に開始年が異なる）か同時導入かを確認し、適切な推定量を選びたいとき
- Callaway & Sant'Anna (2021)・Sun & Abraham (2021)・診断用 TWFE のイベントスタディと結果表を作成するとき
- **使用しない場面**: 処置時期が無く横断面の相関だけを見たい場合（`data-visualization` や記述統計へ）、生データの品質監査自体が主目的の場合（`data-quality-audit` へ）

## 基本原則

1. **コードより先に識別戦略を宣言する**: 分析単位・処置定義・対照群・推定対象（ATT）・仮定（平行トレンド・予期効果なし）を先に文章化する。
2. **自治体コードは 5 桁文字列として保持する**: 先頭ゼロ（例: `"01101"`, 模擬 `"00001"`）を数値変換で落とさない。
3. **処置時期がずれる場合は TWFE を主推定に使わない**: Goodman-Bacon (2021) が示した通り、既処置群が対照群に入る禁止比較や負の重みが発生するため、段階導入パネルでは必ず異質性頑健推定量を主推定にする。
4. **欠損はゼロ埋めせず、除外件数を全量記録する**: `null` 欠損はそのまま維持し、差分計算や回帰で行を落とした件数・コホート別の有効自治体数をログと結果表に明示する。
5. **単一推定量に依存しない**: 段階導入では可能な限り Callaway–Sant'Anna と Sun–Abraham の 2 手法を併記し、整合性と乖離要因を確認する。

## Decision Policy

本スキルは共通ポリシー [`AGENT_POLICY.md`](../../AGENT_POLICY.md) に従う。

**ASK（停止して確認）**:
1. 分析単位（市区町村 ↔ 都道府県、政令指定都市 ↔ 行政区）と処置・目的変数の定義
2. 市町村合併（廃置分合）・境界変更があった自治体の統合／除外ルール
3. 非吸収型処置（ON/OFF が切り替わる）や連続処置（補助金額の多寡など）のモデル選択
4. 外れ値・欠損自治体・特定年度の除外（およびウィンゾライゼーション）
5. クラスタリング水準の変更（既定の自治体単位から都道府県単位等への変更）

**DEFAULT + flag（既定値で進め明示）**:
- 段階導入 DiD の主推定: **Callaway & Sant'Anna (2021)**（`control_group="never_treated"`, `base_period="universal"`）＋ **Sun & Abraham (2021)** の併記検証。未処置群が十分でない場合は `control_group="not_yet_treated"` への切替を提示する。
- 単純 TWFE: 段階導入では **診断比較（`diagnostic_only=True`）のみ**として明示する。
- クラスタ頑健標準誤差: 処置割当単位（自治体コード `municipality_code`）。
- イベントスタディ基準期: 処置直前期 `e = -1`（固定値 0）。
- 事前トレンド診断: 事前期間の同時 Wald 検定（ただし Roth 2022 に従い、非棄却＝平行トレンド成立の証明ではないと注記）。

**DOCUMENT（ログ・レポート冒頭に記録）**:
- 処置構造の診断結果（同時導入 / 段階導入 / 非吸収型）、コホート数、常に処置済み（always-treated）の除外有無
- 推定方法の選択理由（TWFE を主推定にしなかった具体的根拠）
- 欠損除外前後の行数・自治体数・相対時点別の有効コホート構成
- 一次出典・スナップショット日・乱数シード・ライブラリ版数

**NEVER（厳禁）**:
- 処置時期がずれるパネルで異質性頑健推定量を検討せず単純 TWFE を主結果に据えること
- 欠損値を `0` に置換して差分や固定効果回帰を回すこと
- 事前トレンド検定の $p > 0.05$ を「平行トレンドが証明された」と断定すること
- クラスタ数が少ない（例: 30 未満）にもかかわらず漸近正規近似を無条件に信頼すること

## 推定方法の選択ルール（決定木）

```text
パネル構造と処置の性質を確認
├── (unit, time) が一意でない / 行政区と親市が混在
│   └── 停止してデータ整理（data-quality-audit へ）
├── 処置が吸収型（一度導入したら継続）か？
│   ├── NO（ON/OFF 切替・複数回処置・連続処置）
│   │   └── ASK: de Chaisemartin & D'Haultfœuille (2020) や
│   │            Callaway, Goodman-Bacon & Sant'Anna (2024) 等の検討を確認
│   └── YES（吸収型・2 値処置）
│       ├── 処置開始時期が全処置自治体で同時（単一コホート）か？
│       │   ├── YES（同時導入 / 2×2 拡張）
│       │   │   └── 静的・動的 TWFE（個体 FE + 時点 FE + 処置水準クラスタ SE）を主推定可
│       │   │       （基準期 e = -1 でイベントスタディ併出力）
│       │   └── NO（段階導入 / staggered adoption）
│       │       ├── 【禁止】単純 TWFE を主推定にしない（参考比較のみ）
│       │       ├── 主推定候補 1: Callaway & Sant'Anna (2021)
│       │       │   （群時点別 ATT(g,t) + never-treated / not-yet-treated 対照 + 影響関数クラスタ SE）
│       │       ├── 主推定候補 2: Sun & Abraham (2021)
│       │       │   （交互作用重み付け IW 推定量 + コホート×相対時点のイベントスタディ）
│       │       ├── 補足候補: Borusyak, Jaravel & Spiess (2024) 代入推定量（efficiency 重視時）
│       │       └── 可能な限り 2 手法以上を併記し、動的効果・事前トレンド・有効コホート変化を確認
└── 未処置群が無い（全員が最終的に処置される）場合
    └── not-yet-treated（または最終コホート処置前期間）へ限定し、識別可能期間を明示
```

## 必須出力チェックリスト

- [ ] **推定方法の選択理由**: 処置コホート表、段階導入判定、TWFE を主推定にしない理由
- [ ] **データ検品連携**: `data-quality-audit` による欠損件数・ゼロ値区別・出典/スナップショット日・箱ひげ図
- [ ] **イベントスタディ図**: `data-visualization` 準拠（基準期 `e = -1`、95% CI、出典・欠損注記フッター）
- [ ] **結果表**: CS / SA / 診断用 TWFE の ATT、クラスタ SE、95% CI、p 値、事前トレンド Wald 検定、有効 $N$・クラスタ数・コホート数
- [ ] **実行ログ**: パッケージ版数・シード・欠損除外推移・推定設定（`execution_log.md`）
- [ ] **留意点の明記**: 相対時点ごとの構成コホート変化（compositional change）、Roth (2022) の事前検定の限界、クラスタ数少数の場合の注意

## 参照ファイル

- 公刊文献・数式・R/Python/Stata 実装ガイド: [`reference.md`](reference.md)
- 再利用可能推定モジュール（NumPy / Pandas / SciPy のみ）: [`examples/did_estimators.py`](examples/did_estimators.py)
