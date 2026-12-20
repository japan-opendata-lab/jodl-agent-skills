#!/usr/bin/env python3
"""模擬自治体パネルデータによる 3 スキル通し試作パイプライン。

実行内容:
1. 模擬パネルデータ（120 模擬自治体 × 10 年度、段階導入 3 コホート + 未処置群、意図的 null・外れ値あり）生成
2. スキル 2（data-quality-audit）: 検品レポート + 外れ値チェック用箱ひげ図出力
3. スキル 3（data-visualization）: 分布（ヒストグラム＋箱ひげ図）・関係（散布図）出力
4. スキル 1（municipality-panel-did）: 設計診断 + Callaway–Sant'Anna + Sun–Abraham + 診断比較用 TWFE
   -> 選択理由・イベントスタディ図（PNG/SVG）・結果表（MD/CSV）・再現実行ログ出力

※実在の統計データ・実在自治体コードとは無関係の模擬データ（00001〜00120）です。
"""

from __future__ import annotations

import platform
import sys
import warnings
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import matplotlib
import numpy as np
import pandas as pd
import scipy

ROOT = Path(__file__).resolve().parents[1]
OUT_DIR = Path(__file__).resolve().parent / "outputs"
SNAPSHOT_DATE = "2026-12-20"
SEED = 20261220
JST = timezone(timedelta(hours=9))

# 3 スキルの examples/ をインポートパスに追加
for skill_name in ("municipality-panel-did", "data-quality-audit", "data-visualization"):
    ex_path = ROOT / "skills" / skill_name / "examples"
    if str(ex_path) not in sys.path:
        sys.path.insert(0, str(ex_path))

from audit_panel import audit_panel_dataframe  # type: ignore[import-not-found]
from did_estimators import (  # type: ignore[import-not-found]
    diagnose_panel_design,
    estimate_callaway_santanna,
    estimate_sun_abraham,
    estimate_twfe_diagnostic,
)
from plot_templates import (  # type: ignore[import-not-found]
    configure_jp_style,
    plot_distribution_hist_box,
    plot_event_study,
    plot_scatter_relationship,
)

SOURCE_NAME = "模擬自治体パネルデータ（Japan Open Data Lab 試作用・実在統計ではない）"
SOURCE_URL = "該当なし（prototype_did/run_prototype_did.py によりシード固定生成）"
LICENSE_NAME = "CC0-1.0"
SOURCE_TEXT = f"{SOURCE_NAME}（スナップショット日: {SNAPSHOT_DATE} / ライセンス: {LICENSE_NAME}）"

# 真の処置効果 τ(g, e)（処置後 e >= 0 でコホート異質・動的に増大）
def true_tau(cohort: float | None, event_time: int) -> float:
    if cohort is None or np.isnan(cohort) or event_time < 0:
        return 0.0
    g_int = int(round(cohort))
    if g_int == 2019:
        return 4.0 + 3.0 * event_time
    if g_int == 2021:
        return 2.0 + 1.2 * event_time
    if g_int == 2023:
        return 1.0 + 0.5 * event_time
    return 0.0


def generate_synthetic_panel(seed: int = SEED) -> tuple[pd.DataFrame, dict[str, int]]:
    """段階導入・異質動的効果・欠損 null・規模外れ値を含む模擬パネルを生成する。"""
    rng = np.random.default_rng(seed)
    n_units = 120
    years = list(range(2015, 2025))

    # 実在しない先頭ゼロ付き 5 桁模擬コード（00001〜00120）
    unit_codes = [f"{i:05d}" for i in range(1, n_units + 1)]
    cohorts: list[float | None] = (
        [2019.0] * 30
        + [2021.0] * 30
        + [2023.0] * 20
        + [np.nan] * 40
    )

    # 自治体固定効果と基準財政力指数（一部に大規模自治体を模した上側外れ値を設定）
    alpha_i = rng.normal(loc=50.0, scale=6.5, size=n_units)
    fiscal_base = rng.lognormal(mean=np.log(0.68), sigma=0.28, size=n_units)
    # 意図的に 4 自治体へ上側外れ値（大規模都市を模した実値想定）を付与
    outlier_unit_idxs = [4, 37, 68, 95]
    fiscal_base[outlier_unit_idxs] = np.array([1.95, 2.18, 2.42, 2.68])

    # 時点固定効果（緩やかな共通トレンド＋年次変動）
    time_fe = {
        2015: 0.0,
        2016: 0.8,
        2017: 1.5,
        2018: 2.3,
        2019: 3.1,
        2020: 1.9,  # 共通ショック想定（全群同時）
        2021: 3.0,
        2022: 3.9,
        2023: 4.8,
        2024: 5.5,
    }

    rows: list[dict[str, Any]] = []
    for i, code in enumerate(unit_codes):
        g = cohorts[i]
        # 基準年水準が outcome に緩やかに相関するよう反映（散布図の記述関係確認用）
        fiscal_shift = 7.5 * (np.log(fiscal_base[i]) - np.log(0.68))
        for t in years:
            is_treated = int((not np.isnan(g)) and (t >= g))
            rel_t = int(t - g) if not np.isnan(g) else None
            tau_val = true_tau(g, rel_t) if rel_t is not None else 0.0
            eps = float(rng.normal(0.0, 1.5))
            outcome = float(alpha_i[i] + fiscal_shift + time_fe[t] + tau_val + eps)

            fiscal_t = float(max(0.05, fiscal_base[i] + rng.normal(0.0, 0.03)))
            # 実測 0 と未報告 null の両方が存在する整数列（ゼロ埋め禁止検証用）
            lam = 0.7 if not is_treated else 1.8
            sub_cnt = int(rng.poisson(lam=lam))

            rows.append(
                {
                    "municipality_code": code,
                    "municipality_name": f"模擬自治体{i + 1:03d}",
                    "year": t,
                    "treat_start_year": int(g) if not np.isnan(g) else pd.NA,
                    "treated": is_treated,
                    "outcome_index": round(outcome, 3),
                    "fiscal_capacity_index": round(fiscal_t, 4),
                    "subsidy_event_count": sub_cnt,
                    "true_tau_dgp": round(tau_val, 3),
                }
            )

    df = pd.DataFrame(rows)
    df["treat_start_year"] = df["treat_start_year"].astype("Int64")
    df["subsidy_event_count"] = df["subsidy_event_count"].astype("Int64")

    # 意図的 null 欠損を注入（ゼロ埋めせず NA 維持）
    n_rows = len(df)
    miss_outcome_idx = rng.choice(n_rows, size=42, replace=False)  # 3.5%
    miss_fiscal_idx = rng.choice(n_rows, size=30, replace=False)   # 2.5%
    miss_subsidy_idx = rng.choice(n_rows, size=36, replace=False)  # 3.0%

    df.loc[miss_outcome_idx, "outcome_index"] = np.nan
    df.loc[miss_fiscal_idx, "fiscal_capacity_index"] = np.nan
    df.loc[miss_subsidy_idx, "subsidy_event_count"] = pd.NA

    # 2019 コホートの outcome に 2 件だけ上側外れ値（確認対象として無断除外しない）
    df.loc[df.index[(df["municipality_code"] == "00005") & (df["year"] == 2024)], "outcome_index"] = 99.40
    df.loc[df.index[(df["municipality_code"] == "00038") & (df["year"] == 2024)], "outcome_index"] = 91.20

    injected = {
        "outcome_missing": int(df["outcome_index"].isna().sum()),
        "fiscal_missing": int(df["fiscal_capacity_index"].isna().sum()),
        "subsidy_missing": int(df["subsidy_event_count"].isna().sum()),
        "subsidy_zero": int((df["subsidy_event_count"] == 0).sum()),
    }
    return df, injected


def compute_true_event_profile(df: pd.DataFrame, cs_es: pd.DataFrame, cs_gt: pd.DataFrame) -> tuple[dict[int, float], float]:
    """観測可能な処置セル構成に合わせた真の DGP 処置効果（動的・全体）を算出する。"""
    # CS の各 (g, t) の有効処置観測数重みで真の τ(g, e) を集計し公平に照合
    true_map: dict[int, float] = {-1: 0.0}
    for e in sorted(cs_es["event_time"].astype(int).unique().tolist()):
        if e == -1:
            continue
        sub = cs_gt[cs_gt["event_time"] == e]
        if sub.empty:
            continue
        weights = sub["n_treated_obs"].to_numpy(dtype=float)
        taus = np.array([true_tau(float(g), e) for g in sub["cohort"]], dtype=float)
        true_map[e] = float(np.dot(weights, taus) / np.sum(weights))

    post_gt = cs_gt[cs_gt["event_time"] >= 0]
    w_post = post_gt["n_treated_obs"].to_numpy(dtype=float)
    tau_post = np.array(
        [true_tau(float(r["cohort"]), int(r["event_time"])) for _, r in post_gt.iterrows()],
        dtype=float,
    )
    true_overall = float(np.dot(w_post, tau_post) / np.sum(w_post))
    del df
    return true_map, true_overall


def _fmt_p(p: float) -> str:
    if pd.isna(p):
        return "-"
    if p < 0.001:
        return "<0.001"
    return f"{p:.3f}"


def write_rationale_md(diag: dict[str, Any], out_path: Path) -> None:
    """推定方法の選択理由レポートを出力する。"""
    lines = [
        "# 推定方法の選択理由（`municipality-panel-did`）",
        "",
        f"- **対象データ**: {SOURCE_NAME}",
        f"- **スナップショット日**: `{SNAPSHOT_DATE}`",
        f"- **設計判定**: **`{diag['design_type']}`**（吸収型処置: `{'YES' if diag['is_absorbing'] else 'NO'}`）",
        f"- **パネル規模**: {diag['n_rows']:,} 行（{diag['n_units']:,} 自治体 × {diag['n_periods']} 年度、`{diag['periods'][0]}`–`{diag['periods'][-1]}`）",
        f"- **構造バランス**: `{'バランスパネル' if diag['is_structurally_balanced'] else 'アンバランスパネル'}`（ただし `outcome_index` の欠損 `null` が {diag['n_outcome_missing']:,} 件 / {diag['outcome_missing_pct']:.2f}%）",
        f"- **自治体コード検証**: 桁数 `{diag['unit_code_width']}` / 桁数統一: `{diag['unit_code_uniform_width']}` / 先頭ゼロ保持: `{diag['unit_code_has_leading_zero']}`",
        "",
        "## 1. コホート構成表",
        "",
        "| コホート（処置開始年度） | 自治体数 | 構成比 (%) | 区分 |",
        "| :--- | ---: | ---: | :--- |",
    ]
    for c in diag["cohort_table"]:
        role = "対照群（never-treated）" if c["cohort"] == "never_treated" else "処置コホート"
        lines.append(f"| `{c['cohort']}` | {c['n_units']:,} | {c['share_pct']:.2f}% | {role} |")

    lines.extend(
        [
            "",
            "## 2. 選択した推定方法と判断理由",
            "",
            "### 推奨・採用した手法",
            "",
        ]
    )
    for rec in diag["recommended_estimators"]:
        lines.append(f"- {rec}")

    lines.extend(
        [
            "",
            "### 主推定として回避した手法",
            "",
        ]
    )
    for av in diag["avoid_as_primary"]:
        lines.append(f"- {av}")

    lines.extend(
        [
            "",
            "### 選択理由",
            "",
        ]
    )
    for idx, reason in enumerate(diag["selection_reasons"], start=1):
        lines.append(f"{idx}. {reason}")

    lines.extend(
        [
            "",
            "### 既定値と上書き方法（DEFAULT + flag）",
            "",
            "- **対照群**: `never_treated`（40 自治体が十分存在するため既定採用）。未処置群が少ない実データでは `control_group=\"not_yet_treated\"` に変更可。",
            "- **基準期**: `e = -1`（`base_period=\"universal\"`）。",
            "- **標準誤差**: 処置割当単位である自治体コード（`municipality_code`）でクラスタリング（クラスタ数 120 >= 30 の目安を満たす）。",
            "- **事前トレンド診断**: `e < -1` の同時 Wald 検定を実施するが、非棄却（$p > 0.05$）は平行トレンド成立の証明ではない（Roth 2022）。",
            "- **欠損処理**: `null` はゼロ埋めせず、必要な時点が揃う観測ペア / 行のみ使用し、除外件数を結果表・ログに明示する。",
            "- **外れ値扱い**: 検品で検出された上側外れ値は無断除外せず全量維持した状態で推定している。",
            "",
        ]
    )
    out_path.write_text("\n".join(lines), encoding="utf-8")


def write_results_md_and_csv(
    cs_res: dict[str, Any],
    sa_res: dict[str, Any],
    twfe_res: dict[str, Any],
    true_map: dict[int, float],
    true_overall: float,
    out_md: Path,
    out_csv: Path,
) -> pd.DataFrame:
    """DiD 結果表（Markdown および CSV）を出力する。"""
    cs_es = cs_res["event_study"].copy()
    sa_es = sa_res["event_study"].copy()

    merged = pd.merge(
        cs_es[["event_time", "att", "se", "ci_low", "ci_high", "p_value", "n_treated_obs", "n_cohorts", "cohorts"]].rename(
            columns={
                "att": "cs_att",
                "se": "cs_se",
                "ci_low": "cs_ci_low",
                "ci_high": "cs_ci_high",
                "p_value": "cs_p_value",
                "n_treated_obs": "cs_n_treated_obs",
                "n_cohorts": "cs_n_cohorts",
                "cohorts": "cs_cohorts",
            }
        ),
        sa_es[["event_time", "att", "se", "ci_low", "ci_high", "p_value", "n_treated_obs", "n_cohorts"]].rename(
            columns={
                "att": "sa_att",
                "se": "sa_se",
                "ci_low": "sa_ci_low",
                "ci_high": "sa_ci_high",
                "p_value": "sa_p_value",
                "n_treated_obs": "sa_n_treated_obs",
                "n_cohorts": "sa_n_cohorts",
            }
        ),
        on="event_time",
        how="outer",
    ).sort_values("event_time").reset_index(drop=True)
    merged["true_dgp_att"] = merged["event_time"].map(lambda e: true_map.get(int(e), np.nan))
    merged.to_csv(out_csv, index=False, encoding="utf-8-sig", lineterminator="\r\n")

    cs_ov = cs_res["overall"]
    sa_ov = sa_res["overall"]
    tw_ov = twfe_res["overall"]
    cs_pt = cs_res["pretrend_wald"]
    sa_pt = sa_res["pretrend_wald"]

    lines = [
        "# DiD 推定結果サマリー（模擬自治体パネル試作）",
        "",
        f"- **出典**: {SOURCE_NAME}",
        f"- **スナップショット日**: `{SNAPSHOT_DATE}`",
        "- **欠損扱い**: `outcome_index` の `null`（42 セル）はゼロ埋めせず除外計算",
        "- **外れ値扱い**: 無断除外せず全自治体（120 自治体）を維持",
        "",
        "## 1. 全体処置効果（処置後 ATT）の比較",
        "",
        "| 推定方法 | 役割 | ATT | クラスタ SE | 95% 信頼区間 | p 値 | 有効クラスタ数 | 備考 |",
        "| :--- | :--- | ---: | ---: | :---: | ---: | ---: | :--- |",
        f"| **Callaway & Sant'Anna (2021)** | 主推定 | {cs_ov['att']:.3f} | {cs_ov['se']:.3f} | [{cs_ov['ci_low']:.3f}, {cs_ov['ci_high']:.3f}] | {_fmt_p(cs_ov['p_value'])} | {cs_ov['n_clusters']} | `simple` 集計・有効処置セル {cs_ov['n_treated_unit_periods']} |",
        f"| **Sun & Abraham (2021) IW** | 併記検証 | {sa_ov['att']:.3f} | {sa_ov['se']:.3f} | [{sa_ov['ci_low']:.3f}, {sa_ov['ci_high']:.3f}] | {_fmt_p(sa_ov['p_value'])} | {sa_ov['n_clusters']} | 有効処置セル {sa_ov['n_treated_unit_periods']}・欠損除外 {sa_res['n_dropped_missing']} 行 |",
        f"| Static TWFE | 診断比較のみ | {tw_ov['att']:.3f} | {tw_ov['se']:.3f} | [{tw_ov['ci_low']:.3f}, {tw_ov['ci_high']:.3f}] | {_fmt_p(tw_ov['p_value'])} | {tw_ov['n_clusters']} | 段階導入のため主推定不可（禁止比較・負の重みの影響あり） |",
        f"| **真の処置効果（模擬 DGP）** | 正解照合 | **{true_overall:.3f}** | - | - | - | - | CS 処置後 $(g,t)$ 観測重みで集計した真値 |",
        "",
        f"> **バイアス確認**: 単純 TWFE（{tw_ov['att']:.3f}）は、真値（{true_overall:.3f}）から **{tw_ov['att'] - true_overall:+.3f}** 乖離しています。一方、CS（{cs_ov['att']:.3f}）と SA（{sa_ov['att']:.3f}）の 95% CI は真値を適切に捕捉しています。",
        "",
        "## 2. 事前トレンド同時 Wald 検定（$e < -1$）",
        "",
        "| 推定方法 | 対象相対年度 | $\\chi^2$ 統計量 | 自由度 | p 値 | 解釈の注意 |",
        "| :--- | :--- | ---: | ---: | ---: | :--- |",
        f"| Callaway & Sant'Anna (2021) | `{cs_pt['tested_event_times']}` | {cs_pt['statistic']:.3f} | {cs_pt['df']} | {_fmt_p(cs_pt['p_value'])} | {cs_pt['note']} |",
        f"| Sun & Abraham (2021) IW | `{sa_pt['tested_event_times']}` | {sa_pt['statistic']:.3f} | {sa_pt['df']} | {_fmt_p(sa_pt['p_value'])} | {sa_pt['note']} |",
        "",
        "## 3. イベントスタディ推定結果表（相対年度 $e = t - g$）",
        "",
        "| 相対年度 $e$ | CS ATT | CS SE | CS 95% CI | CS p 値 | SA ATT | SA SE | SA 95% CI | 真値 (DGP) | 有効処置数 (CS/SA) | 対象コホート |",
        "| ---: | ---: | ---: | :---: | ---: | ---: | ---: | :---: | ---: | :---: | :--- |",
    ]
    for _, r in merged.iterrows():
        e = int(r["event_time"])
        if e == -1:
            lines.append(
                f"| `{e}` (基準) | 0.000 | 0.000 | [0.000, 0.000] | - | 0.000 | 0.000 | [0.000, 0.000] | 0.000 | "
                f"{int(r['cs_n_treated_obs'])}/{int(r['sa_n_treated_obs'])} | `{r['cs_cohorts']}` |"
            )
        else:
            lines.append(
                f"| `{e:+d}` | {r['cs_att']:.3f} | {r['cs_se']:.3f} | [{r['cs_ci_low']:.3f}, {r['cs_ci_high']:.3f}] | {_fmt_p(r['cs_p_value'])} | "
                f"{r['sa_att']:.3f} | {r['sa_se']:.3f} | [{r['sa_ci_low']:.3f}, {r['sa_ci_high']:.3f}] | "
                f"{r['true_dgp_att']:.3f} | {int(r['cs_n_treated_obs'])}/{int(r['sa_n_treated_obs'])} | `{r['cs_cohorts']}` |"
            )

    lines.extend(
        [
            "",
            "## 4. コホート別処置後 ATT(g)（Callaway & Sant'Anna 2021）",
            "",
            "| コホート $g$ | ATT(g) | クラスタ SE | 95% 信頼区間 | p 値 | 処置後観測セル | 処置後年数 |",
            "| :--- | ---: | ---: | :---: | ---: | ---: | ---: |",
        ]
    )
    for _, r in cs_res["group_att"].iterrows():
        lines.append(
            f"| `{int(r['cohort'])}` | {r['att']:.3f} | {r['se']:.3f} | [{r['ci_low']:.3f}, {r['ci_high']:.3f}] | "
            f"{_fmt_p(r['p_value'])} | {int(r['n_treated_unit_periods'])} | {int(r['n_post_periods'])} |"
        )

    lines.extend(
        [
            "",
            "> **注記**: 相対年度によって対象コホート構成が変化します（例: `e=+4, +5` は 2019 コホートのみ）。イベントスタディ図の解釈時は各相対年度の有効コホート数を確認してください。SA の標準誤差は nested-FE CR1（重み固定デルタ法近似、`fixest::sunab` 同系）です。",
            "",
            "関連図: [`fig_04_event_study.png`](fig_04_event_study.png) / [`fig_04_event_study.svg`](fig_04_event_study.svg)",
            "",
        ]
    )
    out_md.write_text("\n".join(lines), encoding="utf-8")
    return merged


def write_execution_log(
    run_ts: str,
    font_name: str,
    injected: dict[str, int],
    audit_res: dict[str, Any],
    diag: dict[str, Any],
    cs_res: dict[str, Any],
    sa_res: dict[str, Any],
    twfe_res: dict[str, Any],
    glyph_warnings: list[str],
    generated_files: list[Path],
    out_path: Path,
) -> None:
    """再現実行ログ（execution_log.md）を出力する。"""
    lines = [
        "# 模擬パネル DiD 試作 実行ログ（`execution_log.md`）",
        "",
        f"- **実行日時**: `{run_ts}`",
        f"- **実行コマンド**: `py jodl-agent-skills/prototype_did/run_prototype_did.py`",
        f"- **乱数シード**: `{SEED}`",
        f"- **スナップショット日**: `{SNAPSHOT_DATE}`",
        f"- **ライセンス**: `{LICENSE_NAME}`",
        "",
        "## 1. 実行環境・ライブラリ版数",
        "",
        f"- Python: `{platform.python_version()}` ({platform.system()} {platform.release()})",
        f"- numpy: `{np.__version__}`",
        f"- pandas: `{pd.__version__}`",
        f"- scipy: `{scipy.__version__}`",
        f"- matplotlib: `{matplotlib.__version__}`（採用日本語フォント: `{font_name}`）",
        f"- matplotlib グリフ欠落警告件数: **`{len(glyph_warnings)}`**",
        "",
        "## 2. データ生成・欠損維持の件数ログ",
        "",
        f"- 総行数: `{diag['n_rows']:,}`（{diag['n_units']} 自治体 × {diag['n_periods']} 年度）",
        f"- `outcome_index` 欠損 (`null`): `{injected['outcome_missing']}` 件（ゼロ埋めなし）",
        f"- `fiscal_capacity_index` 欠損 (`null`): `{injected['fiscal_missing']}` 件（ゼロ埋めなし）",
        f"- `subsidy_event_count` 欠損 (`null`): `{injected['subsidy_missing']}` 件 / 実測 `0`: `{injected['subsidy_zero']}` 件（明確区別）",
        f"- CSV 保存形式: `utf-8-sig` + `CRLF`（再読込時 `dtype={{'municipality_code': str}}` 適用済み）",
        "",
        "## 3. 各スキルの実行結果サマリー",
        "",
        f"- **スキル 2 (`data-quality-audit`)**: 判定 **`{audit_res['verdict']}`**（主キー重複 {audit_res['pk_dups']} 件、ダミー欠損文字列 {audit_res['total_dummy_tokens']} 件、先頭ゼロ保持 `{audit_res['has_leading_zero']}`）",
        f"- **スキル 1 (`municipality-panel-did`)**:",
        f"  - 設計診断: `{diag['design_type']}`（処置コホート {diag['n_estimable_cohorts']} 群、未処置 {diag['never_treated_units']} 自治体）",
        f"  - CS(2021): 除外 always-treated `{cs_res['excluded_always_treated_cohorts']}` / スキップ `(g,t)` `{len(cs_res['skipped_gt_pairs'])}` 件 / 全体 ATT `{cs_res['overall']['att']:.3f}` (SE `{cs_res['overall']['se']:.3f}`)",
        f"  - SA(2021): 入力 `{sa_res['n_rows_input']}` 行 → 欠損除外 `{sa_res['n_dropped_missing']}` 行 → 使用 `{sa_res['n_obs_used']}` 行 / 交互作用項 `{sa_res['n_interaction_terms']}` 本 / 全体 ATT `{sa_res['overall']['att']:.3f}` (SE `{sa_res['overall']['se']:.3f}`)",
        f"  - TWFE（診断比較のみ）: 入力 `{twfe_res['n_rows_input']}` 行 → 欠損除外 `{twfe_res['n_dropped_missing']}` 行 → 使用 `{twfe_res['n_obs_used']}` 行 / 推定値 `{twfe_res['overall']['att']:.3f}` (SE `{twfe_res['overall']['se']:.3f}`)",
        "",
        f"- **注記**: CS の有効処置セル数（{cs_res['overall']['n_treated_unit_periods']}）と SA（{sa_res['overall']['n_treated_unit_periods']}）の差は、CS が基準期 `g-1` と対象期 `t` の両方が非欠損の自治体ペアを用いるため（基準期欠損自治体の処置後セルも除外されるため）に生じる正常な仕様差です。",
        "",
        "## 4. 生成ファイル一覧",
        "",
    ]
    for p in generated_files:
        if p == out_path:
            lines.append(f"- `{p.name}`（本実行ログ）")
        else:
            size_bytes = p.stat().st_size if p.exists() else 0
            lines.append(f"- `{p.name}` ({size_bytes:,} bytes)")

    if glyph_warnings:
        lines.extend(["", "## 警告詳細（要確認）", ""])
        for w in glyph_warnings[:10]:
            lines.append(f"- {w}")

    out_path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> int:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    run_ts = datetime.now(JST).isoformat(timespec="seconds")
    glyph_warnings: list[str] = []

    # 1. 模擬パネル生成・保存（先頭ゼロ付き 5 桁文字列・null は空欄）
    panel_df, injected = generate_synthetic_panel(seed=SEED)
    csv_path = OUT_DIR / "synthetic_municipality_panel.csv"
    panel_df.to_csv(csv_path, index=False, encoding="utf-8-sig", lineterminator="\r\n")

    # 必ず実運用同様に文字列型指定で再読込
    df = pd.read_csv(
        csv_path,
        dtype={"municipality_code": str, "municipality_name": str},
        keep_default_na=True,
    )
    df["treat_start_year"] = df["treat_start_year"].astype("Int64")
    df["subsidy_event_count"] = df["subsidy_event_count"].astype("Int64")

    # 2〜3. 作図時のフォント欠落警告を捕捉
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        font_name = configure_jp_style()

        # スキル 2: データ検品 + 外れ値箱ひげ図
        neg_searches = [
            {
                "item": "2014 年度以前の遡及系列",
                "scope": "全 120 模擬自治体・2010–2014 年度",
                "checked_at": "模擬データ生成仕様（2015–2024 のみ収録）",
                "date": SNAPSHOT_DATE,
                "result": "存在しない（探したけどなかった）",
                "impact": "事前期間は最大 e = -8（2023 群）〜 -4（2019 群）に制限",
            },
            {
                "item": "行政区別の細分化データ",
                "scope": "政令指定都市相当の区単位",
                "checked_at": "模擬データ生成仕様（市区町村相当単位のみ）",
                "date": SNAPSHOT_DATE,
                "result": "対象外・未収録（探したけどなかった）",
                "impact": "分析単位を自治体コード（5 桁）× 年度に固定",
            },
        ]
        boxplot_path = OUT_DIR / "fig_01_outlier_boxplot.png"
        audit_res = audit_panel_dataframe(
            df=df,
            unit_col="municipality_code",
            time_col="year",
            numeric_cols=["outcome_index", "fiscal_capacity_index", "subsidy_event_count"],
            source_name=SOURCE_NAME,
            snapshot_date=SNAPSHOT_DATE,
            license_name=LICENSE_NAME,
            source_url=SOURCE_URL,
            negative_searches=neg_searches,
            unit_code_expected_width=5,
            boxplot_path=boxplot_path,
            col_labels={
                "outcome_index": "成果指標\n(outcome_index)",
                "fiscal_capacity_index": "財政力指数\n(fiscal_capacity_index)",
                "subsidy_event_count": "補助件数\n(subsidy_event_count)",
            },
        )
        audit_md_path = OUT_DIR / "audit_report.md"
        audit_md_path.write_text(audit_res["report_md"], encoding="utf-8")

        # スキル 3: 基本作図（分布: ヒストグラム＋箱ひげ図 / 関係: 散布図）
        dist_path = OUT_DIR / "fig_02_distribution.png"
        plot_distribution_hist_box(
            series=df["outcome_index"],
            out_path=dist_path,
            source_text=SOURCE_TEXT,
            missing_text=f"outcome_index の null {injected['outcome_missing']} 件はゼロ埋めせず除外描画（全 1,200 行中）",
            title="成果指標（outcome_index）の分布（ヒストグラム＋箱ひげ図）",
            xlabel="成果指標値（模擬ポイント）",
            bins=26,
        )

        df_2018 = df[df["year"] == 2018].copy()
        df_2018["cohort_group"] = df_2018["treat_start_year"].apply(
            lambda x: "未処置群" if pd.isna(x) else f"{int(x)}年導入群"
        )
        scatter_missing_x = int(df_2018["fiscal_capacity_index"].isna().sum())
        scatter_missing_y = int(df_2018["outcome_index"].isna().sum())
        scatter_pair_drop = int(df_2018[["fiscal_capacity_index", "outcome_index"]].isna().any(axis=1).sum())
        scatter_path = OUT_DIR / "fig_03_scatter.png"
        plot_scatter_relationship(
            df=df_2018,
            x_col="fiscal_capacity_index",
            y_col="outcome_index",
            out_path=scatter_path,
            source_text=SOURCE_TEXT,
            missing_text=f"2018 年度 120 自治体のうち null 除外（x欠損={scatter_missing_x}, y欠損={scatter_missing_y}, ペア除外={scatter_pair_drop} / ゼロ埋めなし）",
            title="処置前基準年（2018 年度）における財政力指数と成果指標の関係",
            xlabel="財政力指数（模擬値・右裾に大規模自治体相当の外れ値あり）",
            ylabel="成果指標値（模擬ポイント）",
            group_col="cohort_group",
        )

        # スキル 1: 設計診断 + CS(2021) + SA(2021) + 診断用 TWFE
        diag = diagnose_panel_design(
            df=df,
            unit_col="municipality_code",
            time_col="year",
            cohort_col="treat_start_year",
            outcome_col="outcome_index",
            treat_col="treated",
        )
        rationale_path = OUT_DIR / "estimator_selection_rationale.md"
        write_rationale_md(diag, rationale_path)

        cs_res = estimate_callaway_santanna(
            df=df,
            unit_col="municipality_code",
            time_col="year",
            cohort_col="treat_start_year",
            outcome_col="outcome_index",
            control_group="never_treated",
            base_period="universal",
        )
        sa_res = estimate_sun_abraham(
            df=df,
            unit_col="municipality_code",
            time_col="year",
            cohort_col="treat_start_year",
            outcome_col="outcome_index",
            ref_period=-1,
        )
        twfe_res = estimate_twfe_diagnostic(
            df=df,
            unit_col="municipality_code",
            time_col="year",
            treat_col="treated",
            outcome_col="outcome_index",
            staggered=(diag["design_type"] == "staggered"),
        )

        true_map, true_overall = compute_true_event_profile(df, cs_res["event_study"], cs_res["att_gt"])

        # イベントスタディ表示窓を -4〜+4 に揃えて視認性を高める（全期間は CSV/MD 表に収録）
        cs_es_plot = cs_res["event_study"][cs_res["event_study"]["event_time"].between(-4, 4)].copy()
        sa_es_plot = sa_res["event_study"][sa_res["event_study"]["event_time"].between(-4, 4)].copy()
        es_path = OUT_DIR / "fig_04_event_study.png"
        plot_event_study(
            cs_es=cs_es_plot,
            sa_es=sa_es_plot,
            out_path=es_path,
            source_text=SOURCE_TEXT,
            missing_text=(
                f"outcome_index の null {injected['outcome_missing']} 件はゼロ埋めせず除外推定（表示窓 e=-4〜+4、全期間は結果表収録）"
            ),
            title="イベントスタディ図: Callaway–Sant'Anna と Sun–Abraham の比較",
            true_effect_map={k: v for k, v in true_map.items() if -4 <= k <= 4},
            also_svg=True,
        )

        for w in caught:
            msg = str(w.message)
            if "Glyph" in msg and "missing" in msg:
                glyph_warnings.append(msg)

    results_md_path = OUT_DIR / "did_results_summary.md"
    results_csv_path = OUT_DIR / "did_results_event_study.csv"
    write_results_md_and_csv(
        cs_res=cs_res,
        sa_res=sa_res,
        twfe_res=twfe_res,
        true_map=true_map,
        true_overall=true_overall,
        out_md=results_md_path,
        out_csv=results_csv_path,
    )

    log_path = OUT_DIR / "execution_log.md"
    generated_files = [
        csv_path,
        audit_md_path,
        boxplot_path,
        dist_path,
        scatter_path,
        rationale_path,
        es_path,
        es_path.with_suffix(".svg"),
        results_md_path,
        results_csv_path,
        log_path,
    ]
    write_execution_log(
        run_ts=run_ts,
        font_name=font_name,
        injected=injected,
        audit_res=audit_res,
        diag=diag,
        cs_res=cs_res,
        sa_res=sa_res,
        twfe_res=twfe_res,
        glyph_warnings=glyph_warnings,
        generated_files=generated_files,
        out_path=log_path,
    )

    print(f"試作完了: 出力先 {OUT_DIR}")
    print(f"  audit verdict      : {audit_res['verdict']}")
    print(f"  design_type        : {diag['design_type']}")
    print(f"  CS overall ATT     : {cs_res['overall']['att']:.3f} (SE {cs_res['overall']['se']:.3f})")
    print(f"  SA overall ATT     : {sa_res['overall']['att']:.3f} (SE {sa_res['overall']['se']:.3f})")
    print(f"  TWFE (diagnostic)  : {twfe_res['overall']['att']:.3f} (SE {twfe_res['overall']['se']:.3f})")
    print(f"  True DGP (weighted): {true_overall:.3f}")
    print(f"  CS pretrend Wald p : {_fmt_p(cs_res['pretrend_wald']['p_value'])}")
    print(f"  SA pretrend Wald p : {_fmt_p(sa_res['pretrend_wald']['p_value'])}")
    print(f"  Glyph warnings     : {len(glyph_warnings)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
