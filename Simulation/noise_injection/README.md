# Noise Injection Datasets

该目录对应 [实验清单](../../docs/planning/实验清单.md) 第 3 节“噪声注入实验”，并与原始无噪声仿真数据分开存放。

输入来源：
- `Simulation/experiment_checklist/datasets/*_simulation_dataset.csv`

输出结构：
- `datasets/`：逐个基准工况生成的噪声注入版数据集
- `tables/noise_case_catalog.csv`：噪声参数配置表
- `tables/noise_injection_manifest.csv`：每个输出文件的参数与统计量
- `tables/noise_case_rollup.csv`：按噪声类型汇总的总体统计
- `figures/`：每个含噪声数据集对应的电流-电压图
- `error_analysis/`：R0 在线辨识、误差统计、覆盖率和汇总图表

当前覆盖的实验类型：
- `3.1` 电压测量噪声注入：`U_LOW`、`U_MID`、`U_HIGH`
- `3.2` 电流测量噪声注入：`I_LOW`、`I_MID`、`I_HIGH`
- `3.3` 偏置误差注入：`BIAS`
- `3.4` 异常点注入：`OUTLIER`
- `3.5` 噪声组合实验：`DUAL_MID`、`STRESS`

数据列说明：
- `U_true_v`、`I_true_a`：无噪声参考量
- `U_meas_v`、`I_meas_a`：加入噪声后的测量量
- `U_gaussian_noise_v`、`I_gaussian_noise_a`：零均值高斯噪声
- `U_bias_v`、`I_bias_a`：静态偏置项
- `U_outlier_v`、`I_outlier_a`：毛刺项
- `U_noise_total_v`、`I_noise_total_a`：总注入误差

重新生成数据：

```bash
python Simulation/noise_injection/generate_noise_injection_datasets.py
```

批量绘制电流-电压图：

```bash
python Simulation/noise_injection/plot_noise_injection_datasets.py
```

运行误差分析实验：

```bash
python Simulation/noise_injection/run_noise_error_analysis.py
```

绘制估计过程图（时间-内阻-误差带）：

```bash
python Simulation/noise_injection/plot_r0_estimation_trajectories.py
```

运行偏差分解分析（结构偏差 + EIV 偏差 + 去偏结果）：

```bash
python Simulation/noise_injection/run_bias_decomposition_analysis.py
```
