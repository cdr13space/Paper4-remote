# Paper4-remote

当前仓库同时包含论文写作、ECM/SOP 主工程、仿真数据生成、DCR 数据处理和历史 demo。为了避免打断现有脚本路径，本次整理只调整顶层入口、文档归档和缓存文件，不移动核心代码与数据目录。

## 目录总览

- `ECM_SOP_Unified/`：当前主工程，包含 `src/`、`scripts/`、`tests/`、`config/` 与运行结果
- `Simulation/`：仿真数据构建、SOP 标定、噪声注入与相关分析
- `DCR代码/`：DCR 原始数据预处理、内阻计算、可视化脚本与结果
- `SOP_estimation_demo/`：早期 demo 与参考数据
- `docs/`：规划文档、分析笔记、实验方案和工作日志
- `main.tex` / `IEEEtran.cls`：论文草稿入口与 LaTeX 模板

## 常用入口

- 项目文档索引：`docs/README.md`
- 主工程说明：`ECM_SOP_Unified/README.md`
- 噪声注入实验说明：`Simulation/noise_injection/README.md`
- 论文草稿：`main.tex`

## 整理约定

- 新的规划、分析、实验记录优先放在 `docs/` 下
- 代码运行产生的缓存文件不保留在仓库中
- 如无必要，不调整 `ECM_SOP_Unified/`、`Simulation/`、`DCR代码/` 的既有相对路径
