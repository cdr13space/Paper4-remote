# ECM_SOP_Unified 工作日志

> 记录时间：2026-04-12

---

## 一、已完成任务

### 1.1 项目架构分析与创新点文档

**输出文件**：`../analysis/ECM_SOP_Unified_架构分析与创新点.md`

完成内容：
- 逐文件阅读了 `ECM_SOP_Unified/` 下全部源码（src/、scripts/、tests/、config/）
- 输出了 8 节分析文档：架构总览、模块评估、可行性评估（含风险表）、优化空间（5 类）、3 个核心创新点、论文框架建议、优先级工作清单、结论
- 确认最小端到端管线可运行（scripts 01→03→05→06 产出 CSV 和图表）
- 识别了关键缺口：teacher 模块未实现、SOP 仅单点输出、参数恢复数值不稳定、单温度数据局限

### 1.2 SOP 求解加速修改方案

**输出文件**：`../experiments/SOP求解加速_修改方案.md`

完成内容：
- 分析了三代 SOP 求解方式的瓶颈：SPMe+二分搜索（20min）→ GPR 加速版（13min）→ ECM+二分搜索（1600 次模型步/solve）
- 提出五层可堆叠方法改进方案：
  - 第一层：恒流闭式响应替代逐步仿真（消除内层 10 步循环）
  - 第二层：Safeguarded Newton 替代二分搜索（40 次→3~5 次迭代，含 R_eff 推导和收敛性分析）
  - 第三层：多约束联合搜索 + 活跃约束图谱（3 次独立搜索→1 次联合搜索）
  - 第四层：Predictor-Corrector 时序估计（隐函数定理推导状态灵敏度，稳态每步 1 次评估）
  - 第五层：SOP 置信区间解析传播（R0 方差→SOP 方差一阶传播公式）
- 设计了完整的消融实验矩阵（6 种配置 × 5 种工况）
- 给出了论文叙事框架和与现有文献的定位对比表

### 1.3 Figures 结果诊断分析

**未写入文件，分析结论在对话中给出。**

逐图分析了 `results/figures/` 下全部 7 张图：

| 图表 | 核心问题 |
|------|---------|
| `fig_state_estimation_overview` | SOC 估计系统性偏高（71.8% 时间 > 1.0），电压 MAE=25.8mV，末端恶化至 125mV |
| `fig_sop_validation_overview` | 放电 SOP 29.6% 卡在 300A 上限，频繁尖刺，充电 SOP 大量为 0 或 -200A |
| `fig_dcr_snapshot` | 静态 R0=0.0514mΩ 与 config 默认 1.5mΩ 相差 30 倍 |
| `fig_experiment_summary_pilot_core` | 放电 SOP MAE 达 25~200A，Parity 图大量偏离对角线 |
| `fig_experiment_diagnostics_pilot_core` | 低 SOC 区域误差 175~200A，高 SOC 区域 5~50A |
| `fig_sop_demo_style_validation` | 放电 SOP 从 300A 逐步下降但带大量尖刺 |
| `fig_sop_demo_style_benchmark` | 加速方法 vs 基线存在 100~200A 偏差尖刺 |

**定位到根本原因链**：

```
数据源化学体系不匹配（LFP vs NMC）
    ↓
OCV 表：LFP 磷酸铁锂（2.93~3.50V，平台 3.30V）
动态数据：NMC 三元锂 pybamm OKane2022（2.34~4.25V）
    ↓
容量不匹配：config 50Ah（LFP）vs 实际 5Ah（NMC pybamm）
    ↓
EKF 库仑计数仅修正真实 SOC 变化的 1/10
    ↓
SOC 估计卡在 0.95~1.01（真实从 0.97→-0.02 完全放空）
    ↓
OCV 查表越界（SOC>1.0 时截断至 3.5V，dOCV/dSOC≈0，SOC 不可观测）
    ↓
EKF 将 0.8V OCV 偏差全部推入 V1+V2（达到 -0.77V，物理不可能）
    ↓
SOP 基于错误状态计算，放电 SOP 虚假偏高，伴随尖刺
```

关键数据验证：

| 指标 | 数值 | 说明 |
|------|------|------|
| 参考 SOC | 恒为 0.97（pybamm 初始值未更新） | 参考值本身不可用 |
| ARX 参数恢复有效行数 | 0/14 | 全部 NaN，参数面为空 |
| 实际净放电量 | 4.94 Ah | 对 5Ah 电池 = 98.8% 放空 |
| EKF SOC > 1.0 占比 | 71.8%（21335/29731） | 超出物理上限 |
| OCV = 3.5V（截断）占比 | 71.8% | 与 SOC>1.0 完全吻合 |
| V2 极值 | 0.79V（正常应 <10mV） | 误差吸收器 |

---

## 二、任务推进状态

### 2.1 数据统一：全部切换到 pybamm 仿真数据

**目标**：解决 LFP/NMC 化学体系混用的根本问题，让 OCV 表、ECM 参数、动态工况数据全部来自同一个 pybamm NMC (OKane2022) 模型。

**状态**：主链已完成首轮切换，不依赖本地安装 pybamm，而是先基于仓库现有 pybamm 仿真 CSV 完成 OCV 表重建、参考 SOC 修复、配置切换和管线重跑。

**具体子任务**：

| 编号 | 子任务 | 状态 | 说明 |
|------|--------|------|------|
| 2.1.1 | 生成 NMC OCV-SOC 查表 | 已完成 | 新增 `ECM_SOP_Unified/scripts/00_generate_pybamm_ocv.py`，从 `SOP_estimation_demo/data/real_data/*.csv` 的近静置点提取 OCV，生成 `data/ocv/pybamm_nmc_ocv.csv`，共 4784 行、18 个 profile |
| 2.1.2 | 修正 `config/default_config.yaml` 容量 | 已完成 | `capacity_ah: 50.0` → `5.0` |
| 2.1.3 | 更新 config ECM 参数 | 已完成 | 已将默认 ECM 参数切到 NMC 量级，并将 `03_online_identification.py` 的辨识入口切到 pybamm 动态数据；本轮重跑后得到 29731 行辨识结果，其中 393 行有效参数 |
| 2.1.4 | 修复参考 SOC | 已完成 | 在 `src/preprocessing/data_loader.py` 中增加 SOC 自动重建逻辑：当 `SOC` 列缺失或恒定时，基于负极平均浓度重建参考 SOC，使 `UDDS_simulation_data.csv` 的参考 SOC 从 `0.97 → ~0.00081` |
| 2.1.5 | 更新 OCV 表路径和加载逻辑 | 已完成 | `ocv_table_file` 已切到 `data/ocv/pybamm_nmc_ocv.csv`，并补充 CSV/Excel 双格式加载兼容逻辑 |
| 2.1.6 | 更新 SOP 参数 | 已完成 | 已切换到与 `SOP_estimation_demo` 一致的 NMC 约束：`voltage_min_v=2.51`、`voltage_max_v=4.19`、`discharge_current_limit_a=30`、`charge_current_limit_a=-30` |
| 2.1.7 | 多温度数据整合 | 部分完成 | 多温度 `0°C/35°C/36°C/37°C/38°C` 数据已用于构建 OCV 表；多温度参数面当前尚未完成，现阶段参数辨识仍基于标称 `UDDS_simulation_data.csv` |

**环境依赖**：
- pybamm 未在任何 conda env 中安装
- 如果不安装 pybamm，需从现有仿真 CSV 数据中提取 OCV（精度较低但可行）

### 2.2 修复后重新运行管线并验证

| 编号 | 子任务 | 状态 |
|------|--------|------|
| 2.2.1 | 重新运行 `01_preprocess_data.py`（或跳过，直接用 pybamm 数据） | 已完成 |
| 2.2.2 | 重新运行 `03_online_identification.py`（用正确的 NMC 数据） | 已完成 |
| 2.2.3 | 重新运行 `05_state_estimation.py` | 已完成 |
| 2.2.4 | 重新运行 `06_sop_estimation.py` | 已完成 |
| 2.2.5 | 重新生成 figures，验证 SOC 估计和 SOP 估计质量 | 已完成（全量验证） |

**本轮修复后结果摘要**：

- `01_preprocess_data.py`：生成 110 个脉冲段，并同步导出新的 OCV 查表。
- `02_static_dcr.py`：生成 110 行静态 DCR 结果。
- `03_online_identification.py`：生成 29731 行在线辨识结果；`04_build_param_surface.py` 产出 11 行参数面。
- `05_state_estimation.py`：电压 MAE 降至 `7.34 mV`，参考 SOC 已不再恒定，而是从 `0.97` 下降至约 `0.00081`。但末端 `estimated_soc` 仍维持在约 `0.48`，说明主链已修复，SOC 精度仍需继续优化。
- `06_sop_estimation.py`：已重新生成单点 SOP 输出。
- `07_sop_validation.py`：已完成全量验证，共 29731 个状态点；放电 SOP 范围为 `0 ~ 21.44 A`，充电 SOP 范围为 `-20.42 ~ 0 A`；平均迭代次数分别为放电 `1.58`、充电 `1.14`。
- `08_plot_publication_figures.py`：已重新生成 `fig_state_estimation_overview`、`fig_sop_validation_overview`、`fig_dcr_snapshot` 三组图。

### 2.3 SOP 加速方案代码实现

`../experiments/SOP求解加速_修改方案.md` 已完成方案设计，代码实现未开始。

| 编号 | 子任务 | 状态 |
|------|--------|------|
| 2.3.1 | 实现恒流闭式响应（替代 `voltage_constraint.py` 内层循环） | 未开始 |
| 2.3.2 | 实现 Safeguarded Newton 搜索 | 未开始 |
| 2.3.3 | 实现多约束联合搜索 | 未开始 |
| 2.3.4 | 实现 Predictor-Corrector 时序估计 | 未开始 |
| 2.3.5 | 实现 SOP 置信区间解析传播 | 未开始 |
| 2.3.6 | 消融实验与性能对比 | 未开始 |

### 2.4 Teacher 模块实现

`src/teacher/__init__.py` 仅有占位 docstring，教师边界模块完全未实现。

| 编号 | 子任务 | 状态 |
|------|--------|------|
| 2.4.1 | 用 pybamm 离线生成安全边界图谱（析锂、扩散受限） | 未开始 |
| 2.4.2 | 实现 teacher boundary lookup table 的数据生成脚本 | 未开始 |
| 2.4.3 | 将边界图谱集成到 `SOPSolver` | 未开始 |

### 2.5 论文图表和结果

| 编号 | 子任务 | 状态 |
|------|--------|------|
| 2.5.1 | 数据统一后重新生成状态估计结果图 | 未开始 |
| 2.5.2 | SOP 加速对比图（二分 vs Newton vs Predictor-Corrector） | 未开始 |
| 2.5.3 | 活跃约束图谱（SOC×T 平面上的约束切换分析） | 未开始 |
| 2.5.4 | SOP 置信区间带状图 | 未开始 |
| 2.5.5 | 消融实验结果表 | 未开始 |

---

## 三、关键决策记录

| 时间 | 决策 | 原因 |
|------|------|------|
| 2026-04-12 | 全部切换到 pybamm NMC 仿真数据 | 诊断发现 LFP OCV + NMC 仿真数据混用是所有估计失败的根因 |
| 2026-04-12 | 先不依赖本地安装 pybamm，优先复用现有仿真 CSV | 当前环境无 pybamm，但仓库内已有多温度仿真结果，足以先完成 OCV/SOC/配置统一和主链重跑 |
| 2026-04-12 | SOP 加速保留搜索框架但升级方法 | 用户明确要求"方法堆叠性"，保留搜索框架便于逐层消融 |
| 2026-04-12 | 分析优先于代码 | 用户明确要求"不要写代码"，先完成分析文档 |

---

## 四、文件清单

| 文件 | 类型 | 状态 |
|------|------|------|
| `../analysis/ECM_SOP_Unified_架构分析与创新点.md` | 分析文档 | 已完成 |
| `../experiments/SOP求解加速_修改方案.md` | 方案设计文档 | 已完成 |
| `工作日志_ECM_SOP_Unified.md` | 本日志 | 当前文件 |
| `SOP_estimation_demo/技术路线方法论总结.md` | 总体技术路线（已有） | 参考文件 |
| `../planning/执行规划文档.md` | 原始规划文档（已有） | 参考文件 |
