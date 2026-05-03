# SOP 结果分析

> 最新重跑说明：当前 SOP 结果已切换为带可信度门控的 `r0_smooth_ohm` 及其 `r0_smooth_ci_low_ohm / r0_smooth_ci_high_ohm` 直接传播；平滑系数 `alpha = 0.005`。SOP 电压下限为 `2.0 V`，统计窗口为 `5%–95% SOC`，不再使用 diagnostics 中旧的 `z_std` 做二次校准。最新数值以 `tables/sop_case_summary.csv` 为准。

本文档对当前 `HPPC + UDDS` 链路下的 `SOP` 传播结果做集中分析。这里的 `SOP` 不是直接调用完整 `sop_solver.py` 的多约束数值求解，而是按照 [sop_spec.md](/home/chendaren/data/Paper4-remote/Simulation/hppc_udds_inputs/noise_injection/error_analysis/sop/sop_spec.md) 中定义的闭式近似：

`SOP_dis = V_min * (OCV - V_min) / R0`

因此，这一节的核心问题是：

- `R0 / DCR` 误差经过一阶传播以后，会把 `SOP` 拉偏多少
- 这种偏差是乐观还是保守
- 哪些工况和噪声组合还能用于论文主结论，哪些只能当作失败或边界案例

## 1. 结果文件位置

主要表格：

- [sop_case_summary.csv](/home/chendaren/data/Paper4-remote/Simulation/hppc_udds_inputs/noise_injection/error_analysis/sop/tables/sop_case_summary.csv)
- [sop_soc_segment.csv](/home/chendaren/data/Paper4-remote/Simulation/hppc_udds_inputs/noise_injection/error_analysis/sop/tables/sop_soc_segment.csv)
- [sop_crate_segment.csv](/home/chendaren/data/Paper4-remote/Simulation/hppc_udds_inputs/noise_injection/error_analysis/sop/tables/sop_crate_segment.csv)
- [sop_direction_risk.csv](/home/chendaren/data/Paper4-remote/Simulation/hppc_udds_inputs/noise_injection/error_analysis/sop/tables/sop_direction_risk.csv)
- [sop_propagation_check.csv](/home/chendaren/data/Paper4-remote/Simulation/hppc_udds_inputs/noise_injection/error_analysis/sop/tables/sop_propagation_check.csv)

主要图：

- [sop_case_heatmap.png](/home/chendaren/data/Paper4-remote/Simulation/hppc_udds_inputs/noise_injection/error_analysis/sop/figures/sop_case_heatmap.png)
- [sop_soc_segment_mae.png](/home/chendaren/data/Paper4-remote/Simulation/hppc_udds_inputs/noise_injection/error_analysis/sop/figures/sop_soc_segment_mae.png)
- [sop_soc_segment_signed_bias.png](/home/chendaren/data/Paper4-remote/Simulation/hppc_udds_inputs/noise_injection/error_analysis/sop/figures/sop_soc_segment_signed_bias.png)
- [sop_crate_segment_mae.png](/home/chendaren/data/Paper4-remote/Simulation/hppc_udds_inputs/noise_injection/error_analysis/sop/figures/sop_crate_segment_mae.png)
- [sop_direction_risk.png](/home/chendaren/data/Paper4-remote/Simulation/hppc_udds_inputs/noise_injection/error_analysis/sop/figures/sop_direction_risk.png)
- [sop_propagation_check.png](/home/chendaren/data/Paper4-remote/Simulation/hppc_udds_inputs/noise_injection/error_analysis/sop/figures/sop_propagation_check.png)

代表性轨迹：

- [sop_trajectory_UDDS_CLEAN.png](/home/chendaren/data/Paper4-remote/Simulation/hppc_udds_inputs/noise_injection/error_analysis/sop/figures/sop_trajectory_UDDS_CLEAN.png)
- [sop_trajectory_UDDS_DUAL_ASYM.png](/home/chendaren/data/Paper4-remote/Simulation/hppc_udds_inputs/noise_injection/error_analysis/sop/figures/sop_trajectory_UDDS_DUAL_ASYM.png)
- [sop_trajectory_HPPC_CLEAN.png](/home/chendaren/data/Paper4-remote/Simulation/hppc_udds_inputs/noise_injection/error_analysis/sop/figures/sop_trajectory_HPPC_CLEAN.png)
- [sop_trajectory_HPPC_I_HIGH.png](/home/chendaren/data/Paper4-remote/Simulation/hppc_udds_inputs/noise_injection/error_analysis/sop/figures/sop_trajectory_HPPC_I_HIGH.png)
- [sop_trajectory_HPPC_STRESS_ASYM.png](/home/chendaren/data/Paper4-remote/Simulation/hppc_udds_inputs/noise_injection/error_analysis/sop/figures/sop_trajectory_HPPC_STRESS_ASYM.png)

## 2. 主结论概览

### 2.1 UDDS 可以作为 SOP 主结果工况

`UDDS_c_rate_mapped` 在所有噪声案例下都保持了很稳定的 `SOP` 传播表现。

`CLEAN` 情况下：

- `SOP MAE ≈ 0.126 W`
- `signed bias ≈ -0.108 W`
- `relative MAE ≈ 0.245%`
- `CI coverage ≈ 90.61%`
- `calibration_ok = True`

这说明 `UDDS` 下的 `R0` 误差虽然存在，但传播到 `SOP` 后仍然是小误差量级，已经足够作为论文中的主结果工况。

### 2.2 HPPC 只能作为对照或边界工况

`HPPC_standard` 的 `SOP` 结果分成两类：

- 电压噪声类和部分组合噪声类还可以分析
- 电流噪声类会直接炸掉，传播到 `SOP` 后出现数量级失控

例如：

- `HPPC + CLEAN`：`SOP MAE ≈ 0.38 W`
- `HPPC + U_HIGH`：`SOP MAE ≈ 0.83 W`
- `HPPC + I_HIGH`：`SOP MAE ≈ 1.66e7 W`
- `HPPC + I_ASYM`：`SOP MAE ≈ 6.82e6 W`

后两者已经不是“误差变大”，而是说明在当前 `HPPC` 大脉冲条件下，`R0` 估计一旦被电流噪声打坏，经 `1/R0` 传播以后会导致 `SOP` 结果彻底失真。

因此，`HPPC` 的论文角色更合适是：

- 展示强激励下的敏感性和失败边界
- 作为 `UDDS` 的困难对照组

而不是承担主结论工况。

## 3. UDDS 的具体结论

### 3.1 对称噪声与非对称噪声下都保持稳定

`UDDS` 下各案例的 `SOP MAE` 大致都在 `0.125 ~ 0.149 W` 之间，差异不大：

- `CLEAN`：`0.126 W`
- `U_HIGH`：`0.138 W`
- `U_ASYM`：`0.135 W`
- `DUAL_ASYM`：`0.133 W`
- `STRESS`：`0.149 W`
- `STRESS_ASYM`：`0.138 W`

说明对于当前这条 `UDDS 100% -> 0%` 工况，噪声主要改变的是置信区间宽度与覆盖率，而不是把 `SOP` 点估计本身严重拖偏。

### 3.2 UDDS 的 signed bias 始终为负，属于保守方向

`UDDS` 下所有案例的 `sop_signed_bias_w` 都是负值，大约在 `-0.097 W ~ -0.119 W` 之间。

这意味着：

- 估计的 `SOP` 普遍略低于真值
- 当前误差方向是**保守**的
- 从工程角度看，这比“高估 SOP”安全得多

因此，如果论文要讨论“风险方向”，`UDDS` 的主结论可以明确写成：

- 当前误差主要表现为轻微保守，而不是危险的过乐观高估

### 3.3 电压噪声更明显地拉宽了 SOP 区间

在 `UDDS` 下：

- `U_HIGH` 的 `CI coverage ≈ 99.36%`
- `U_ASYM` 的 `CI coverage ≈ 97.04%`
- `DUAL_MID` 的 `CI coverage ≈ 96.34%`
- `STRESS_ASYM` 的 `CI coverage ≈ 98.78%`

相比之下：

- `CLEAN / I_LOW / I_MID / I_HIGH / BIAS` 都在 `90%` 左右

这和前面的 `R0` 结论一致：电压噪声更直接进入电压驱动辨识器，因此更容易放大到不确定度区间，而不是大量改变点估计。

## 4. HPPC 的具体结论

### 4.1 HPPC 的电压噪声类结果尚可解释

在 `HPPC` 下，`U_LOW / U_MID / U_HIGH / U_ASYM` 仍然保持在可解释区间：

- `U_LOW`：`SOP MAE ≈ 0.52 W`
- `U_MID`：`SOP MAE ≈ 0.78 W`
- `U_HIGH`：`SOP MAE ≈ 0.83 W`
- `U_ASYM`：`SOP MAE ≈ 0.78 W`

这些结果说明：

- `HPPC` 本身是困难工况，但在纯电压噪声作用下仍能维持基本可用的 `SOP` 传播
- 非对称电压噪声 `U_ASYM` 和中档对称电压噪声 `U_MID` 的影响量级接近

### 4.2 HPPC 的电流噪声会把 SOP 推向失真区

`HPPC + I_LOW/I_MID/I_HIGH/I_ASYM` 全部表现为极端乐观高估：

- `I_LOW`：`SOP signed bias ≈ +4.22e4 W`
- `I_MID`：`≈ +4.22e6 W`
- `I_HIGH`：`≈ +1.66e7 W`
- `I_ASYM`：`≈ +6.82e6 W`

这意味着当前 `HPPC` 下如果电流测量受到明显扰动，`R0` 估计会被压得过小，而 `SOP ∝ 1/R0`，于是最终 `SOP` 会被严重高估，属于最危险的一类失败模式。

这是论文里非常有价值的一点：

- `HPPC` 不只是“误差更大”
- 它的误差方向是**乐观型**
- 工程风险是直接的过流/过放能力高估

### 4.3 HPPC 的部分组合噪声也具有明显风险

除了电流噪声，`DUAL_MID / DUAL_ASYM / STRESS / STRESS_ASYM` 也都保留了明显正偏：

- `DUAL_MID`：`signed bias ≈ +79.8 W`
- `DUAL_ASYM`：`≈ +42.6 W`
- `STRESS`：`≈ +159.1 W`
- `STRESS_ASYM`：`≈ +103.0 W`

其中：

- `DUAL_ASYM` 相比 `DUAL_MID` 明显减轻了一部分幅值
- `STRESS_ASYM` 也比 `STRESS` 稍弱

说明非对称噪声并不一定比对称噪声更坏，它会改变误差结构，有时反而降低绝对过估幅度。这一点很适合在论文里作为“噪声形态影响结果方向和幅值”的补充讨论。

## 5. 分段结果的意义

### 5.1 按 SOC 分段

`SOC` 分段图和表说明：

- `HPPC` 在高 `SOC` 段通常更容易出现大幅偏差
- `UDDS` 的三段差异明显小得多，说明它的 `SOP` 传播更均匀稳定

对于论文写法，建议把 `SOC` 分段主要用来支撑：

- `UDDS` 结果在全 `SOC` 区间都较稳
- `HPPC` 在局部区间更容易出问题，因此不宜作为主标定工况

### 5.2 按 C-rate 分段

`C-rate` 分段结果则进一步说明：

- `HPPC` 的极端问题主要与高脉冲大电流区相关
- `UDDS` 的倍率范围更温和，因此 `SOP` 误差保持小幅且可控

这和整个实验链的逻辑是一致的：

- `UDDS` 更适合描述日常动态运行下的在线 `R0 -> SOP` 传播
- `HPPC` 更适合作为极限激励或边界失败工况

## 6. CI 传播的一致性

传播一致性检查在：

- [sop_propagation_check.csv](/home/chendaren/data/Paper4-remote/Simulation/hppc_udds_inputs/noise_injection/error_analysis/sop/tables/sop_propagation_check.csv)
- [sop_propagation_check.png](/home/chendaren/data/Paper4-remote/Simulation/hppc_udds_inputs/noise_injection/error_analysis/sop/figures/sop_propagation_check.png)

这里的关键作用不是证明“传播非常完美”，而是区分哪些案例还能作为可信区间结果使用。

当前结论是：

- `UDDS` 多数案例 `calibration_ok = True`，因此 `SOP CI` 可以继续用于主结论
- `HPPC` 中大量电流噪声相关案例 `calibration_ok = False`，不应把这些区间结果当成可靠置信区间解释

这意味着在论文中，`SOP` 区间的正式结论应主要建立在：

- `UDDS`
- `HPPC` 中校准仍有效的少数案例

而不是所有案例一视同仁。

## 7. 当前最适合写进论文的 SOP 结论

如果压缩成论文式表达，当前最稳的结论是：

1. `UDDS` 工况下，`R0/DCR` 误差传播到 `SOP` 后仍保持在小误差量级，`SOP` 相对误差约为 `0.25%` 左右，且误差方向整体偏保守。
2. `HPPC` 工况对电流噪声极其敏感，`R0` 低估会通过 `1/R0` 关系被显著放大为 `SOP` 高估，因此该工况更适合用于表征最坏情形和安全风险，而不宜作为主展示工况。
3. 非对称噪声已经形成独立对照组，结果表明噪声分布形态不仅影响误差大小，还会改变误差方向和区间覆盖行为。

## 8. 下一步建议

如果继续把 `SOP` 部分往论文最终版推进，最值得做的是：

1. 写一版更正式的 `SOP_RESULTS_SECTION.md`，直接采用论文语言。
2. 从现有图中再精选 `3~5` 张作为最终配图。
3. 如果要进一步增强物理真实性，再考虑把当前闭式 `R0 -> SOP` 近似，和完整 `sop_solver.py` 的多约束数值解做一轮对照。
