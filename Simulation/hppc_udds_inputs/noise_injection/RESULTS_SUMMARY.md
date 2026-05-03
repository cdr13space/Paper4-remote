# 当前实验结果总结

本文档总结当前这条 `HPPC + UDDS` 实验链的基本情况，目的是快速说明：

- 现在已经完成了哪些步骤
- 产出了哪些数据、图和统计表
- 当前可以给出的主要结论
- 目前仍需保留的风险与限制

## 1. 当前实验链概况

当前实验链位于：

- [Simulation/hppc_udds_inputs](/home/chendaren/data/Paper4-remote/Simulation/hppc_udds_inputs)
- [Simulation/hppc_udds_inputs/noise_injection](/home/chendaren/data/Paper4-remote/Simulation/hppc_udds_inputs/noise_injection)

与前面已经废弃的 `B1-B4` 合成工况不同，这一版只保留两类输入基底：

1. `HPPC_standard`
2. `UDDS_c_rate_mapped`

其中：

- `HPPC_standard` 采用文档化的标准脉冲结构，初始 `SOC = 0.9`，终止约 `SOC = 0.1`
- `UDDS_c_rate_mapped` 使用本地 `UDDS.csv` 作为电池电流代理轨迹，按 `5Ah -> 150Ah` 做 `C-rate` 映射，并从 `100% SOC` 重复到 `0%`

## 2. 基底数据情况

基底仿真清单在：

- [simulation_manifest.csv](/home/chendaren/data/Paper4-remote/Simulation/hppc_udds_inputs/tables/simulation_manifest.csv)

当前两组基底的规模如下：

### HPPC_standard

- 数据文件：[HPPC_standard_simulation_dataset.csv](/home/chendaren/data/Paper4-remote/Simulation/hppc_udds_inputs/datasets/HPPC_standard_simulation_dataset.csv)
- 时长约：`8.91 h`
- 样本数：`32064`
- 最大放电脉冲：`750 A = 5C`
- 最大回充脉冲：`-562.5 A = -3.75C`
- 最大倍率：`5C`

### UDDS_c_rate_mapped

- 数据文件：[UDDS_c_rate_mapped_simulation_dataset.csv](/home/chendaren/data/Paper4-remote/Simulation/hppc_udds_inputs/datasets/UDDS_c_rate_mapped_simulation_dataset.csv)
- 时长约：`12.56 h`
- 样本数：`45210`
- 电流范围约：`-90.504 A ~ 143.928 A`
- 最大倍率约：`0.96C`
- `SOC` 从 `1.0` 重复放电到 `0.0`

对应输入图在：

- [HPPC_standard_current_voltage.png](/home/chendaren/data/Paper4-remote/Simulation/hppc_udds_inputs/figures/HPPC_standard_current_voltage.png)
- [UDDS_c_rate_mapped_current_voltage.png](/home/chendaren/data/Paper4-remote/Simulation/hppc_udds_inputs/figures/UDDS_c_rate_mapped_current_voltage.png)

## 3. 噪声注入情况

噪声注入清单在：

- [noise_injection_manifest.csv](/home/chendaren/data/Paper4-remote/Simulation/hppc_udds_inputs/noise_injection/tables/noise_injection_manifest.csv)

当前总共生成：

- `2` 个基底工况
- `14` 个噪声案例
- 合计 `28` 份含噪声数据集

### 对称噪声案例

- `U_LOW / U_MID / U_HIGH`
- `I_LOW / I_MID / I_HIGH`
- `BIAS`
- `OUTLIER`
- `DUAL_MID`
- `STRESS`

### 新增非对称噪声案例

- `U_ASYM`
- `I_ASYM`
- `DUAL_ASYM`
- `STRESS_ASYM`

这些非对称案例使用了正负方向尺度不同的 split-normal 噪声，而不是简单高斯白噪声。

噪声数据图在：

- [figures](/home/chendaren/data/Paper4-remote/Simulation/hppc_udds_inputs/noise_injection/figures)

## 4. 辨识与误差带输出

当前已经完成在线辨识，并输出了逐点 `R0 / DCR` 估计与 `95% CI` 误差带。

主要结果目录：

- 逐点辨识结果：[identification](/home/chendaren/data/Paper4-remote/Simulation/hppc_udds_inputs/noise_injection/error_analysis/identification)
- 单案例汇总：[noise_error_case_summary_with_degradation.csv](/home/chendaren/data/Paper4-remote/Simulation/hppc_udds_inputs/noise_injection/error_analysis/tables/noise_error_case_summary_with_degradation.csv)
- 按噪声类型汇总：[noise_error_noise_case_rollup.csv](/home/chendaren/data/Paper4-remote/Simulation/hppc_udds_inputs/noise_injection/error_analysis/tables/noise_error_noise_case_rollup.csv)
- 总览图：[noise_error_analysis_summary.png](/home/chendaren/data/Paper4-remote/Simulation/hppc_udds_inputs/noise_injection/error_analysis/figures/noise_error_analysis_summary.png)

轨迹图已经按新的展示要求重画：

- 横轴：`SOC [%]`，从 `100 -> 0`
- 真实 `R0`：散点
- 估计 `DCR/R0`：曲线
- `95% CI`：阴影

轨迹图目录：

- [r0_trajectory](/home/chendaren/data/Paper4-remote/Simulation/hppc_udds_inputs/noise_injection/error_analysis/figures/r0_trajectory)

精选图目录：

- [r0_trajectory_selected](/home/chendaren/data/Paper4-remote/Simulation/hppc_udds_inputs/noise_injection/error_analysis/figures/r0_trajectory_selected)

## 5. 当前主要结论

### 5.1 UDDS 工况整体更适合作为主结果

从当前统计表看，`UDDS_c_rate_mapped` 的辨识明显比 `HPPC_standard` 更稳定，也更适合作为主结论展示工况。

`UDDS` 在 `CLEAN` 情况下：

- `MAE ≈ 0.155 mΩ`
- `RMSE ≈ 0.294 mΩ`
- `stable_ratio ≈ 99.996%`

这说明当前参数初始化与遗忘因子调整后，`UDDS` 工况已经可以比较平稳地输出 `R0/DCR` 估计轨迹。

### 5.2 HPPC 工况仍然更像“困难工况/对照工况”

`HPPC` 在 `CLEAN` 情况下：

- `MAE ≈ 0.296 mΩ`
- `RMSE ≈ 0.367 mΩ`
- `stable_ratio ≈ 88.77%`
- `95% CI coverage ≈ 29.24%`

从表面上看，点估计误差并不算特别大，但误差带覆盖率偏低，说明这条工况对当前模型和不确定度估计都更苛刻，更适合做“受限工况/边界案例”说明，而不是主结果工况。

### 5.3 电压噪声比电流噪声更容易拉宽误差带

在汇总表中，`U_LOW / U_MID / U_HIGH` 随噪声强度增加，`CI` 宽度和覆盖率都明显上升。说明电压端噪声更直接作用于当前的电压驱动辨识器，使区间估计显著变宽。

### 5.4 电流噪声对 HPPC 的破坏更明显

在 `HPPC` 下，`I_LOW / I_MID / I_HIGH / I_ASYM` 会把 `MAE` 和 `RMSE` 拉得很高。例如：

- `HPPC + I_HIGH`：`MAE ≈ 9.90 mΩ`
- `HPPC + I_ASYM`：`MAE ≈ 8.29 mΩ`

这表明在大脉冲条件下，电流测量扰动会被更强地放大到 `DCR` 估计里。

### 5.5 非对称噪声已经形成独立比较组

当前非对称噪声已经可单独和对称噪声对照：

- `U_ASYM` 对照 `U_MID/U_HIGH`
- `I_ASYM` 对照 `I_MID/I_HIGH`
- `DUAL_ASYM` 对照 `DUAL_MID`
- `STRESS_ASYM` 对照 `STRESS`

这使得后续可以专门讨论：

- 噪声方向不对称是否会改变 `R0` 偏差方向
- 非对称电压噪声与非对称电流噪声哪一类影响更大
- 极端混合条件下 `STRESS_ASYM` 是否比对称 `STRESS` 更接近真实场景

## 6. 当前仍需保留的风险

最重要的风险没有消失，仍然必须保留：

- 当前 `150Ah` 输入与 ECM 参数表量级可能没有完全对齐

这个问题已经记录在：

- [RESULT_NOTES.md](/home/chendaren/data/Paper4-remote/Simulation/hppc_udds_inputs/RESULT_NOTES.md)

具体表现是：

- `HPPC` 和 `UDDS` 在基底仿真中都出现过负端电压
- `HPPC` 尤其严重

因此，当前误差分析的结论应解释为：

- 这是一条已经完整跑通的实验链
- 可以用于比较不同噪声类型、不同工况下的相对表现
- 但不宜把所有绝对误差都直接解释成最终物理真实性能结论

## 7. 误差诊断补充（2026-04-20 新增）

原 §4 的 `MAE / RMSE / CI coverage` 是整段平均，为了串联到 `SOP`（低 `SOC`、大 `C-rate` 才是敏感区），新增四件诊断。脚本与产出：

- 诊断脚本：[run_error_diagnostics.py](/home/chendaren/data/Paper4-remote/Simulation/hppc_udds_inputs/noise_injection/run_error_diagnostics.py)
- 诊断表目录：[diagnostics/tables](/home/chendaren/data/Paper4-remote/Simulation/hppc_udds_inputs/noise_injection/error_analysis/diagnostics/tables)
- 诊断图目录：[diagnostics/figures](/home/chendaren/data/Paper4-remote/Simulation/hppc_udds_inputs/noise_injection/error_analysis/diagnostics/figures)

### 7.1 CI 可信度校准

- 表：[ci_calibration.csv](/home/chendaren/data/Paper4-remote/Simulation/hppc_udds_inputs/noise_injection/error_analysis/diagnostics/tables/ci_calibration.csv)
- 图：[ci_calibration.png](/home/chendaren/data/Paper4-remote/Simulation/hppc_udds_inputs/noise_injection/error_analysis/diagnostics/figures/ci_calibration.png)

对每个 `(工况, 噪声)` 计算 `z = r0_error / r0_std`，报告 `z_mean / z_std / 1σ 覆盖率 / 2σ 覆盖率 / 95% CI 覆盖率` 与名义值的对比。

关键发现：

- `HPPC + CLEAN`：`z_std ≈ 13.1`，实际 `1σ` 覆盖率仅 `27.55%`（名义 `68.27%`），不确定度估计严重**偏紧** —— §5.2 里 `29.24%` 的 CI 覆盖率正是这个本底问题，不是噪声造成的。
- `UDDS + CLEAN`：`z_mean ≈ 2.97`，`z_std ≈ 2.70`，存在**系统性正偏**且 `r0_std` 低估约 `2.7` 倍。这条对下游 `SOP` 很关键，意味着即便 `MAE` 很小，方向性误差依然存在。
- `HPPC + I_HIGH/I_MID/I_ASYM`：`z_std` 达到 `10^3` 量级，`r0_std` 已经完全失去意义。
- `HPPC + DUAL_MID / STRESS / STRESS_ASYM`：`2σ` 覆盖率接近 `100%`，CI 反而**过保守**。

结论：CI 不能直接拿去推 `SOP` 区间，必须做重校准（方差缩放或后验重估），否则 `SOP` 误差带没有物理意义。

### 7.2 `SOC` 分段误差

- 表：[soc_segment_summary.csv](/home/chendaren/data/Paper4-remote/Simulation/hppc_udds_inputs/noise_injection/error_analysis/diagnostics/tables/soc_segment_summary.csv)
- 图：[soc_segment_mae.png](/home/chendaren/data/Paper4-remote/Simulation/hppc_udds_inputs/noise_injection/error_analysis/diagnostics/figures/soc_segment_mae.png)、[soc_segment_signed_bias.png](/home/chendaren/data/Paper4-remote/Simulation/hppc_udds_inputs/noise_injection/error_analysis/diagnostics/figures/soc_segment_signed_bias.png)

分箱：`0-10% / 10-30% / 30-70% / 70-100%`。关键发现：

- `HPPC + I_HIGH`：整段 `MAE ≈ 9.90 mΩ`，但 `70-100% SOC` 段 `MAE ≈ 19.37 mΩ`，`signed bias ≈ -19.35 mΩ`（严重**低估** `R0`）。这是 `SOP` 场景里最危险的方向：低估 `R0 → 高估 SOP →` 过流/过放风险。
- `UDDS + CLEAN`：`0-10% SOC` 段 `MAE ≈ 0.59 mΩ`（整段 `0.15`），且 `signed bias` 翻到 `+0.57 mΩ`。`SOP` 恰好在低 `SOC` 端最敏感。
- `HPPC + U_HIGH`：`signed bias` 在 `10-30% SOC` 为 `-0.38 mΩ`、`70-100% SOC` 为 `+0.83 mΩ`，方向随 `SOC` **翻转**。整段平均会相互抵消，这是论文里必须点出的陷阱。

### 7.3 `C-rate` 分段误差

- 表：[crate_segment_summary.csv](/home/chendaren/data/Paper4-remote/Simulation/hppc_udds_inputs/noise_injection/error_analysis/diagnostics/tables/crate_segment_summary.csv)
- 图：[crate_segment_mae.png](/home/chendaren/data/Paper4-remote/Simulation/hppc_udds_inputs/noise_injection/error_analysis/diagnostics/figures/crate_segment_mae.png)

分箱：`<0.5C / 0.5-2C / >2C`（按 `150 Ah` 额定容量折算）。

- `HPPC + I_HIGH`：`<0.5C` 段 `MAE ≈ 10.89 mΩ`，`0.5-2C` 段 `0.20 mΩ`，`>2C` 段 `0.025 mΩ`。**倍率越大反而越准**，因为信噪比随脉冲幅度上升。
- `UDDS`：电流基本落在 `<0.5C / 0.5-2C` 两段，`>2C` 为空。这决定了 `UDDS` 不能独立承担大倍率 `SOP` 验证，需要保留 `HPPC` 的大脉冲段。
- 工程含义：`SOP` 峰值功率场景对应大电流，`R0` 估计在该窗口下精度反而是最好的；`SOP` 论文核心结论应**落在大 `C-rate` 窗口**而不是整段平均。

### 7.4 偏差归因（结构项 vs 测量噪声项）

- 表：[bias_attribution.csv](/home/chendaren/data/Paper4-remote/Simulation/hppc_udds_inputs/noise_injection/error_analysis/diagnostics/tables/bias_attribution.csv)
- 图：[bias_attribution.png](/home/chendaren/data/Paper4-remote/Simulation/hppc_udds_inputs/noise_injection/error_analysis/diagnostics/figures/bias_attribution.png)

粗拆分：以对应基底的 `CLEAN` 作为 `Δ_struct`（结构项近似），`noise − clean` 为 `Δ_EIV`（测量噪声贡献）。关键发现：

- `HPPC` 下 `I_*` 与 `DUAL_*` 的 `Δ_EIV` 占总 signed bias `> 93%`，即**电流测量噪声主导**，模型结构项是小量。
- `HPPC + U_*` 的结构项与 EIV 项**符号相反**（`Δ_struct ≈ -0.21 mΩ`，`Δ_EIV > 0`），电压噪声部分抵消了结构偏差，这是 HPPC `U_MID/U_HIGH` signed bias 看起来偏小的真实原因，不是"性能好"。
- `UDDS` 下所有 noise case 的 `Δ_EIV` 相对总 bias 都 `< 6%`，说明 `UDDS` 的总偏差几乎全部来自结构项（模型或尺度问题），与噪声强度基本无关。这和 §6 的 `150Ah` 尺度风险直接对应。

### 7.5 这一节对 `SOP` 的直接含义

1. CI 须重校准 → `SOP` 区间才能引用（`r0_std` 直接外推不行）。
2. 用 `signed bias` 按 `SOC` 分段讨论 → `SOP` 的"偏乐观 / 偏保守"方向性判断。
3. 大 `C-rate` 窗口作为 `SOP` 主战场 → 论文结果图应聚焦该窗口，而不是整段 MAE。
4. `UDDS` 的偏差是结构项（尺度未对齐），必须和 §6 的 `150 Ah` 风险一起收口；`HPPC` 的偏差是 EIV 项，是传感器敏感性的故事。

## 8. 建议的后续方向

1. 基于 §7 的四个补丁（CI 校准、SOC 分段、C-rate 分段、偏差归因）写 `RESULTS_ANALYSIS.md`。
2. 专门比较"对称噪声 vs 非对称噪声"（§5.5），结合 §7.4 的归因结果。
3. 写 `r0_to_sop.py` 映射脚本（`P_max = V_min · (V_oc − V_min) / (R0 + R_dyn)` 一阶传播），复用 §7.1 校准后的 `r0_std` 推 `SOP` 误差带。
4. `UDDS` 精选 4 到 6 张图整理成论文结果图；同步准备 `HPPC` 大 `C-rate` 窗口的 `SOP` 证据图。
5. 如果要提升物理可信度，再回头校正 `150 Ah` 对应的 ECM 参数尺度（§6 风险）。

## 9. 当前最推荐查看的文件

如果只想快速把握现状，建议先看这几处：

- [simulation_manifest.csv](/home/chendaren/data/Paper4-remote/Simulation/hppc_udds_inputs/tables/simulation_manifest.csv)
- [noise_injection_manifest.csv](/home/chendaren/data/Paper4-remote/Simulation/hppc_udds_inputs/noise_injection/tables/noise_injection_manifest.csv)
- [noise_error_case_summary_with_degradation.csv](/home/chendaren/data/Paper4-remote/Simulation/hppc_udds_inputs/noise_injection/error_analysis/tables/noise_error_case_summary_with_degradation.csv)
- [noise_error_noise_case_rollup.csv](/home/chendaren/data/Paper4-remote/Simulation/hppc_udds_inputs/noise_injection/error_analysis/tables/noise_error_noise_case_rollup.csv)
- [ci_calibration.csv](/home/chendaren/data/Paper4-remote/Simulation/hppc_udds_inputs/noise_injection/error_analysis/diagnostics/tables/ci_calibration.csv)
- [soc_segment_summary.csv](/home/chendaren/data/Paper4-remote/Simulation/hppc_udds_inputs/noise_injection/error_analysis/diagnostics/tables/soc_segment_summary.csv)
- [crate_segment_summary.csv](/home/chendaren/data/Paper4-remote/Simulation/hppc_udds_inputs/noise_injection/error_analysis/diagnostics/tables/crate_segment_summary.csv)
- [bias_attribution.csv](/home/chendaren/data/Paper4-remote/Simulation/hppc_udds_inputs/noise_injection/error_analysis/diagnostics/tables/bias_attribution.csv)
- [r0_trajectory_selected](/home/chendaren/data/Paper4-remote/Simulation/hppc_udds_inputs/noise_injection/error_analysis/figures/r0_trajectory_selected)
