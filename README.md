# Japan Open Data Lab Agent Skills (`jodl-agent-skills`)

日本の公的オープンデータおよび自治体パネルデータの分析・検品・作図を再現可能かつ誠実に行うための、AI コーディングエージェント向け **Agent Skills（`SKILL.md` 標準）** パック v1 です。

構造（`SKILL.md` / `reference.md` / `examples/` の 3 層構成および 4 段階 `AGENT_POLICY.md`）は [EconAgentSkills](https://github.com/JonasWeinert/EconAgentSkills) の形式を参考にし、日本の自治体データ分析・データ品質検品・作図のルールに合わせて独自に設計・記述しています。収録内容は公表済みの一般的な計量経済学・統計学の手法およびラボ標準の検品・作図ルールのみに限定しています。

---

## v1 スキル一覧（3 本）

| スキル名 | ステージ | 概要 | 主な同梱物 |
| :--- | :--- | :--- | :--- |
| [`municipality-panel-did`](skills/municipality-panel-did/SKILL.md) | `analysis` | 5 桁自治体コード×時点のパネル DiD。処置時期のずれ（段階導入）を判定し、TWFE を安易に主推定とせず Callaway–Sant'Anna や Sun–Abraham を選択する決定木と実装 | `SKILL.md`, `reference.md`, `examples/did_estimators.py` |
| [`data-quality-audit`](skills/data-quality-audit/SKILL.md) | `data` | 欠損ゼロ埋め禁止（`null` 維持と実測 `0`・欠損・対象外・算出不可の区別）、一次出典とスナップショット日明記、「探したけどなかった」結果の明示、外れ値確認用箱ひげ図の添付 | `SKILL.md`, `reference.md`, `examples/audit_panel.py` |
| [`data-visualization`](skills/data-visualization/SKILL.md) | `communication` | 分布＝ヒストグラム＋箱ひげ図、関係＝散布図、DiD＝イベントスタディ図を基本形とし、色覚多様性配慮パレットと全図の「出典・欠損注記」フッターを必須化 | `SKILL.md`, `reference.md`, `examples/plot_templates.py` |

共通規律: [`AGENT_POLICY.md`](AGENT_POLICY.md)（`ASK` / `DEFAULT + flag` / `DOCUMENT` / `NEVER` の 4 段階 Human-in-the-Loop ルール）

---

## ディレクトリ構成

```text
jodl-agent-skills/
├── LICENSE                         # CC0 1.0 Universal
├── README.md                       # 本ファイル
├── AGENT_POLICY.md                 # 4 段階 Human-in-the-Loop 規律
├── SKILL_TEMPLATE.md               # 新規スキル追加テンプレート
├── manifest.json                   # 自動生成スキル目録
├── skills/
│   ├── municipality-panel-did/     # スキル 1: 自治体パネル DiD 分析
│   ├── data-quality-audit/         # スキル 2: データ検品
│   └── data-visualization/         # スキル 3: 作図
├── scripts/
│   ├── skill_utils.py              # スキル探索・フロントマター解析
│   ├── validate_skills.py          # 構造・リンク・秘密情報検査
│   ├── generate_manifest.py        # manifest.json 生成
│   └── install_skills.py           # 各エージェント向け配置スクリプト
└── prototype_did/                  # 模擬パネル DiD 試作（3 スキル通し検証）
    ├── run_prototype_did.py
    └── outputs/
```

---

## 対応環境と導入方法

[SKILL.md 標準](https://agentskills.io/home) に準拠しており、Claude Code / Cursor / OpenAI Codex / Gemini CLI / Google Antigravity などで利用できます。

### 配置スクリプトを使う方法（推奨）

実行例は `python3` で表記しています。Windows では `py` ランチャー（例: `py -3.14 scripts/install_skills.py --target claude --dry-run`）でも実行できます。

```bash
# まずコピー先を確認（実際には書き込まない）
python3 scripts/install_skills.py --target claude --dry-run

# 各エージェント標準ディレクトリへ配置（--target: claude | cursor | codex | gemini | antigravity）
python3 scripts/install_skills.py --target claude --scope project
python3 scripts/install_skills.py --target antigravity --scope project
python3 scripts/install_skills.py --target cursor --scope project

# 任意のディレクトリへ配置
python3 scripts/install_skills.py --dest /path/to/skills
```

### 手動コピー

`skills/` 配下の必要なフォルダ（例: `municipality-panel-did/`）をそのまま以下へ配置します。

- Claude Code（プロジェクト単位）: `.claude/skills/`（個人単位: `~/.claude/skills/`）
- Cursor（プロジェクト単位）: `.cursor/skills/`
- OpenAI Codex: `.codex/skills/` または `~/.codex/skills/`
- Gemini CLI: `.gemini/skills/` または `~/.gemini/skills/`
- Antigravity（ワークスペース単位）: `.agents/skills/`

---

## スキル検証とマニフェスト更新

```bash
# manifest.json の再生成
python3 scripts/generate_manifest.py

# フロントマター・スラッグ・ライセンス・相対リンク・秘密情報の検査
python3 scripts/validate_skills.py
```

---

## 模擬パネル DiD 試作の実行

実データと誤認しないよう、実在しない先頭ゼロ付き模擬コード `00001`–`00120` のパネルデータ（120 模擬自治体 × 10 年度・段階導入 3 コホート＋未処置群・意図的 `null` 欠損・右裾外れ値）を生成し、3 スキルを通し実行します。

必要パッケージ: `numpy`, `pandas`, `scipy`, `matplotlib`, `pyyaml`（スクリプト検証用）

```bash
python3 prototype_did/run_prototype_did.py
# Windows で複数 python3 が登録されておりシバン参照先がずれる場合は:
# py -3.14 prototype_did/run_prototype_did.py
```

`prototype_did/outputs/` に以下が出力されます。

- `synthetic_municipality_panel.csv`（模擬パネルデータ、`utf-8-sig`）
- `audit_report.md` / `fig_01_outlier_boxplot.png`（検品結果・外れ値箱ひげ図）
- `fig_02_distribution.png` / `fig_03_scatter.png`（分布・散布図、全図に出典・欠損注記）
- `estimator_selection_rationale.md`（推定方法の選択理由）
- `fig_04_event_study.png` / `fig_04_event_study.svg`（イベントスタディ図）
- `did_results_summary.md` / `did_results_event_study.csv`（結果表）
- `execution_log.md`（再現実行ログ）

---

## ライセンス・独立性・方針

- **ライセンス**: [CC0 1.0 Universal](LICENSE)（パブリックドメイン提供）。引用文献や各府省庁・自治体の原データには、それぞれ原典の利用条件が適用されます。
- **収録方針**: 公表済みの一般的な計量経済学・統計学の方法論と、ラボ標準のデータ検品・作図ルールのみを収録しています。コンペティション独自手法や未公表技術は含みません。
- **独立性**: Japan Open Data Lab（デタマチ）は独立したオープンデータ研究プロジェクトであり、日本政府・各府省庁・地方自治体の公式機関ではありません。
