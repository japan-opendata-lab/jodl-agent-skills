"""Japan Open Data Lab 標準作図テンプレート（matplotlib）。

基本形:
- 外れ値確認: 箱ひげ図 (`plot_outlier_boxplot`)
- 分布: ヒストグラム＋箱ひげ図 (`plot_distribution_hist_box`)
- 関係: 散布図 (`plot_scatter_relationship`)
- DiD: イベントスタディ図 (`plot_event_study`)

全関数が出典・スナップショット日・欠損注記の 2 行フッターを必須描画し、
Okabe-Ito パレットおよび日本語フォント自動検出・マイナス記号補正を適用する。
"""

from __future__ import annotations

from pathlib import Path
from typing import Sequence

import matplotlib

matplotlib.use("Agg")
import matplotlib.font_manager as fm
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

# Okabe-Ito 色覚多様性配慮パレット
PALETTE = {
    "blue": "#0072B2",
    "vermilion": "#D55E00",
    "green": "#009E73",
    "orange": "#E69F00",
    "purple": "#CC79A7",
    "sky": "#56B4E9",
    "black": "#222222",
    "gray": "#666666",
    "light_gray": "#D9D9D9",
}

JP_FONT_PRIORITY = (
    "BIZ UDPGothic",
    "Meiryo",
    "Hiragino Sans",
    "Hiragino Kaku Gothic ProN",
    "Yu Gothic",
    "Noto Sans JP",
    "MS Gothic",
)


def configure_jp_style() -> str:
    """日本語フォントを自動検出し、標準スタイルを設定して採用フォント名を返す。"""
    available = {f.name for f in fm.fontManager.ttflist}
    chosen = "DejaVu Sans"
    for name in JP_FONT_PRIORITY:
        if name in available:
            chosen = name
            break
    plt.rcParams.update(
        {
            "font.family": chosen,
            "axes.unicode_minus": False,
            "axes.spines.top": False,
            "axes.spines.right": False,
            "axes.edgecolor": "#444444",
            "axes.linewidth": 0.9,
            "grid.color": "#CCCCCC",
            "grid.linestyle": ":",
            "grid.linewidth": 0.7,
            "figure.facecolor": "white",
            "axes.facecolor": "white",
            "svg.fonttype": "none",
        }
    )
    return chosen


def add_source_missing_footer(
    fig: plt.Figure,
    source_text: str,
    missing_text: str,
    bottom_margin: float = 0.22,
) -> None:
    """図下部に余白を確保し、出典・欠損注記の 2 行フッターを描画する。"""
    if not source_text.strip() or not missing_text.strip():
        raise ValueError("出典注記（source_text）と欠損注記（missing_text）は両方必須です。")
    fig.subplots_adjust(bottom=bottom_margin)
    fig.text(
        0.015,
        0.062,
        f"出典: {source_text}",
        ha="left",
        va="bottom",
        fontsize=8.0,
        color="#333333",
    )
    fig.text(
        0.015,
        0.020,
        f"欠損注記: {missing_text}",
        ha="left",
        va="bottom",
        fontsize=8.0,
        color="#333333",
    )


def _save_figure(
    fig: plt.Figure,
    out_path: Path,
    dpi: int = 300,
    also_svg: bool = False,
) -> list[Path]:
    """PNG（および必要に応じて SVG）として保存する。"""
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    saved: list[Path] = [out_path]
    fig.savefig(out_path, dpi=dpi, bbox_inches="tight", pad_inches=0.20, facecolor="white")
    if also_svg:
        svg_path = out_path.with_suffix(".svg")
        fig.savefig(svg_path, bbox_inches="tight", pad_inches=0.20, facecolor="white")
        saved.append(svg_path)
    plt.close(fig)
    return saved


def plot_outlier_boxplot(
    df: pd.DataFrame,
    numeric_cols: Sequence[str],
    out_path: Path,
    source_text: str,
    missing_text: str,
    col_labels: dict[str, str] | None = None,
    title: str = "外れ値チェック用 箱ひげ図（IQR 基準・無断除外なし）",
) -> list[Path]:
    """数値列ごとの箱ひげ図を横並びで出力する。"""
    configure_jp_style()
    n_cols = len(numeric_cols)
    fig, axes = plt.subplots(1, n_cols, figsize=(3.9 * n_cols + 0.8, 5.0))
    if n_cols == 1:
        axes = [axes]

    for ax, col in zip(axes, numeric_cols):
        series = pd.to_numeric(df[col], errors="coerce")
        vals = series.dropna().to_numpy(dtype=float)
        n_miss = int(series.isna().sum())
        if vals.size == 0:
            ax.text(0.5, 0.5, "有効値なし", ha="center", va="center", transform=ax.transAxes)
        else:
            q1, q3 = np.percentile(vals, [25, 75])
            iqr = q3 - q1
            n_out = int(np.sum((vals < q1 - 1.5 * iqr) | (vals > q3 + 1.5 * iqr)))
            bp = ax.boxplot(
                vals,
                widths=0.48,
                patch_artist=True,
                flierprops={
                    "marker": "o",
                    "markerfacecolor": PALETTE["vermilion"],
                    "markeredgecolor": PALETTE["vermilion"],
                    "markersize": 4.2,
                    "alpha": 0.72,
                },
                medianprops={"color": PALETTE["black"], "linewidth": 1.8},
                boxprops={"facecolor": "#CBE2F2", "edgecolor": PALETTE["blue"], "linewidth": 1.2},
                whiskerprops={"color": PALETTE["blue"], "linewidth": 1.1},
                capprops={"color": PALETTE["blue"], "linewidth": 1.1},
            )
            del bp
            ax.set_xticks([1])
            ax.set_xticklabels([f"有効 n={vals.size:,}\n欠損={n_miss:,} / 外れ値={n_out:,}"], fontsize=8.5)
        lbl = col_labels.get(col, col) if col_labels else col
        ax.set_title(lbl, fontsize=10.5, fontweight="bold", pad=8)
        ax.grid(axis="y", alpha=0.75)

    fig.suptitle(title, fontsize=12.5, fontweight="bold", y=0.96)
    fig.subplots_adjust(top=0.80, wspace=0.34, left=0.07, right=0.97)
    add_source_missing_footer(fig, source_text, missing_text, bottom_margin=0.22)
    return _save_figure(fig, out_path, dpi=300, also_svg=False)


def plot_distribution_hist_box(
    series: pd.Series,
    out_path: Path,
    source_text: str,
    missing_text: str,
    title: str,
    xlabel: str,
    bins: int = 24,
) -> list[Path]:
    """分布の基本形: 上段ヒストグラム＋下段横向き箱ひげ図（x 軸共有）。"""
    configure_jp_style()
    numeric = pd.to_numeric(series, errors="coerce")
    vals = numeric.dropna().to_numpy(dtype=float)
    n_valid = int(vals.size)
    n_miss = int(numeric.isna().sum())
    mean_v = float(np.mean(vals))
    med_v = float(np.median(vals))
    std_v = float(np.std(vals, ddof=1)) if n_valid > 1 else 0.0

    fig, (ax_hist, ax_box) = plt.subplots(
        2,
        1,
        figsize=(8.0, 5.6),
        sharex=True,
        gridspec_kw={"height_ratios": [3.3, 1.0], "hspace": 0.08},
    )

    ax_hist.hist(
        vals,
        bins=bins,
        color=PALETTE["blue"],
        alpha=0.78,
        edgecolor="white",
        linewidth=0.7,
    )
    ax_hist.axvline(med_v, color=PALETTE["black"], linestyle="-", linewidth=1.6, label=f"中央値: {med_v:.2f}")
    ax_hist.axvline(mean_v, color=PALETTE["vermilion"], linestyle="--", linewidth=1.6, label=f"平均値: {mean_v:.2f}")
    ax_hist.set_ylabel("件数（自治体×年度）", fontsize=9.8)
    ax_hist.grid(axis="y", alpha=0.75)
    ax_hist.legend(frameon=False, fontsize=9.0, loc="upper right")
    ax_hist.set_title(
        f"有効 n={n_valid:,} / 欠損={n_miss:,} / 標準偏差={std_v:.2f}",
        fontsize=9.5,
        color="#444444",
        pad=6,
    )

    ax_box.boxplot(
        vals,
        vert=False,
        widths=0.52,
        patch_artist=True,
        boxprops={"facecolor": "#CBE2F2", "edgecolor": PALETTE["blue"], "linewidth": 1.2},
        medianprops={"color": PALETTE["black"], "linewidth": 1.8},
        whiskerprops={"color": PALETTE["blue"], "linewidth": 1.1},
        capprops={"color": PALETTE["blue"], "linewidth": 1.1},
        flierprops={
            "marker": "o",
            "markerfacecolor": PALETTE["vermilion"],
            "markeredgecolor": PALETTE["vermilion"],
            "markersize": 4.2,
            "alpha": 0.72,
        },
    )
    ax_box.set_yticks([])
    ax_box.set_xlabel(xlabel, fontsize=10.0)
    ax_box.grid(axis="x", alpha=0.75)

    fig.suptitle(title, fontsize=12.5, fontweight="bold", y=0.965)
    fig.subplots_adjust(top=0.86, left=0.10, right=0.97)
    add_source_missing_footer(fig, source_text, missing_text, bottom_margin=0.22)
    return _save_figure(fig, out_path, dpi=300, also_svg=False)


def plot_scatter_relationship(
    df: pd.DataFrame,
    x_col: str,
    y_col: str,
    out_path: Path,
    source_text: str,
    missing_text: str,
    title: str,
    xlabel: str,
    ylabel: str,
    group_col: str | None = None,
    group_labels: dict[str, str] | None = None,
    add_ols_guide: bool = True,
) -> list[Path]:
    """関係の基本形: 散布図（ペア欠損除外数を明示・任意の記述的近似線）。"""
    configure_jp_style()
    work = df.copy()
    work[x_col] = pd.to_numeric(work[x_col], errors="coerce")
    work[y_col] = pd.to_numeric(work[y_col], errors="coerce")
    valid = work.dropna(subset=[x_col, y_col]).copy()
    n_total = int(len(work))
    n_valid = int(len(valid))
    n_dropped = n_total - n_valid

    fig, ax = plt.subplots(figsize=(8.0, 5.4))

    if group_col and group_col in valid.columns:
        colors = [PALETTE["blue"], PALETTE["vermilion"], PALETTE["green"], PALETTE["orange"]]
        markers = ["o", "s", "^", "D"]
        groups = valid[group_col].unique().tolist()
        for idx, g in enumerate(groups):
            sub = valid[valid[group_col] == g]
            lbl = group_labels.get(str(g), str(g)) if group_labels else str(g)
            ax.scatter(
                sub[x_col],
                sub[y_col],
                color=colors[idx % len(colors)],
                marker=markers[idx % len(markers)],
                s=44,
                alpha=0.80,
                edgecolors="white",
                linewidths=0.4,
                label=f"{lbl} (n={len(sub)})",
            )
    else:
        ax.scatter(
            valid[x_col],
            valid[y_col],
            color=PALETTE["blue"],
            s=42,
            alpha=0.78,
            edgecolors="white",
            linewidths=0.4,
            label=f"観測値 (n={n_valid})",
        )

    subtitle_corr = ""
    if n_valid >= 2:
        xv = valid[x_col].to_numpy(dtype=float)
        yv = valid[y_col].to_numpy(dtype=float)
        r_val = float(np.corrcoef(xv, yv)[0, 1])
        subtitle_corr = f" / Pearson r={r_val:.3f}（記述統計）"
        if add_ols_guide:
            slope, intercept = np.polyfit(xv, yv, 1)
            xs = np.linspace(float(np.min(xv)), float(np.max(xv)), 100)
            ax.plot(
                xs,
                slope * xs + intercept,
                color=PALETTE["gray"],
                linestyle="--",
                linewidth=1.3,
                label="記述的線形近似（非因果）",
            )

    ax.set_xlabel(xlabel, fontsize=10.0)
    ax.set_ylabel(ylabel, fontsize=10.0)
    ax.set_title(
        f"有効 n={n_valid:,} / ペア欠損除外={n_dropped:,}（全 {n_total:,} 件中）{subtitle_corr}",
        fontsize=9.3,
        color="#444444",
        pad=7,
    )
    ax.grid(True, alpha=0.70)
    ax.legend(frameon=True, facecolor="white", edgecolor="#DDDDDD", fontsize=8.6, loc="best")

    fig.suptitle(title, fontsize=12.5, fontweight="bold", y=0.96)
    fig.subplots_adjust(top=0.85, left=0.10, right=0.97)
    add_source_missing_footer(fig, source_text, missing_text, bottom_margin=0.22)
    return _save_figure(fig, out_path, dpi=300, also_svg=False)


def plot_event_study(
    cs_es: pd.DataFrame,
    sa_es: pd.DataFrame | None,
    out_path: Path,
    source_text: str,
    missing_text: str,
    title: str = "イベントスタディ図（段階導入 DiD・95% 信頼区間）",
    ylabel: str = "処置効果推定値 ATT(e)（基準期 e=-1 を 0 固定）",
    true_effect_map: dict[int, float] | None = None,
    also_svg: bool = True,
) -> list[Path]:
    """Callaway–Sant'Anna と Sun–Abraham のイベントスタディ図を描画する。"""
    configure_jp_style()
    fig, ax = plt.subplots(figsize=(9.2, 5.6))

    ax.axhline(0.0, color=PALETTE["gray"], linestyle="--", linewidth=1.1, zorder=1)
    ax.axvline(-0.5, color=PALETTE["gray"], linestyle=":", linewidth=1.2, zorder=1)

    cs_df = cs_es.sort_values("event_time").copy()
    offset_cs = -0.14 if sa_es is not None else 0.0
    x_cs = cs_df["event_time"].to_numpy(dtype=float) + offset_cs
    y_cs = cs_df["att"].to_numpy(dtype=float)
    yerr_cs = np.vstack([y_cs - cs_df["ci_low"].to_numpy(dtype=float), cs_df["ci_high"].to_numpy(dtype=float) - y_cs])

    ax.errorbar(
        x_cs,
        y_cs,
        yerr=yerr_cs,
        fmt="o",
        color=PALETTE["blue"],
        ecolor=PALETTE["blue"],
        elinewidth=1.4,
        capsize=3.5,
        markersize=6.2,
        label="Callaway & Sant'Anna (2021)（主推定・95% CI）",
        zorder=4,
    )

    all_events = sorted(cs_df["event_time"].astype(int).unique().tolist())

    if sa_es is not None:
        sa_df = sa_es.sort_values("event_time").copy()
        x_sa = sa_df["event_time"].to_numpy(dtype=float) + 0.14
        y_sa = sa_df["att"].to_numpy(dtype=float)
        yerr_sa = np.vstack([y_sa - sa_df["ci_low"].to_numpy(dtype=float), sa_df["ci_high"].to_numpy(dtype=float) - y_sa])
        ax.errorbar(
            x_sa,
            y_sa,
            yerr=yerr_sa,
            fmt="s",
            color=PALETTE["vermilion"],
            ecolor=PALETTE["vermilion"],
            elinewidth=1.4,
            capsize=3.5,
            markersize=5.6,
            label="Sun & Abraham (2021) IW（併記検証・95% CI）",
            zorder=3,
        )
        all_events = sorted(set(all_events) | set(sa_df["event_time"].astype(int).unique().tolist()))

    if true_effect_map:
        tx = [e for e in all_events if e in true_effect_map]
        ty = [true_effect_map[e] for e in tx]
        ax.plot(
            tx,
            ty,
            marker="D",
            markersize=4.8,
            color=PALETTE["black"],
            linestyle=":",
            linewidth=1.1,
            label="真の処置効果（模擬 DGP・参考）",
            zorder=5,
        )

    # 処置開始境界の注記
    y_min, y_max = ax.get_ylim()
    ax.text(
        -0.42,
        y_max - (y_max - y_min) * 0.04,
        "処置開始 →",
        fontsize=8.5,
        color="#444444",
        va="top",
        ha="left",
    )

    # x 軸ラベルに各相対時点の有効コホート数を併記（構成変化の透明化）
    coh_map = dict(zip(cs_df["event_time"].astype(int), cs_df["n_cohorts"].astype(int)))
    tick_labels = [
        f"{e:+d}\n({coh_map[e]}群)" if e in coh_map and e != -1 else (f"{e}\n(基準)" if e == -1 else f"{e:+d}")
        for e in all_events
    ]
    ax.set_xticks(all_events)
    ax.set_xticklabels(tick_labels, fontsize=8.8)
    ax.set_xlabel("処置開始からの相対年度 e = t - g（カッコ内は対象コホート数）", fontsize=9.8)
    ax.set_ylabel(ylabel, fontsize=9.8)
    ax.set_title(
        "事前期間は 0 近傍、処置後は動的効果の推移を確認（e=-1 を基準に 0 固定）",
        fontsize=9.5,
        color="#444444",
        pad=7,
    )
    ax.grid(axis="y", alpha=0.72)
    ax.legend(frameon=True, facecolor="white", edgecolor="#DDDDDD", fontsize=8.6, loc="upper left")

    fig.suptitle(title, fontsize=12.6, fontweight="bold", y=0.96)
    fig.subplots_adjust(top=0.85, left=0.10, right=0.97)
    add_source_missing_footer(fig, source_text, missing_text, bottom_margin=0.23)
    return _save_figure(fig, out_path, dpi=300, also_svg=also_svg)
