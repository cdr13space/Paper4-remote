# ECM_SOP_Unified

基于上层文档[执行规划文档](../docs/planning/执行规划文档.md)启动的统一二阶 ECM + SOP 工程。

当前实现遵循两个原则：

- 新代码全部放在独立目录 `ECM_SOP_Unified/`
- 只使用仓库里已经存在的数据文件，不额外编造示例数据

## 当前已开始落地的链路

- 统一读取 `DCR代码/` 下的脉冲数据
- 统一读取 `SOP_estimation_demo/data/real_data/` 下的动态工况数据
- 读取 `DCR代码/2_内阻计算/1c50/OCV_Loop.xlsx` 作为 OCV 数据源
- 实现二阶 ECM、EKF、基础 SOP 约束求解
- 提供预处理、辨识、状态估计和 SOP 脚本
- 新增离线 `teacher` 边界生成、teacher-guided SOC 融合与 DCR 可信误差汇总
- 新增 `SOC/SOP` 工程化平滑层，默认启用保守单边平滑
- 新增 `logs/` 目录按日期追加的项目日志机制

## 使用方式

```bash
cd ECM_SOP_Unified
pip install -r requirements.txt
python scripts/01_preprocess_data.py
python scripts/07_teacher_offline.py
python scripts/02_static_dcr.py
python scripts/03_online_identification.py
python scripts/05_state_estimation.py
python scripts/06_sop_estimation.py
python scripts/12_full_pipeline.py
python scripts/13_plot_teacher_dcr_summary.py
pytest
```

## 说明

- 当前优先实现规划文档中的基础设施、核心模型和最小可运行闭环
- `teacher/` 现在优先复用 `SOP_predict_data/` 中已有的离线教师轨迹生成边界表
- 若后续环境中安装了 `pybamm`，可进一步扩展为按 DCR 工况自动仿真生成 teacher 数据
- 若需向项目日志追加内容，可使用 `scripts/14_append_project_log.py`
