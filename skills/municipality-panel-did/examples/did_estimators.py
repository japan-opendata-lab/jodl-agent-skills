"""自治体パネル向け差の差法（DiD）推定モジュール。

NumPy / Pandas / SciPy のみで動作する、公表済み標準手法の参照実装:
- パネル設計診断（同時導入 / 段階導入 / 非吸収型 / 欠損状況 / 推奨推定量）
- Callaway & Sant'Anna (2021): 群時点別 ATT(g,t) + 完全影響スコアによる自治体クラスタ SE
- Sun & Abraham (2021): 交互作用重み付け（IW）推定量 + nested-FE CR1 自治体クラスタ SE
- 静的 TWFE（段階導入時は診断比較専用）

注意:
- 欠損値は絶対にゼロ埋めせず、必要な観測が揃うペア / 行のみを明示カウントして用いる。
- 自治体コード（unit_col）は先頭ゼロ保持のため文字列型で扱う。
"""

from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd
from scipy import stats


def _wald_chi2(theta: np.ndarray, cov: np.ndarray) -> dict[str, Any]:
    """事前トレンド同時 Wald 検定（擬似逆行列・ランク自動判定）を実行する。"""
    k = int(theta.size)
    if k == 0:
        return {
            "statistic": np.nan,
            "df": 0,
            "p_value": np.nan,
            "note": "事前期間（e < -1）の推定可能時点が存在しないため未実施。",
        }
    eigvals = np.linalg.eigvalsh(0.5 * (cov + cov.T))
    tol = max(1e-12, float(np.max(np.abs(eigvals))) * 1e-10) if eigvals.size else 1e-12
    rank = int(np.sum(eigvals > tol))
    if rank == 0:
        return {
            "statistic": np.nan,
            "df": 0,
            "p_value": np.nan,
            "note": "共分散行列がゼロランクのため未実施。",
        }
    cov_pinv = np.linalg.pinv(cov, rcond=1e-10)
    stat = float(theta.T @ cov_pinv @ theta)
    stat = max(stat, 0.0)
    p_val = float(1.0 - stats.chi2.cdf(stat, df=rank))
    return {
        "statistic": stat,
        "df": rank,
        "p_value": p_val,
        "note": "非棄却（p > 0.05）は平行トレンド成立の証明ではない（Roth 2022）。",
    }


def _check_panel_keys(df: pd.DataFrame, unit_col: str, time_col: str) -> None:
    """(unit_col, time_col) の主キー一意性と欠損不在を確認する。"""
    if df[unit_col].isna().any() or df[time_col].isna().any():
        raise ValueError(f"主キー列（{unit_col}, {time_col}）に欠損が含まれています。")
    dup_count = int(df.duplicated(subset=[unit_col, time_col]).sum())
    if dup_count > 0:
        raise ValueError(f"主キー（{unit_col}, {time_col}）に重複が {dup_count} 件あります。")


def _prepare_unit_cohort(df: pd.DataFrame, unit_col: str, cohort_col: str) -> pd.Series:
    """各自治体の処置開始時点 G_i が時間不変であることを検証し返す。"""
    nunique = df.groupby(unit_col, dropna=False)[cohort_col].nunique(dropna=False)
    bad = nunique[nunique > 1]
    if not bad.empty:
        sample = ", ".join(map(str, bad.index[:5].tolist()))
        raise ValueError(
            f"同一自治体内で {cohort_col} が複数値を持っています（例: {sample}）。"
        )
    return df.groupby(unit_col)[cohort_col].first()


def _check_absorbing_treatment(
    df: pd.DataFrame,
    unit_col: str,
    time_col: str,
    treat_col: str,
) -> bool:
    """2 値処置変数が吸収型（1→0 への復帰がない）かを判定する。"""
    ordered = df.sort_values([unit_col, time_col])
    non_null = ordered[ordered[treat_col].notna()].copy()
    if non_null.empty:
        return True
    vals = non_null[treat_col].astype(float)
    if not np.all(np.isin(vals.to_numpy(), [0.0, 1.0])):
        return False
    diffs = non_null.groupby(unit_col)[treat_col].diff()
    return bool((diffs < 0).sum() == 0)


def diagnose_panel_design(
    df: pd.DataFrame,
    unit_col: str,
    time_col: str,
    cohort_col: str,
    outcome_col: str,
    treat_col: str | None = None,
) -> dict[str, Any]:
    """パネル構造・処置時期のずれ・欠損状況を診断し、推定方法の選択理由を返す。"""
    _check_panel_keys(df, unit_col, time_col)
    unit_cohort = _prepare_unit_cohort(df, unit_col, cohort_col)

    work = df.copy()
    work[unit_col] = work[unit_col].astype(str)
    times = sorted(pd.unique(work[time_col]).tolist())
    n_units = int(unit_cohort.shape[0])
    n_periods = len(times)
    expected_cells = n_units * n_periods
    n_rows = int(len(work))

    n_outcome_missing = int(work[outcome_col].isna().sum())
    cohort_counts = (
        unit_cohort.value_counts(dropna=False)
        .sort_index(na_position="last")
        .to_dict()
    )
    treated_cohorts = sorted(
        [float(g) for g in unit_cohort.dropna().unique().tolist()]
    )
    never_treated_units = int(unit_cohort.isna().sum())
    min_time = min(times)
    always_treated_cohorts = [g for g in treated_cohorts if g <= min_time]
    estimable_cohorts = [g for g in treated_cohorts if g > min_time]

    is_absorbing = True
    if treat_col is not None and treat_col in work.columns:
        is_absorbing = _check_absorbing_treatment(work, unit_col, time_col, treat_col)

    if not is_absorbing:
        design_type = "non_absorbing_or_continuous"
        recommended = [
            "de Chaisemartin & D'Haultfœuille (2020) または連続処置 DiD（ASK: ユーザー確認必須）"
        ]
        avoid = ["単純 TWFE", "吸収型前提の Callaway–Sant'Anna / Sun–Abraham の無条件適用"]
        reasons = [
            "処置変数が ON/OFF 切替または非 2 値（連続値）であり、吸収型処置の前提を満たさない。",
            "標準的な段階導入 DiD 推定量を無条件に当てはめず、処置定義と推定手法をユーザーに確認する。",
        ]
    elif len(estimable_cohorts) == 0:
        design_type = "no_estimable_treatment"
        recommended = ["記述統計・欠損点検のみ（DiD 推定不可）"]
        avoid = ["TWFE"]
        reasons = ["基準前期を持つ処置コホートが存在しない。"]
    elif len(estimable_cohorts) == 1:
        design_type = "simultaneous"
        recommended = [
            "TWFE（個体 FE + 時点 FE + 自治体クラスタ SE）",
            "イベントスタディ（基準期 e = -1）",
        ]
        avoid = ["対照群やクラスタ数の確認なしでの解釈"]
        reasons = [
            f"処置開始時点が単一コホート（{estimable_cohorts[0]:g}）であり、同時導入（2×2 拡張）に該当する。",
        ]
    else:
        design_type = "staggered"
        recommended = [
            "Callaway & Sant'Anna (2021)（主推定: 群時点別 ATT(g,t) + 影響関数クラスタ SE）",
            "Sun & Abraham (2021)（併記検証: 交互作用重み付け IW 推定量）",
        ]
        avoid = ["単純 TWFE の主推定化（診断比較のみに限定）"]
        reasons = [
            f"吸収型処置の開始時期が {len(estimable_cohorts)} コホート（{', '.join(f'{g:g}' for g in estimable_cohorts)}）にずれる段階導入パネルである。",
            "段階導入で処置効果が動的・コホート異質な場合、単純 TWFE は既処置群を対照群に含める禁止比較や負の重みを生み、バイアスを発生させる（Goodman-Bacon 2021）。",
            "したがって Callaway & Sant'Anna (2021) を主推定とし、Sun & Abraham (2021) を併記して推定値の頑健性を確認する。",
        ]

    # 文字列型・先頭ゼロ確認
    unit_strs = work[unit_col].astype(str)
    has_leading_zero = bool(unit_strs.str.startswith("0").any())
    uniform_width = int(unit_strs.str.len().nunique()) == 1
    code_width = int(unit_strs.str.len().mode().iloc[0]) if not unit_strs.empty else 0

    cohort_table = [
        {
            "cohort": "never_treated" if pd.isna(k) else f"{float(k):g}",
            "n_units": int(v),
            "share_pct": round(100.0 * int(v) / n_units, 2),
        }
        for k, v in cohort_counts.items()
    ]

    return {
        "design_type": design_type,
        "is_absorbing": is_absorbing,
        "n_rows": n_rows,
        "n_units": n_units,
        "n_periods": n_periods,
        "expected_balanced_cells": expected_cells,
        "is_structurally_balanced": (n_rows == expected_cells),
        "periods": times,
        "n_outcome_missing": n_outcome_missing,
        "outcome_missing_pct": round(100.0 * n_outcome_missing / n_rows, 2) if n_rows else 0.0,
        "n_estimable_cohorts": len(estimable_cohorts),
        "estimable_cohorts": estimable_cohorts,
        "always_treated_cohorts": always_treated_cohorts,
        "never_treated_units": never_treated_units,
        "cohort_table": cohort_table,
        "unit_code_width": code_width,
        "unit_code_uniform_width": uniform_width,
        "unit_code_has_leading_zero": has_leading_zero,
        "recommended_estimators": recommended,
        "avoid_as_primary": avoid,
        "selection_reasons": reasons,
    }


def _summarize_from_if(
    estimate: float,
    psi_col: np.ndarray,
    n_units: int,
    alpha: float = 0.05,
) -> dict[str, float]:
    """総和スケール影響スコアからクラスタ SE・95% CI・両側 p 値を計算する。"""
    dof_factor = n_units / (n_units - 1) if n_units > 1 else 1.0
    var = float(dof_factor * np.dot(psi_col, psi_col))
    se = float(np.sqrt(max(var, 0.0)))
    z_crit = float(stats.norm.ppf(1.0 - alpha / 2.0))
    if se > 0.0:
        z_stat = float(estimate / se)
        p_val = float(2.0 * (1.0 - stats.norm.cdf(abs(z_stat))))
    else:
        z_stat = np.nan
        p_val = np.nan
    return {
        "att": float(estimate),
        "se": se,
        "ci_low": float(estimate - z_crit * se),
        "ci_high": float(estimate + z_crit * se),
        "z_stat": z_stat,
        "p_value": p_val,
    }


def estimate_callaway_santanna(
    df: pd.DataFrame,
    unit_col: str,
    time_col: str,
    cohort_col: str,
    outcome_col: str,
    control_group: str = "never_treated",
    base_period: str = "universal",
    alpha: float = 0.05,
) -> dict[str, Any]:
    """Callaway & Sant'Anna (2021) の無条件 ATT(g,t) および集計値を推定する。"""
    if control_group not in {"never_treated", "not_yet_treated"}:
        raise ValueError(f"未対応の control_group です: {control_group}")
    if base_period != "universal":
        raise ValueError("本参照実装は base_period='universal'（基準期 b = g - 1）に対応しています。")

    _check_panel_keys(df, unit_col, time_col)
    work = df.copy()
    work[unit_col] = work[unit_col].astype(str)
    unit_cohort = _prepare_unit_cohort(work, unit_col, cohort_col)

    units = sorted(unit_cohort.index.astype(str).tolist())
    times = sorted(pd.unique(work[time_col]).tolist())
    time_to_idx = {t: idx for idx, t in enumerate(times)}
    n_units = len(units)
    g_arr = unit_cohort.reindex(units).to_numpy(dtype=float)

    # ワイド行列化（欠損は NaN のまま保持）
    pivot = work.pivot(index=unit_col, columns=time_col, values=outcome_col)
    pivot = pivot.reindex(index=units, columns=times)
    y_mat = pivot.to_numpy(dtype=float)

    unique_cohorts = sorted([float(g) for g in np.unique(g_arr[~np.isnan(g_arr)])])
    excluded_always_treated: list[float] = []
    skipped_gt_pairs: list[dict[str, Any]] = []

    gt_records: list[dict[str, Any]] = []
    gt_psi_list: list[np.ndarray] = []
    gt_treat_mask_list: list[np.ndarray] = []

    for g in unique_cohorts:
        base_t = g - 1
        if base_t not in time_to_idx:
            excluded_always_treated.append(g)
            continue
        b_idx = time_to_idx[base_t]
        y_base = y_mat[:, b_idx]

        for t in times:
            rel_t = int(round(t - g))
            if t == base_t:
                continue
            t_idx = time_to_idx[t]
            dy = y_mat[:, t_idx] - y_base
            valid = np.isfinite(dy)

            t_mask = (g_arr == g) & valid
            if control_group == "never_treated":
                c_mask = np.isnan(g_arr) & valid
            else:
                # not_yet_treated: 未処置または max(g, t) より後に処置開始
                cutoff = max(g, float(t))
                c_mask = (np.isnan(g_arr) | (g_arr > cutoff)) & valid

            n1 = int(t_mask.sum())
            n0 = int(c_mask.sum())
            n1_total_cohort = int((g_arr == g).sum())
            n1_dropped_missing = n1_total_cohort - n1

            if n1 == 0 or n0 == 0:
                skipped_gt_pairs.append(
                    {"cohort": g, "time": t, "n_treated": n1, "n_control": n0}
                )
                continue

            mean_t = float(np.mean(dy[t_mask]))
            mean_c = float(np.mean(dy[c_mask]))
            att_gt = mean_t - mean_c

            psi = np.zeros(n_units, dtype=float)
            psi[t_mask] += (dy[t_mask] - mean_t) / n1
            psi[c_mask] -= (dy[c_mask] - mean_c) / n0

            stat = _summarize_from_if(att_gt, psi, n_units=n_units, alpha=alpha)
            gt_records.append(
                {
                    "cohort": g,
                    "time": t,
                    "base_time": base_t,
                    "event_time": rel_t,
                    "att": stat["att"],
                    "se": stat["se"],
                    "ci_low": stat["ci_low"],
                    "ci_high": stat["ci_high"],
                    "z_stat": stat["z_stat"],
                    "p_value": stat["p_value"],
                    "n_treated_obs": n1,
                    "n_treated_dropped_missing": n1_dropped_missing,
                    "n_control_obs": n0,
                }
            )
            gt_psi_list.append(psi)
            gt_treat_mask_list.append(t_mask.astype(float))

    if not gt_records:
        raise ValueError("有効な ATT(g,t) ペアが 1 件も算出できませんでした。")

    att_gt_df = pd.DataFrame(gt_records)
    psi_gt = np.column_stack(gt_psi_list)  # shape: (n_units, n_gt)
    t_mask_mat = np.column_stack(gt_treat_mask_list)  # shape: (n_units, n_gt)

    def _aggregate_indices(idxs: list[int]) -> tuple[dict[str, float], np.ndarray, int, int]:
        n1_vec = np.array([gt_records[i]["n_treated_obs"] for i in idxs], dtype=float)
        total_n1 = float(np.sum(n1_vec))
        weights = n1_vec / total_n1
        att_vec = np.array([gt_records[i]["att"] for i in idxs], dtype=float)
        est = float(np.dot(weights, att_vec))

        psi_sub = psi_gt[:, idxs]
        t_sub = t_mask_mat[:, idxs]
        p_vec = n1_vec / float(n_units)
        # 重みの標本変動項（Callaway & Sant'Anna 2021 / did::aggte 準拠）
        psi_agg = psi_sub @ weights + ((t_sub - p_vec) @ (att_vec - est)) / total_n1
        summary = _summarize_from_if(est, psi_agg, n_units=n_units, alpha=alpha)
        n_cohorts = len({gt_records[i]["cohort"] for i in idxs})
        return summary, psi_agg, int(total_n1), n_cohorts

    # イベントスタディ集計（相対時点 e）
    event_times = sorted(att_gt_df["event_time"].unique().tolist())
    es_rows: list[dict[str, Any]] = []
    pre_psi_cols: list[np.ndarray] = []
    pre_theta_vals: list[float] = []
    pre_event_times: list[int] = []

    for e in event_times:
        idxs = att_gt_df.index[att_gt_df["event_time"] == e].tolist()
        summary, psi_e, total_n1, n_cohorts = _aggregate_indices(idxs)
        cohorts_str = ",".join(
            f"{gt_records[i]['cohort']:g}" for i in idxs
        )
        es_rows.append(
            {
                "event_time": int(e),
                **summary,
                "n_treated_obs": total_n1,
                "n_cohorts": n_cohorts,
                "cohorts": cohorts_str,
                "is_reference": False,
            }
        )
        if e < -1:
            pre_psi_cols.append(psi_e)
            pre_theta_vals.append(summary["att"])
            pre_event_times.append(int(e))

    # 基準期 e = -1 を固定点として挿入
    ref_cohorts = sorted(att_gt_df["cohort"].unique().tolist())
    ref_n1 = int(
        sum(
            np.isfinite(y_mat[g_arr == g, time_to_idx[g - 1]]).sum()
            for g in ref_cohorts
        )
    )
    es_rows.append(
        {
            "event_time": -1,
            "att": 0.0,
            "se": 0.0,
            "ci_low": 0.0,
            "ci_high": 0.0,
            "z_stat": np.nan,
            "p_value": np.nan,
            "n_treated_obs": ref_n1,
            "n_cohorts": len(ref_cohorts),
            "cohorts": ",".join(f"{g:g}" for g in ref_cohorts),
            "is_reference": True,
        }
    )
    event_study_df = pd.DataFrame(es_rows).sort_values("event_time").reset_index(drop=True)

    # 事前トレンド同時 Wald 検定
    if pre_psi_cols:
        psi_pre = np.column_stack(pre_psi_cols)
        dof_factor = n_units / (n_units - 1) if n_units > 1 else 1.0
        cov_pre = dof_factor * (psi_pre.T @ psi_pre)
        pretrend = _wald_chi2(np.array(pre_theta_vals, dtype=float), cov_pre)
        pretrend["tested_event_times"] = pre_event_times
    else:
        pretrend = _wald_chi2(np.array([]), np.zeros((0, 0)))
        pretrend["tested_event_times"] = []

    # 処置後全体 ATT（simple 集計: 全 t >= g ペアを有効処置観測数重みで集計）
    post_idxs = att_gt_df.index[att_gt_df["event_time"] >= 0].tolist()
    overall_stat, _, overall_n1, overall_n_cohorts = _aggregate_indices(post_idxs)
    overall = {
        **overall_stat,
        "aggregation": "simple_post_gt",
        "n_treated_unit_periods": overall_n1,
        "n_cohorts": overall_n_cohorts,
        "n_clusters": n_units,
        "n_gt_pairs_post": len(post_idxs),
    }

    # コホート別 ATT(g)（各コホートの処置後 t >= g を集計）
    group_rows: list[dict[str, Any]] = []
    for g in sorted(att_gt_df["cohort"].unique().tolist()):
        idxs = att_gt_df.index[
            (att_gt_df["cohort"] == g) & (att_gt_df["event_time"] >= 0)
        ].tolist()
        if not idxs:
            continue
        stat_g, _, n1_g, _ = _aggregate_indices(idxs)
        group_rows.append(
            {
                "cohort": float(g),
                **stat_g,
                "n_treated_unit_periods": n1_g,
                "n_post_periods": len(idxs),
            }
        )
    group_att_df = pd.DataFrame(group_rows)

    return {
        "method": "Callaway & Sant'Anna (2021)",
        "control_group": control_group,
        "base_period": base_period,
        "n_units_total": n_units,
        "n_never_treated_units": int(np.isnan(g_arr).sum()),
        "excluded_always_treated_cohorts": excluded_always_treated,
        "skipped_gt_pairs": skipped_gt_pairs,
        "overall": overall,
        "event_study": event_study_df,
        "att_gt": att_gt_df,
        "group_att": group_att_df,
        "pretrend_wald": pretrend,
    }


def _fit_ols_nested_cr1(
    y: np.ndarray,
    z: np.ndarray,
    cluster_ids: np.ndarray,
    n_nested_cols: int,
) -> tuple[np.ndarray, np.ndarray, int]:
    """OLS 係数と nested-FE CR1 クラスタ頑健共分散行列を算出する。"""
    n, p = z.shape
    rank = int(np.linalg.matrix_rank(z))
    if rank < p:
        raise ValueError(f"設計行列がランク落ちしています（rank={rank} < cols={p}）。")

    beta, _, _, _ = np.linalg.lstsq(z, y, rcond=None)
    resid = y - z @ beta

    # QR 分解により安定的に (Z^T Z)^{-1} を計算
    q_mat, r_mat = np.linalg.qr(z, mode="reduced")
    del q_mat
    r_inv = np.linalg.inv(r_mat)
    xtx_inv = r_inv @ r_inv.T

    # クラスタ別スコア合計
    uniq_clusters, inv_idx = np.unique(cluster_ids, return_inverse=True)
    m_clusters = int(uniq_clusters.size)
    score_obs = z * resid[:, None]
    cluster_scores = np.zeros((m_clusters, p), dtype=float)
    np.add.at(cluster_scores, inv_idx, score_obs)
    meat = cluster_scores.T @ cluster_scores

    # fixest / reghdfe 準拠の nested-FE 自由度補正
    k_non_nested = p - n_nested_cols
    dof_num = n - 1
    dof_den = max(n - k_non_nested, 1)
    c_factor = (m_clusters / (m_clusters - 1)) * (dof_num / dof_den) if m_clusters > 1 else 1.0
    vcov = c_factor * (xtx_inv @ meat @ xtx_inv)
    return beta, vcov, m_clusters


def estimate_sun_abraham(
    df: pd.DataFrame,
    unit_col: str,
    time_col: str,
    cohort_col: str,
    outcome_col: str,
    ref_period: int = -1,
    alpha: float = 0.05,
) -> dict[str, Any]:
    """Sun & Abraham (2021) の交互作用重み付け（IW）推定量を算出する。"""
    _check_panel_keys(df, unit_col, time_col)
    work = df.copy()
    work[unit_col] = work[unit_col].astype(str)
    _prepare_unit_cohort(work, unit_col, cohort_col)

    n_rows_input = int(len(work))
    valid = work[work[outcome_col].notna()].copy()
    n_dropped_missing = n_rows_input - int(len(valid))

    # 対照群の確認（never_treated があれば使用、なければ最終コホート）
    treated_cohorts = sorted([float(g) for g in valid[cohort_col].dropna().unique().tolist()])
    has_never_treated = bool(valid[cohort_col].isna().any())
    if has_never_treated:
        control_label = "never_treated"
        est_cohorts = treated_cohorts
        sample = valid.copy()
    else:
        if len(treated_cohorts) < 2:
            raise ValueError("never_treated 群がなく処置コホートも 1 つのため推定できません。")
        last_cohort = treated_cohorts[-1]
        control_label = f"last_treated_cohort ({last_cohort:g}, 処置前期間に制限)"
        est_cohorts = treated_cohorts[:-1]
        sample = valid[valid[time_col] < last_cohort].copy()

    units = sorted(sample[unit_col].unique().tolist())
    times = sorted(sample[time_col].unique().tolist())
    n_obs = int(len(sample))
    n_units = len(units)
    n_times = len(times)
    if n_units < 2 or n_times < 2:
        raise ValueError("推定に必要な自治体数または時点数が不足しています。")

    # 設計行列: [切片, 自治体 FE (M-1), 時点 FE (T-1), 交互作用 (g, e != ref_period)]
    intercept = np.ones((n_obs, 1), dtype=float)
    unit_dummies = pd.get_dummies(sample[unit_col], dtype=float).reindex(columns=units[1:], fill_value=0.0).to_numpy()
    time_dummies = pd.get_dummies(sample[time_col], dtype=float).reindex(columns=times[1:], fill_value=0.0).to_numpy()

    g_vals = sample[cohort_col].to_numpy(dtype=float)
    t_vals = sample[time_col].to_numpy(dtype=float)

    inter_cols: list[np.ndarray] = []
    inter_meta: list[dict[str, Any]] = []
    for g in est_cohorts:
        g_mask = g_vals == g
        rel_times = sorted(
            [int(round(t - g)) for t in np.unique(t_vals[g_mask])]
        )
        if ref_period not in rel_times:
            continue
        for e in rel_times:
            if e == ref_period:
                continue
            ind = (g_mask & (np.round(t_vals - g) == e)).astype(float)
            cnt = int(ind.sum())
            if cnt > 0:
                inter_cols.append(ind)
                inter_meta.append({"cohort": float(g), "event_time": int(e), "n_obs": cnt})

    if not inter_cols:
        raise ValueError("有効な (cohort, event_time) 交互作用項が構築できませんでした。")

    inter_mat = np.column_stack(inter_cols)
    z_mat = np.column_stack([intercept, unit_dummies, time_dummies, inter_mat])
    y_vec = sample[outcome_col].to_numpy(dtype=float)
    cluster_ids = sample[unit_col].to_numpy()

    n_unit_fe = unit_dummies.shape[1]
    beta, vcov, m_clusters = _fit_ols_nested_cr1(
        y=y_vec,
        z=z_mat,
        cluster_ids=cluster_ids,
        n_nested_cols=n_unit_fe + 1,  # 切片 + 自治体 FE はクラスタ内にネスト
    )

    inter_start = z_mat.shape[1] - len(inter_cols)
    delta = beta[inter_start:]
    vcov_delta = vcov[inter_start:, inter_start:]
    meta_df = pd.DataFrame(inter_meta)
    meta_df["estimate"] = delta
    meta_df["se"] = np.sqrt(np.maximum(np.diag(vcov_delta), 0.0))

    z_crit = float(stats.norm.ppf(1.0 - alpha / 2.0))
    t_crit = float(stats.t.ppf(1.0 - alpha / 2.0, df=max(m_clusters - 1, 1)))

    # 相対時点ごとの重み行列構築（重み固定デルタ法近似: fixest::sunab 同系）
    event_times = sorted(meta_df["event_time"].unique().tolist())
    es_rows: list[dict[str, Any]] = []
    pre_weights: list[np.ndarray] = []
    pre_event_times: list[int] = []

    for e in event_times:
        idxs = meta_df.index[meta_df["event_time"] == e].tolist()
        w_vec = np.zeros(len(delta), dtype=float)
        counts = meta_df.loc[idxs, "n_obs"].to_numpy(dtype=float)
        w_sub = counts / np.sum(counts)
        w_vec[idxs] = w_sub

        est = float(np.dot(w_vec, delta))
        var = float(w_vec.T @ vcov_delta @ w_vec)
        se = float(np.sqrt(max(var, 0.0)))
        t_stat = float(est / se) if se > 0 else np.nan
        p_val = float(2.0 * (1.0 - stats.t.cdf(abs(t_stat), df=max(m_clusters - 1, 1)))) if se > 0 else np.nan

        es_rows.append(
            {
                "event_time": int(e),
                "att": est,
                "se": se,
                "ci_low": float(est - t_crit * se),
                "ci_high": float(est + t_crit * se),
                "t_stat": t_stat,
                "p_value": p_val,
                "n_treated_obs": int(np.sum(counts)),
                "n_cohorts": len(idxs),
                "cohorts": ",".join(f"{meta_df.loc[i, 'cohort']:g}" for i in idxs),
                "is_reference": False,
            }
        )
        if e < ref_period:
            pre_weights.append(w_vec)
            pre_event_times.append(int(e))

    # 基準期を追加
    ref_mask = np.isin(g_vals, est_cohorts) & (np.round(t_vals - g_vals) == ref_period)
    ref_cohorts = sorted(meta_df["cohort"].unique().tolist())
    es_rows.append(
        {
            "event_time": int(ref_period),
            "att": 0.0,
            "se": 0.0,
            "ci_low": 0.0,
            "ci_high": 0.0,
            "t_stat": np.nan,
            "p_value": np.nan,
            "n_treated_obs": int(ref_mask.sum()),
            "n_cohorts": len(ref_cohorts),
            "cohorts": ",".join(f"{g:g}" for g in ref_cohorts),
            "is_reference": True,
        }
    )
    event_study_df = pd.DataFrame(es_rows).sort_values("event_time").reset_index(drop=True)

    # 事前トレンド同時 Wald 検定
    if pre_weights:
        w_pre = np.vstack(pre_weights)
        theta_pre = w_pre @ delta
        cov_pre = w_pre @ vcov_delta @ w_pre.T
        pretrend = _wald_chi2(theta_pre, cov_pre)
        pretrend["tested_event_times"] = pre_event_times
    else:
        pretrend = _wald_chi2(np.array([]), np.zeros((0, 0)))
        pretrend["tested_event_times"] = []

    # 処置後全体 ATT（有効観測数重み付け）
    post_idxs = meta_df.index[meta_df["event_time"] >= 0].tolist()
    w_post = np.zeros(len(delta), dtype=float)
    post_counts = meta_df.loc[post_idxs, "n_obs"].to_numpy(dtype=float)
    w_post[post_idxs] = post_counts / np.sum(post_counts)
    post_est = float(np.dot(w_post, delta))
    post_se = float(np.sqrt(max(float(w_post.T @ vcov_delta @ w_post), 0.0)))
    post_t = float(post_est / post_se) if post_se > 0 else np.nan
    post_p = float(2.0 * (1.0 - stats.t.cdf(abs(post_t), df=max(m_clusters - 1, 1)))) if post_se > 0 else np.nan

    del z_crit
    return {
        "method": "Sun & Abraham (2021) IW",
        "control_group": control_label,
        "ref_period": int(ref_period),
        "n_rows_input": n_rows_input,
        "n_obs_used": n_obs,
        "n_dropped_missing": n_dropped_missing,
        "n_clusters": m_clusters,
        "n_interaction_terms": len(inter_cols),
        "se_note": "nested-FE CR1 自治体クラスタ SE（重み固定デルタ法近似、fixest::sunab 同系）",
        "overall": {
            "att": post_est,
            "se": post_se,
            "ci_low": float(post_est - t_crit * post_se),
            "ci_high": float(post_est + t_crit * post_se),
            "t_stat": post_t,
            "p_value": post_p,
            "aggregation": "iw_post_obs_weighted",
            "n_treated_unit_periods": int(np.sum(post_counts)),
            "n_cohorts": len({meta_df.loc[i, "cohort"] for i in post_idxs}),
            "n_clusters": m_clusters,
        },
        "event_study": event_study_df,
        "cohort_event_estimates": meta_df,
        "pretrend_wald": pretrend,
    }


def estimate_twfe_diagnostic(
    df: pd.DataFrame,
    unit_col: str,
    time_col: str,
    treat_col: str,
    outcome_col: str,
    staggered: bool = True,
    alpha: float = 0.05,
) -> dict[str, Any]:
    """静的 TWFE（Y = α_i + λ_t + β D_it + ε_it）を診断比較用に推定する。"""
    _check_panel_keys(df, unit_col, time_col)
    work = df.copy()
    work[unit_col] = work[unit_col].astype(str)
    n_rows_input = int(len(work))
    valid = work[work[outcome_col].notna() & work[treat_col].notna()].copy()
    n_dropped_missing = n_rows_input - int(len(valid))

    units = sorted(valid[unit_col].unique().tolist())
    times = sorted(valid[time_col].unique().tolist())
    n_obs = int(len(valid))

    intercept = np.ones((n_obs, 1), dtype=float)
    unit_dummies = pd.get_dummies(valid[unit_col], dtype=float).reindex(columns=units[1:], fill_value=0.0).to_numpy()
    time_dummies = pd.get_dummies(valid[time_col], dtype=float).reindex(columns=times[1:], fill_value=0.0).to_numpy()
    treat_vec = valid[treat_col].to_numpy(dtype=float).reshape(-1, 1)

    z_mat = np.column_stack([intercept, unit_dummies, time_dummies, treat_vec])
    y_vec = valid[outcome_col].to_numpy(dtype=float)
    cluster_ids = valid[unit_col].to_numpy()

    beta, vcov, m_clusters = _fit_ols_nested_cr1(
        y=y_vec,
        z=z_mat,
        cluster_ids=cluster_ids,
        n_nested_cols=unit_dummies.shape[1] + 1,
    )
    est = float(beta[-1])
    se = float(np.sqrt(max(float(vcov[-1, -1]), 0.0)))
    t_crit = float(stats.t.ppf(1.0 - alpha / 2.0, df=max(m_clusters - 1, 1)))
    t_stat = float(est / se) if se > 0 else np.nan
    p_val = float(2.0 * (1.0 - stats.t.cdf(abs(t_stat), df=max(m_clusters - 1, 1)))) if se > 0 else np.nan

    warning_msg = (
        "段階導入パネルのため、本 TWFE 推定値は既処置群との禁止比較や負の重みによるバイアスを含み得る参考値です。主推定には使用しないでください。"
        if staggered
        else "同時導入（単一コホート）パネルにおける基準 TWFE 推定値です。"
    )

    return {
        "method": "Static TWFE (診断比較用)" if staggered else "Static TWFE",
        "diagnostic_only": bool(staggered),
        "warning": warning_msg,
        "n_rows_input": n_rows_input,
        "n_obs_used": n_obs,
        "n_dropped_missing": n_dropped_missing,
        "n_clusters": m_clusters,
        "n_treated_unit_periods": int((valid[treat_col].to_numpy(dtype=float) == 1.0).sum()),
        "overall": {
            "att": est,
            "se": se,
            "ci_low": float(est - t_crit * se),
            "ci_high": float(est + t_crit * se),
            "t_stat": t_stat,
            "p_value": p_val,
            "n_clusters": m_clusters,
        },
    }
