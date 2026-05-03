# SOP Evaluation Spec (Paper4)

## 1. 目的

把 `R0 / DCR` 误差分析（[RESULTS_SUMMARY §4 §7](../../RESULTS_SUMMARY.md)）的结果传播到 `SOP (State of Power)`，给出论文最终结论所需的评价口径。

## 2. SOP 定义（本论文使用）

采用 10s 放电峰值功率的一阶 DCR 近似：

```
I_max_dis(t) = max(0, (OCV(SOC(t)) − V_min) / R_total(t))
SOP_dis(t)   = V_min × I_max_dis(t)
```

其中：

- `R_total ≡ R0`（10s 短时 DCR 近似，与 Paper4 主线"DCR 误差"对齐；不使用 `R0 + R1 + R2`，避免在 RLS 下 `R1/R2` 不稳定引入额外噪声）
- `V_min = 2.0 V`（与当前仿真截止电压和 [default_config.yaml](../../../../../ECM_SOP_Unified/config/default_config.yaml) `sop.voltage_min_v` 一致）
- `V_max = 3.65 V`（充电 SOP 备用，本轮只做放电）
- 不施加有限电流上限，保持 SOP 完全由 `R0` 驱动，以获得闭式一阶传播关系

## 3. 样本过滤

对每条 `identification` 样本，只有满足以下条件才纳入 SOP 统计：

1. `stable_r0_mask == True`
2. `5% ≤ SOC ≤ 95%`（与 DCR 误差带显示和校准主窗口一致）
3. `OCV − V_min > 0`（否则 SOP 定义为 0）
4. 辨识得到的 `R0 > 0`

## 4. 真值与估计

- `SOP_true = V_min × (OCV − V_min) / R0_true`
- `SOP_est  = V_min × (OCV − V_min) / R0_est`
- `SOP_err  = SOP_est − SOP_true`（signed）
- `SOP_rel_err_pct = 100 × SOP_err / SOP_true`

## 5. CI 传播（使用已校准 R0 区间）

### 5.1 R0 区间来源

`identification` 输出已经完成 DCR 层面的理论去偏、经验覆盖率校准和工程平滑：

- `r0_ohm`：debiased calibrated DCR
- `r0_std_ohm`：calibrated DCR standard deviation
- `r0_ci_low_ohm / r0_ci_high_ohm`：calibrated 95% DCR CI
- `r0_smooth_ohm`：带可信度门控的因果指数平滑 DCR
- `r0_smooth_ci_low_ohm / r0_smooth_ci_high_ohm`：平滑后 DCR 的 calibrated 95% CI

因此 SOP 层不再读取 diagnostics 里的旧 `z_std` 做二次校准，而是直接使用平滑后的 calibrated DCR 上下界传播。当前平滑系数为 `alpha = 0.005`，即

```
R0_smooth,k = alpha * R0_corr,k + (1 - alpha) * R0_smooth,k-1
```

当 DCR 估计不满足可信度门控时，平滑器保持上一时刻值，不强行更新。

### 5.2 SOP CI 传播

一阶反比传播（因为 `P ∝ 1/R0`，`R0` 下限对应 `SOP` 上限）：

```
SOP_ci_lo = V_min × (OCV − V_min) / r0_ci_high
SOP_ci_hi = V_min × (OCV − V_min) / r0_ci_low
```

`SOP_ci_contains_true = 1`  iff  `SOP_ci_lo ≤ SOP_true ≤ SOP_ci_hi`。

### 5.3 传播一致性检验

每个 `(工况, 噪声)` 同时报告：

- `empirical_sop_err_std_w`：`SOP_err` 的经验 std（直接从残差算）
- `propagated_sop_std_mean_w`：由 `r0_std_cal` 经 `|dP/dR0| = V_min·(OCV−V_min)/R0²` 传播得到的期望 std 均值
- `ratio = empirical / propagated`：理想接近 1

偏离说明一阶近似不够（或 R0_std 校准需要进一步按 SOC 分层）。

## 6. 分层统计口径

与 §7 保持一致：

- SOC 分箱：`[5, 30), [30, 70), [70, 95]`
- C-rate 分箱：`<0.5C, 0.5-2C, >2C`（`I_nom = 150 A`）

每个分箱汇报：`sop_mae_w / sop_signed_bias_w / sop_rel_err_mae_pct / sop_ci_coverage_pct`。

## 7. 方向性风险判定

`signed bias` 主导 SOP 论文工程结论：

- `SOP_signed_bias > 0` → 高估 `SOP` → **过流/过放风险**（乐观）
- `SOP_signed_bias < 0` → 低估 `SOP` → **可用功率保守**（安全但浪费）

按 `(base, noise)` 枚举每个案例的方向标签，得到直接给论文使用的风险分类表。

## 8. 输出清单

- [sop_case_summary.csv](tables/sop_case_summary.csv)：每个 (工况, 噪声) 的 SOP MAE / RMSE / signed bias / 相对误差 / CI coverage
- [sop_soc_segment.csv](tables/sop_soc_segment.csv)：按 SOC 分段
- [sop_crate_segment.csv](tables/sop_crate_segment.csv)：按 C-rate 分段
- [sop_propagation_check.csv](tables/sop_propagation_check.csv)：传播一致性
- [sop_direction_risk.csv](tables/sop_direction_risk.csv)：方向性风险
- `figures/`：热图、方向风险条形图、代表性 SOP 轨迹

## 9. 与 `ECM_SOP_Unified/src/sop/sop_solver.py` 的关系

该解算器提供更完整的 SOP 数值求解（含温度、电流上限、非线性电压约束）。本论文这一轮为了让"`R0 误差 → SOP 误差`"传播关系保持闭式，**不**使用该解算器；只在后续如果需要带温度/电流限的完整 SOP 验证时才接入。
