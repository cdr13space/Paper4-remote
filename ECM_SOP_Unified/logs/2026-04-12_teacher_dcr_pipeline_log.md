# ECM_SOP_Unified 变更日志

记录时间：2026-04-12

## 1. 本次改动目标

本轮改动围绕以下目标完成：

- 将 `teacher` 从占位接口补成可实际参与约束求解的离线边界模块
- 将 `DCR` 误差分析从不稳定的在线辨识主导，切换为基于真实脉冲数据的可信聚合统计
- 将 `teacher + DCR 不确定性 + SOC/SOP` 接入统一端到端流水线
- 生成能够直接用于分析的综合图表

## 2. 新增与修改内容

### 2.1 配置与公共构建

修改文件：

- `config/default_config.yaml`
- `scripts/_common.py`

主要调整：

- 默认 `dcr_sample_file` 切换为真实 DCR 脉冲文件 `../DCR代码/1_数据预处理/1c50/1C-dcr.csv`
- 新增 `dcr_summary_file`、`dcr_samples_file`、`teacher_profile_dir`、`teacher_boundary_file`
- 新增 `dcr` 与 `teacher` 配置段
- 新增 teacher-SOC anchor 和自适应测量噪声配置
- `_common.py` 新增：
  - `load_dcr_summary_table`
  - `load_static_dcr_r0_median`
  - `build_teacher_constraint`
- `build_ecm_model` 优先使用可信 DCR 汇总的 `R0` 中位值
- `load_identified_r0_std` 优先读取 DCR 汇总表中的 `R0 std`

### 2.2 DCR 可信误差分析链路

新增文件：

- `src/identification/dcr_summary.py`

修改文件：

- `scripts/02_static_dcr.py`
- `src/preprocessing/pulse_segmentation.py`

主要功能：

- 从 `05c50 / 1c50 / 1c100` 的真实 DCR 数据自动抽取全量静态 DCR 样本
- 聚合得到 `R0 mean / median / std / 95% CI`
- 输出：
  - `data/params/static_dcr_all_samples.csv`
  - `data/params/dcr_r0_summary.csv`
- 修复脉冲分段时 `soc` 空切片产生的告警

### 2.3 Teacher 离线边界模块

新增文件：

- `src/teacher/boundary_generator.py`
- `src/teacher/spme_simulator.py`
- `scripts/07_teacher_offline.py`

修改文件：

- `src/teacher/__init__.py`

主要功能：

- 默认从 `SOP_estimation_demo/data/SOP_predict_data/` 中已有教师轨迹构建离线边界
- 自动聚合为 `SOC-Temperature-Direction` 的 teacher 电流限制表
- 生成：
  - `data/teacher_boundaries/teacher_current_limits.csv`
- `spme_simulator.py` 保留了未来接入 `pybamm` 自动仿真的检查与 DCR SOC 栅格提取入口

### 2.4 SOC 估计融合 Teacher 与 DCR 不确定性

修改文件：

- `src/estimation/ekf.py`
- `scripts/05_state_estimation.py`

主要功能：

- EKF 增加 `update_soc_measurement()`，可显式融合 teacher-SOC anchor
- 加入 SOC 上下界裁剪，避免状态越界
- 每个时刻根据 `direction + SOC + temperature` 查 DCR 汇总表中的 `R0 std`
- 用 `AdaptiveNoiseTuner` 动态调整电压测量噪声
- 若动态数据存在参考 SOC，则作为 teacher-SOC anchor 融入估计

### 2.5 SOP 求解接入 Teacher 与方向相关 DCR 误差带

修改文件：

- `src/sop/sop_solver.py`
- `scripts/06_sop_estimation.py`
- `scripts/07_sop_validation.py`

主要功能：

- `SOPSolver.solve()` 支持：
  - `discharge_r0_std_ohm`
  - `charge_r0_std_ohm`
- 放电与充电分别使用不同 `R0 std` 做置信带传播
- `06_sop_estimation.py` 与 `07_sop_validation.py` 自动加载：
  - teacher 约束表
  - DCR 汇总表
- SOP 输出新增：
  - `discharge_r0_std_ohm`
  - `charge_r0_std_ohm`

### 2.6 一键流水线与绘图

新增文件：

- `scripts/12_full_pipeline.py`
- `scripts/13_plot_teacher_dcr_summary.py`

修改文件：

- `README.md`
- `tests/test_sop.py`
- `tests/test_estimation.py`

主要功能：

- `12_full_pipeline.py` 一键串跑：
  - `07_teacher_offline.py`
  - `02_static_dcr.py`
  - `05_state_estimation.py`
  - `06_sop_estimation.py`
  - `07_sop_validation.py`
- `13_plot_teacher_dcr_summary.py` 新增两类图：
  - `fig_teacher_dcr_summary`
  - `fig_teacher_boundary_maps`
- 测试增加：
  - teacher 约束确实主导 SOP 的用例
  - teacher-SOC update 确实拉动 EKF 状态的用例

## 3. 生成的关键结果文件

### 3.1 数据与表格

- `data/teacher_boundaries/teacher_current_limits.csv`
- `data/params/static_dcr_all_samples.csv`
- `data/params/dcr_r0_summary.csv`
- `results/tables/state_estimation.csv`
- `results/tables/sop_estimation.csv`
- `results/tables/sop_validation_sequence.csv`

### 3.2 图表

- `results/figures/fig_teacher_dcr_summary.png`
- `results/figures/fig_teacher_dcr_summary.pdf`
- `results/figures/fig_teacher_boundary_maps.png`
- `results/figures/fig_teacher_boundary_maps.pdf`

### 3.3 摘要日志

- `results/logs/full_pipeline_summary.txt`
- `results/logs/teacher_offline_summary.txt`

## 4. 本轮运行结果摘要

来自 `results/logs/full_pipeline_summary.txt` 的核心结论：

- `teacher_guided_pipeline = enabled`
- `teacher_boundary_rows = 14427`
- `dcr_summary_rows = 194`
- `dcr_r0_mean_median_ohm = 0.00048564`
- `dcr_r0_std_median_ohm = 0.000434957`
- `soc_mae = 0.000188`
- `soc_max_error = 0.007392`
- `teacher_soc_anchor = used`
- 单点 SOP 结果：
  - `discharge_current_a = 0.087891`
  - `charge_current_a = -21.224455`
  - `discharge_active_constraint = teacher`
  - `charge_active_constraint = thermal`

说明：

- teacher 约束已经真正参与最终 SOP 选择，不再只是保留接口
- DCR 误差带已经进入 SOP 置信区间传播链路
- SOC 估计已经从 teacher-SOC anchor 与 DCR 自适应噪声中受益

## 5. 验证情况

本轮已完成以下验证：

- `python -m compileall ECM_SOP_Unified/src ECM_SOP_Unified/scripts ECM_SOP_Unified/tests`
- `pytest -q`
- `python scripts/12_full_pipeline.py`
- `python scripts/13_plot_teacher_dcr_summary.py`

结果：

- `pytest` 全部通过：`8 passed`
- full pipeline 成功跑通
- 新图已成功输出到 `results/figures/`

## 6. 后续建议

- 若后续安装 `pybamm`，可继续把 `teacher/spme_simulator.py` 扩展为真正按 DCR 工况自动仿真生成教师边界
- 可在 `13_plot_teacher_dcr_summary.py` 基础上继续增加中文标注版、论文版或汇报版图
- 若要持续记录，建议以后按日期继续在 `logs/` 下追加新的日志文件
