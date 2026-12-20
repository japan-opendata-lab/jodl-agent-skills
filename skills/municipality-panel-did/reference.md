# `municipality-panel-did` 詳細リファレンス

本資料は公表済みの一般的な計量経済学文献・標準ソフトウェアの整理です。

---

## 1. 主要な公刊文献

1. **Goodman-Bacon, A. (2021)**, "Difference-in-differences with variation in treatment timing", *Journal of Econometrics*, 225(2), 254–277.
   - 段階導入時の静的 TWFE 推定値が、すべての 2×2 比較（未処置群対照のクリーン比較と、既処置群を対照にする禁止比較）の加重平均になることを分解。処置効果が時間で変化すると、禁止比較に負の重みが生じ真の効果と符号さえ反転し得る。
2. **Callaway, B., & Sant'Anna, P. H. C. (2021)**, "Difference-in-Differences with multiple time periods", *Journal of Econometrics*, 225(2), 200–230.
   - コホート $g$ × 時点 $t$ の $ATT(g,t)$ を個別に識別・推定し、事後的に相対時点別（`dynamic`）・コホート別（`group`）・単純全体（`simple`）等へ集計する。
3. **Sun, L., & Abraham, S. (2021)**, "Estimating dynamic treatment effects in event studies with heterogeneous treatment effects", *Journal of Econometrics*, 225(2), 175–199.
   - 通常の動的 TWFE イベントスタディでも他時点の異質効果が混入（contamination）することを示し、コホート×相対時点の飽和モデルを標本比率で重み付け集計する交互作用重み付け（Interaction-Weighted: IW）推定量を提案。
4. **Borusyak, K., Jaravel, X., & Spiess, M. (2024)**, "Revisiting Event-Study Designs: Robust and Efficient Estimation", *Review of Economic Studies*, 91(6), 3253–3285.
   - 未処置観測のみから固定効果モデルを当てはめ、処置観測の反実仮想を代入する推定量（球面誤差下で効率的）。
5. **de Chaisemartin, C., & D'Haultfœuille, X. (2020)**, "Two-Way Fixed Effects Estimators with Heterogeneous Treatment Effects", *American Economic Review*, 110(9), 2964–2996.
   - 処置が ON/OFF 切り替わる非吸収型パネルも含む異質性頑健推定量を提案。
6. **Roth, J. (2022)**, "Pretest with Caution: Event-Study Estimates after Testing for Parallel Trends", *American Economic Review: Insights*, 4(3), 305–322.
   - 事前トレンド検定の検出力不足と事前検定通過による選択バイアス（pre-testing bias）を指摘。非棄却は平行トレンド成立の証明ではない。
7. **Roth, J., Sant'Anna, P. H. C., Bilinski, A., & Poe, J. (2023)**, "What's trending in difference-in-differences? A synthesis of the recent econometrics literature", *Journal of Econometrics*, 235(2), 2218–2244.
   - 近年の DiD 文献の体系的サーベイ。
8. **Rambachan, A., & Roth, J. (2023)**, "A More Credible Approach to Parallel Trends", *Review of Economic Studies*, 90(5), 2555–2591.
   - 平行トレンドからの逸脱上限を仮定した感度分析（HonestDiD）。
9. **Cameron, A. C., Gelbach, J. B., & Miller, D. L. (2008)**, "Bootstrap-Based Improvements for Inference with Clustered Errors", *Review of Economics and Statistics*, 90(3), 414–427.
   - クラスタ数が少ない場合（目安: 30 未満）の Wild Cluster Bootstrap 等の留意点。

---

## 2. `examples/did_estimators.py` の数式定義

### 2.1 Callaway & Sant'Anna (2021)（無条件・`universal` 基準期）

コホート $g$、時点 $t$、基準期 $b = g - 1$ とし、$t$ と $b$ の両方が非欠損である自治体集合を $S_{g,t}$ とする（欠損はゼロ埋めしない）。差分を $\Delta Y_{i,t,b} = Y_{i,t} - Y_{i,b}$、処置群指示変数を $T_{i,g,t} = \mathbf{1}(G_i = g)\mathbf{1}(i \in S_{g,t})$、対照群指示変数を $C_{i,g,t}$ とすると（`never_treated`: $G_i = \infty$、`not_yet_treated`: $G_i > \max(g, t)$）:

$$\widehat{ATT}(g,t) = \frac{1}{n_{1,g,t}} \sum_i T_{i,g,t} \Delta Y_{i,t,b} - \frac{1}{n_{0,g,t}} \sum_i C_{i,g,t} \Delta Y_{i,t,b}$$

総和スケール影響スコア $\tilde{\psi}_{i,g,t}$（$\sum_i \tilde{\psi}_{i,g,t} = 0$）:

$$\tilde{\psi}_{i,g,t} = \frac{T_{i,g,t}}{n_{1,g,t}}\bigl(\Delta Y_{i,t,b} - \overline{\Delta Y}_{g,t}\bigr) - \frac{C_{i,g,t}}{n_{0,g,t}}\bigl(\Delta Y_{i,t,b} - \overline{\Delta Y}_{C,g,t}\bigr)$$

相対時点 $e = t - g$ の動的集計 $\widehat{ATT}(e) = \sum_{g} w_{g,e} \widehat{ATT}(g, g+e)$（$w_{g,e} = n_{1,g,g+e} / N_{1,e}$、$N_{1,e} = \sum_g n_{1,g,g+e}$）は、重みの標本変動項を含めた線形化影響スコア:

$$\tilde{\psi}_{i,e} = \sum_g w_{g,e} \tilde{\psi}_{i,g,g+e} + \sum_g \frac{T_{i,g,g+e} - n_{1,g,g+e}/N}{N_{1,e}}\bigl(\widehat{ATT}(g, g+e) - \widehat{ATT}(e)\bigr)$$

により自治体クラスタ共分散行列 $\hat{\Sigma} = \frac{N}{N-1}\tilde{\Psi}^\top \tilde{\Psi}$ を算出する（対照群共有に伴う $(g,t)$ 間の共分散も反映）。全体 $\widehat{ATT}_{\text{overall}}$（`simple` 集計）およびコホート別 $\widehat{ATT}(g)$ も同様の線形化影響スコアで計算する。

※共変量条件付き（IPW / Doubly Robust）推定量が必要な場合は、下表の R `did::att_gt(..., xformla = ...)` や Stata `csdid` を利用する。

### 2.2 Sun & Abraham (2021)（交互作用重み付け推定量）

欠損 $Y_{i,t}$ の行のみ除外した上で、`never_treated` を対照群（無い場合は最終コホートを対照に制限）として以下の飽和回帰を OLS 推定する:

$$Y_{i,t} = \alpha_i + \lambda_t + \sum_{g \in \mathcal{G}} \sum_{e \neq -1} \delta_{g,e} \bigl(\mathbf{1}(G_i = g)\cdot \mathbf{1}(t - g = e)\bigr) + \varepsilon_{i,t}$$

相対時点 $e$ ごとに有効観測比率 $\hat{w}_{g,e} = N_{g,e} / \sum_{g'} N_{g',e}$ で集計:

$$\hat{\theta}_e = \sum_g \hat{w}_{g,e} \hat{\delta}_{g,e}$$

分散は Liang–Zeger CR1 自治体クラスタ共分散行列 $\hat{V}_{\delta}$ に `fixest` / `reghdfe` 準拠の nested-FE 自由度補正 $c = \frac{M}{M-1}\frac{n - 1}{n - k_{\text{non-nested}}}$（自治体 FE はクラスタ内にネストされるため $k_{\text{non-nested}}$ から除外）を適用し、重み固定のデルタ法近似 $\text{SE}(\hat{\theta}_e) = \sqrt{w_e^\top \hat{V}_{\delta} w_e}$ で算出する。コホート比率の標本変動が大きい小標本では CS(2021) の完全影響関数 SE と照合すること。

### 2.3 事前トレンド同時 Wald 検定

事前相対時点（$e < -1$）の推定値ベクトル $\hat{\theta}_{\text{pre}}$ とその共分散部分行列 $\hat{\Sigma}_{\text{pre}}$ に対し:

$$W = \hat{\theta}_{\text{pre}}^\top \hat{\Sigma}_{\text{pre}}^{+} \hat{\theta}_{\text{pre}}, \quad p = 1 - F_{\chi^2_r}(W)$$

ここで $r = \operatorname{rank}(\hat{\Sigma}_{\text{pre}})$。非棄却（$p > 0.05$）は平行トレンド成立の証明ではなく、検出力の限界を踏まえて解釈する（Roth 2022）。

---

## 3. 標準ソフトウェアでの呼び出しガイド

| 言語 | 手法 | 代表パッケージ / 関数 |
| :--- | :--- | :--- |
| R | Callaway & Sant'Anna (2021) | `did::att_gt(...)` → `did::aggte(out, type = "dynamic" / "simple" / "group")` |
| R | Sun & Abraham (2021) | `fixest::feols(y ~ sunab(cohort, time, ref.p = -1) \| unit + time, cluster = ~unit)` |
| R | Borusyak et al. (2024) | `didimputation::did_imputation(...)` |
| R | 感度分析 | `HonestDiD::createSensitivityResults(...)` |
| Python | 固定効果・Sun–Abraham 等 | `pyfixest`（`feols`, `event_study`） |
| Python | Callaway & Sant'Anna | `csdid` / `differences`、または本スキルの `examples/did_estimators.py` |
| Stata | Callaway & Sant'Anna | `csdid` → `estat event` / `estat simple` |
| Stata | Sun & Abraham | `eventstudyinteract` |

※外部パッケージは実行環境に導入済みか確認してから使用し、未導入の場合は本スキルの標準 NumPy / Pandas / SciPy 実装を明示的に利用する。

---

## 4. 日本の自治体パネルデータ特有の注意点

1. **5 桁 JIS 自治体コード**: 総務省「全国地方公共団体コード」上 5 桁を必ず文字列型で読み込む（6 桁チェックディジット付きは上 5 桁へ正規化し先頭ゼロを保持）。
2. **市町村合併・廃置分合**: 分析期間中に合併・分割がある場合は、固定境界パネル（合併前を合算再集計・除外等）の方針を必ずユーザーに確認（`ASK`）して文書化する。
3. **政令指定都市と行政区の混在禁止**: 市単位の公表値と区単位の公表値を同一パネルに混在させない。
4. **年度（4 月〜翌 3 月）と暦年（1 月〜12 月）の混在防止**: 一次統計ごとの調査時点・基準日を必ず確認し、`period_type` を揃える。
5. **相対時点別の構成変化（Compositional Change）**: 段階導入では、$e = +4$ など遠い相対時点に含まれるコホートが早期導入群だけに縮小する。イベントスタディ図・結果表には必ず各 $e$ の有効コホート数と有効自治体数を併記し、全コホート共通のバランス範囲（balanced event window）での解釈も添える。
