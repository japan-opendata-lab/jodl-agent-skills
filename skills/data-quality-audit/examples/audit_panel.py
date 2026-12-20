"""自治体パネルデータの品質検品（QA）スクリプト／モジュール。

実施項目:
1. 主キー (unit_col, time_col) の一意性・欠損不在、自治体コード桁数・先頭ゼロ検査
2. 列別の null 件数 / 欠損率 / 実測 0 件数 / ダミー欠損文字列件数（ゼロ埋め防止）
3. 一次出典・ライセンス・スナップショット日の明記確認
4. 「探したけどなかった」結果（Negative Search Ledger）の明示
5. 数値列の IQR 外れ値候補抽出（1.5×IQR / 3.0×IQR）と外れ値チェック用箱ひげ図の出力

実行例（CLI）:
    py audit_panel.py path/to/panel.csv --unit-col municipality_code --time-col year \\
        --numeric-cols outcome_index fiscal_capacity_index subsidy_event_count \\
        --source-name "模擬データ" --snapshot-date 2026-12-20 --out-dir ./audit_out
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

DUMMY_MISSING_TOKENS = {
    "-",
    "--",
    "ー",
    "―",
    "−",
    "N/A",
    "n/a",
    "NA",
    "NULL",
    "null",
    "None",
    "none",
    "nan",
    "NaN",
    "undefined",
    "不明",
    "調査中",
    "未回答",
    "...",
    "…",
}


def _load_plot_boxplot_fn():
    """隣接の data-visualization スキルから箱ひげ図テンプレートを読み込む。"""
    vis_examples = (
        Path(__file__).resolve().parents[2] / "data-visualization" / "examples"
    )
    if vis_examples.exists() and str(vis_examples) not in sys.path:
        sys.path.insert(0, str(vis_examples))
    try:
        from plot_templates import plot_outlier_boxplot  # type: ignore[import-not-found]

        return plot_outlier_boxplot
    except ImportError:
        return None


def _fallback_boxplot(
    df: pd.DataFrame,
    numeric_cols: list[str],
    out_path: Path,
    source_text: str,
    missing_text: str,
    labels: dict[str, str] | None = None,
) -> Path:
    """単体実行時に data-visualization が不在でも動作する最小箱ひげ図描画。"""
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.font_manager as fm
    import matplotlib.pyplot as plt

    available = {f.name for f in fm.fontManager.ttflist}
    for font_name in ("Noto Sans JP", "BIZ UDPGothic", "Meiryo", "Yu Gothic", "MS Gothic"):
        if font_name in available:
            plt.rcParams["font.family"] = font_name
            break
    plt.rcParams["axes.unicode_minus"] = False

    n_cols = len(numeric_cols)
    fig, axes = plt.subplots(1, n_cols, figsize=(4.0 * n_cols, 4.8))
    if n_cols == 1:
        axes = [axes]
    for ax, col in zip(axes, numeric_cols):
        series = pd.to_numeric(df[col], errors="coerce")
        vals = series.dropna().to_numpy()
        n_miss = int(series.isna().sum())
        ax.boxplot(vals, tick_labels=[f"有効 n={len(vals)}\n欠損={n_miss}"])
        ax.set_title(labels.get(col, col) if labels else col)
        ax.grid(axis="y", linestyle=":", alpha=0.6)
    fig.suptitle("外れ値チェック用 箱ひげ図", fontsize=12)
    fig.subplots_adjust(bottom=0.22, top=0.86, wspace=0.35)
    fig.text(0.02, 0.06, f"出典: {source_text}", fontsize=8, color="#333333")
    fig.text(0.02, 0.025, f"欠損注記: {missing_text}", fontsize=8, color="#333333")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out_path, dpi=300, bbox_inches="tight", pad_inches=0.25)
    plt.close(fig)
    return out_path


def audit_panel_dataframe(
    df: pd.DataFrame,
    unit_col: str,
    time_col: str,
    numeric_cols: list[str],
    source_name: str,
    snapshot_date: str,
    license_name: str = "未指定",
    source_url: str = "該当なし",
    negative_searches: list[dict[str, str]] | None = None,
    unit_code_expected_width: int | None = 5,
    boxplot_path: Path | None = None,
    col_labels: dict[str, str] | None = None,
) -> dict[str, Any]:
    """DataFrame を検品し、統計辞書・Markdown レポート本文・箱ひげ図パスを返す。"""
    n_rows = int(len(df))
    n_cols = int(df.shape[1])
    fail_reasons: list[str] = []
    warn_reasons: list[str] = []

    if not source_name.strip():
        fail_reasons.append("一次出典（source_name）が未記載。")
    if not snapshot_date.strip():
        fail_reasons.append("スナップショット日（snapshot_date）が未記載。")

    # 主キーと自治体コード検査
    pk_nulls = int(df[unit_col].isna().sum() + df[time_col].isna().sum())
    pk_dups = int(df.duplicated(subset=[unit_col, time_col]).sum())
    if pk_nulls > 0:
        fail_reasons.append(f"主キー（{unit_col}, {time_col}）に欠損が {pk_nulls} 件存在。")
    if pk_dups > 0:
        fail_reasons.append(f"主キー（{unit_col}, {time_col}）に重複が {pk_dups} 件存在。")

    unit_strs = df[unit_col].dropna().astype(str)
    widths = sorted(unit_strs.str.len().unique().tolist())
    has_leading_zero = bool(unit_strs.str.startswith("0").any())
    if unit_code_expected_width is not None and widths != [unit_code_expected_width]:
        fail_reasons.append(
            f"{unit_col} の桁数が期待値 {unit_code_expected_width} と一致しません（実測桁数: {widths}）。"
        )

    # 列別 欠損 / ゼロ値 / ダミー文字列 検査
    col_summary: list[dict[str, Any]] = []
    total_dummy_tokens = 0
    total_nulls_numeric = 0
    for col in df.columns:
        s = df[col]
        n_null = int(s.isna().sum())
        null_pct = (100.0 * n_null / n_rows) if n_rows else 0.0
        n_zero = 0
        if pd.api.types.is_numeric_dtype(s):
            n_zero = int((s == 0).sum())
            if col in numeric_cols:
                total_nulls_numeric += n_null
        elif col in numeric_cols:
            num_coerced = pd.to_numeric(s, errors="coerce")
            n_zero = int((num_coerced == 0).sum())
            total_nulls_numeric += int(num_coerced.isna().sum())

        # ダミー欠損文字列チェック（object / string 列）
        n_dummy = 0
        dummy_examples: list[str] = []
        if pd.api.types.is_object_dtype(s) or pd.api.types.is_string_dtype(s):
            stripped = s.dropna().astype(str).str.strip()
            dummy_mask = stripped.isin(DUMMY_MISSING_TOKENS) | (stripped == "")
            n_dummy = int(dummy_mask.sum())
            if n_dummy > 0:
                dummy_examples = sorted(stripped[dummy_mask].unique().tolist())[:5]
                total_dummy_tokens += n_dummy

        if n_dummy > 0:
            fail_reasons.append(
                f"列 '{col}' にダミー欠損文字列または空白セルが {n_dummy} 件存在（例: {dummy_examples}）。"
            )
        if n_null == n_rows and n_rows > 0:
            warn_reasons.append(f"列 '{col}' が全件 null です。")

        col_summary.append(
            {
                "column": col,
                "dtype": str(s.dtype),
                "n_valid": n_rows - n_null,
                "n_null": n_null,
                "null_pct": round(null_pct, 2),
                "n_zero": n_zero,
                "n_dummy": n_dummy,
            }
        )

    if total_nulls_numeric > 0:
        warn_reasons.append(
            f"対象数値列に欠損（null）が計 {total_nulls_numeric} セル存在（ゼロ埋めせず null のまま維持）。"
        )

    # IQR 外れ値候補チェック
    outlier_summary: list[dict[str, Any]] = []
    for col in numeric_cols:
        series = pd.to_numeric(df[col], errors="coerce")
        valid_mask = series.notna()
        vals = series[valid_mask].to_numpy(dtype=float)
        if vals.size == 0:
            outlier_summary.append(
                {
                    "column": col,
                    "n_valid": 0,
                    "n_null": int(series.isna().sum()),
                    "q1": np.nan,
                    "median": np.nan,
                    "q3": np.nan,
                    "iqr": np.nan,
                    "low_15": np.nan,
                    "high_15": np.nan,
                    "n_outlier_15": 0,
                    "n_extreme_30": 0,
                    "sample_units": "-",
                }
            )
            continue

        q1, med, q3 = np.percentile(vals, [25, 50, 75])
        iqr = q3 - q1
        low_15 = q1 - 1.5 * iqr
        high_15 = q3 + 1.5 * iqr
        low_30 = q1 - 3.0 * iqr
        high_30 = q3 + 3.0 * iqr

        mask_15 = valid_mask & ((series < low_15) | (series > high_15))
        mask_30 = valid_mask & ((series < low_30) | (series > high_30))
        n_15 = int(mask_15.sum())
        n_30 = int(mask_30.sum())

        sample_units = "-"
        if n_15 > 0:
            flagged = df.loc[mask_15, [unit_col, time_col, col]].copy()
            flagged["_abs_dev"] = (pd.to_numeric(flagged[col], errors="coerce") - med).abs()
            top = flagged.sort_values("_abs_dev", ascending=False).head(5)
            sample_units = ", ".join(
                f"{r[unit_col]}({r[time_col]}):{float(r[col]):.2f}"
                for _, r in top.iterrows()
            )
            warn_reasons.append(
                f"列 '{col}' に IQR 外れ値候補（1.5×IQR 超）が {n_15} 件（うち極端候補 3.0×IQR 超 {n_30} 件）存在。無断除外せず箱ひげ図で確認。"
            )

        outlier_summary.append(
            {
                "column": col,
                "n_valid": int(vals.size),
                "n_null": int(series.isna().sum()),
                "q1": float(q1),
                "median": float(med),
                "q3": float(q3),
                "iqr": float(iqr),
                "low_15": float(low_15),
                "high_15": float(high_15),
                "n_outlier_15": n_15,
                "n_extreme_30": n_30,
                "min": float(np.min(vals)),
                "max": float(np.max(vals)),
                "sample_units": sample_units,
            }
        )

    # 総合判定
    if fail_reasons:
        verdict = "FAIL"
    elif warn_reasons:
        verdict = "WARN"
    else:
        verdict = "PASS"

    # 箱ひげ図生成（指定時）
    missing_note_parts = []
    for col in numeric_cols:
        n_m = int(pd.to_numeric(df[col], errors="coerce").isna().sum())
        lbl_raw = col_labels.get(col, col) if col_labels else col
        lbl_one_line = " ".join(lbl_raw.splitlines()).strip()
        missing_note_parts.append(f"{lbl_one_line}={n_m}件")
    missing_text = (
        f"欠損（null）はゼロ埋めせず除外描画（{', '.join(missing_note_parts)}）"
    )
    source_text = f"{source_name}（スナップショット日: {snapshot_date} / ライセンス: {license_name}）"

    generated_boxplot: str | None = None
    if boxplot_path is not None and numeric_cols:
        plot_fn = _load_plot_boxplot_fn()
        if plot_fn is not None:
            plot_fn(
                df=df,
                numeric_cols=numeric_cols,
                out_path=boxplot_path,
                source_text=source_text,
                missing_text=missing_text,
                col_labels=col_labels,
            )
        else:
            _fallback_boxplot(
                df=df,
                numeric_cols=numeric_cols,
                out_path=boxplot_path,
                source_text=source_text,
                missing_text=missing_text,
                labels=col_labels,
            )
        generated_boxplot = str(boxplot_path)

    # Markdown レポート生成
    neg_items = negative_searches or []
    lines = [
        "# データ検品レポート（`data-quality-audit`）",
        "",
        f"- **総合判定**: **`{verdict}`**",
        f"- **一次出典**: {source_name}",
        f"- **出典 URL / 種別**: {source_url}",
        f"- **ライセンス**: {license_name}",
        f"- **スナップショット日**: `{snapshot_date}`",
        f"- **規模**: {n_rows:,} 行 × {n_cols} 列 / ユニーク自治体数: {int(df[unit_col].nunique()):,}",
        f"- **主キー確認（`{unit_col}`, `{time_col}`）**: 欠損 {pk_nulls} 件 / 重複 {pk_dups} 件",
        f"- **自治体コード形式（`{unit_col}`）**: 実測桁数 `{widths}` / 先頭ゼロ保持: `{'あり' if has_leading_zero else 'なし'}`",
        f"- **ダミー欠損文字列**: {total_dummy_tokens} 件",
        "",
        "## 判定理由",
        "",
    ]
    if fail_reasons:
        for r in fail_reasons:
            lines.append(f"- **[FAIL]** {r}")
    if warn_reasons:
        for r in warn_reasons:
            lines.append(f"- **[WARN]** {r}")
    if not fail_reasons and not warn_reasons:
        lines.append("- 全項目 `PASS`（主キー重複なし・ダミー文字列なし・欠損なし・外れ値なし）。")

    lines.extend(
        [
            "",
            "## 1. 列別 欠損・ゼロ値・ダミー文字列一覧（ゼロ埋め禁止）",
            "",
            "> 実測 `0` と欠損 `null` は明確に区別しています。欠損セルを `0` に置換していません。",
            "",
            "| 列名 | 型 | 有効件数 | 欠損 (`null`) | 欠損率 (%) | 実測 `0` 件数 | ダミー文字列 |",
            "| :--- | :--- | ---: | ---: | ---: | ---: | ---: |",
        ]
    )
    for row in col_summary:
        lines.append(
            f"| `{row['column']}` | `{row['dtype']}` | {row['n_valid']:,} | {row['n_null']:,} | "
            f"{row['null_pct']:.2f}% | {row['n_zero']:,} | {row['n_dummy']:,} |"
        )

    lines.extend(
        [
            "",
            "## 2. IQR 外れ値チェック（無断除外禁止）",
            "",
            "| 列名 | 有効 n | 欠損 | 最小値 | Q1 | 中央値 | Q3 | 最大値 | 1.5×IQR 超 | 3.0×IQR 超 | 主な候補例（単位: 値） |",
            "| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | :--- |",
        ]
    )
    for row in outlier_summary:
        if row["n_valid"] == 0:
            lines.append(f"| `{row['column']}` | 0 | {row['n_null']} | - | - | - | - | - | 0 | 0 | - |")
        else:
            lines.append(
                f"| `{row['column']}` | {row['n_valid']:,} | {row['n_null']:,} | "
                f"{row['min']:.2f} | {row['q1']:.2f} | {row['median']:.2f} | {row['q3']:.2f} | "
                f"{row['max']:.2f} | {row['n_outlier_15']:,} | {row['n_extreme_30']:,} | "
                f"{row['sample_units']} |"
            )

    if generated_boxplot:
        bp_name = Path(generated_boxplot).name
        lines.extend(
            [
                "",
                f"### 外れ値チェック用 箱ひげ図",
                "",
                f"![外れ値チェック用箱ひげ図]({bp_name})",
                "",
                f"> ファイル: `{bp_name}`（実データ上の規模差・外れ値の有無を視覚確認し、除外判断はユーザー確認 `ASK` とする）",
            ]
        )

    lines.extend(
        [
            "",
            "## 3. 「探したけどなかった」項目（Negative Search Ledger）",
            "",
        ]
    )
    if neg_items:
        lines.extend(
            [
                "| 探した項目 | 対象範囲 | 確認先 | 確認日 | 結果・理由 | 分析への影響 |",
                "| :--- | :--- | :--- | :--- | :--- | :--- |",
            ]
        )
        for item in neg_items:
            lines.append(
                f"| {item.get('item', '-')} | {item.get('scope', '-')} | "
                f"{item.get('checked_at', '-')} | `{item.get('date', snapshot_date)}` | "
                f"{item.get('result', '-')} | {item.get('impact', '-')} |"
            )
    else:
        lines.append("- 該当なし（確認対象に未収録・不存在の項目は報告されていません）。")

    report_md = "\n".join(lines) + "\n"
    return {
        "verdict": verdict,
        "fail_reasons": fail_reasons,
        "warn_reasons": warn_reasons,
        "n_rows": n_rows,
        "n_cols": n_cols,
        "pk_nulls": pk_nulls,
        "pk_dups": pk_dups,
        "unit_widths": widths,
        "has_leading_zero": has_leading_zero,
        "total_dummy_tokens": total_dummy_tokens,
        "column_summary": col_summary,
        "outlier_summary": outlier_summary,
        "negative_searches": neg_items,
        "boxplot_path": generated_boxplot,
        "report_md": report_md,
    }


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="自治体パネル CSV のデータ検品を実行")
    parser.add_argument("csv_path", type=Path, help="検品対象 CSV パス")
    parser.add_argument("--unit-col", default="municipality_code", help="自治体コード列名")
    parser.add_argument("--time-col", default="year", help="時点列名")
    parser.add_argument("--numeric-cols", nargs="+", required=True, help="外れ値検査する数値列")
    parser.add_argument("--source-name", required=True, help="一次出典名")
    parser.add_argument("--snapshot-date", required=True, help="スナップショット日 (YYYY-MM-DD)")
    parser.add_argument("--license", default="未指定", help="ライセンス表記")
    parser.add_argument("--source-url", default="該当なし", help="出典 URL")
    parser.add_argument("--out-dir", type=Path, default=Path("audit_out"), help="出力先ディレクトリ")
    return parser.parse_args()


def main() -> int:
    args = _parse_args()
    df = pd.read_csv(
        args.csv_path,
        dtype={args.unit_col: str},
        keep_default_na=True,
    )
    args.out_dir.mkdir(parents=True, exist_ok=True)
    result = audit_panel_dataframe(
        df=df,
        unit_col=args.unit_col,
        time_col=args.time_col,
        numeric_cols=args.numeric_cols,
        source_name=args.source_name,
        snapshot_date=args.snapshot_date,
        license_name=args.license,
        source_url=args.source_url,
        boxplot_path=args.out_dir / "fig_outlier_boxplot.png",
    )
    report_path = args.out_dir / "audit_report.md"
    report_path.write_text(result["report_md"], encoding="utf-8")
    print(f"VERDICT: {result['verdict']} -> {report_path}")
    return 1 if result["verdict"] == "FAIL" else 0


if __name__ == "__main__":
    raise SystemExit(main())
