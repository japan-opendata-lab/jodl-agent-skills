# 模擬パネル DiD 試作 実行ログ（`execution_log.md`）

- **実行日時**: `2026-12-20T20:11:27+09:00`
- **実行コマンド**: `py jodl-agent-skills/prototype_did/run_prototype_did.py`
- **乱数シード**: `20261220`
- **スナップショット日**: `2026-12-20`
- **ライセンス**: `CC0-1.0`

## 1. 実行環境・ライブラリ版数

- Python: `3.14.2` (Windows 11)
- numpy: `2.4.6`
- pandas: `2.3.3`
- scipy: `1.17.1`
- matplotlib: `3.11.2`（採用日本語フォント: `BIZ UDPGothic`）
- matplotlib グリフ欠落警告件数: **`0`**

## 2. データ生成・欠損維持の件数ログ

- 総行数: `1,200`（120 自治体 × 10 年度）
- `outcome_index` 欠損 (`null`): `42` 件（ゼロ埋めなし）
- `fiscal_capacity_index` 欠損 (`null`): `30` 件（ゼロ埋めなし）
- `subsidy_event_count` 欠損 (`null`): `36` 件 / 実測 `0`: `518` 件（明確区別）
- CSV 保存形式: `utf-8-sig` + `CRLF`（再読込時 `dtype={'municipality_code': str}` 適用済み）

## 3. 各スキルの実行結果サマリー

- **スキル 2 (`data-quality-audit`)**: 判定 **`WARN`**（主キー重複 0 件、ダミー欠損文字列 0 件、先頭ゼロ保持 `True`）
- **スキル 1 (`municipality-panel-did`)**:
  - 設計診断: `staggered`（処置コホート 3 群、未処置 40 自治体）
  - CS(2021): 除外 always-treated `[]` / スキップ `(g,t)` `0` 件 / 全体 ATT `7.493` (SE `0.560`)
  - SA(2021): 入力 `1200` 行 → 欠損除外 `42` 行 → 使用 `1158` 行 / 交互作用項 `27` 本 / 全体 ATT `7.603` (SE `0.299`)
  - TWFE（診断比較のみ）: 入力 `1200` 行 → 欠損除外 `42` 行 → 使用 `1158` 行 / 推定値 `4.733` (SE `0.413`)

- **注記**: CS の有効処置セル数（313）と SA（329）の差は、CS が基準期 `g-1` と対象期 `t` の両方が非欠損の自治体ペアを用いるため（基準期欠損自治体の処置後セルも除外されるため）に生じる正常な仕様差です。

## 4. 生成ファイル一覧

- `synthetic_municipality_panel.csv` (67,505 bytes)
- `audit_report.md` (4,218 bytes)
- `fig_01_outlier_boxplot.png` (253,647 bytes)
- `fig_02_distribution.png` (205,378 bytes)
- `fig_03_scatter.png` (308,470 bytes)
- `estimator_selection_rationale.md` (2,781 bytes)
- `fig_04_event_study.png` (307,664 bytes)
- `fig_04_event_study.svg` (29,157 bytes)
- `did_results_summary.md` (4,881 bytes)
- `did_results_event_study.csv` (3,008 bytes)
- `execution_log.md`（本実行ログ）
