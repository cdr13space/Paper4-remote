# HPPC + UDDS 噪声注入与误差分析

本目录只服务于 `Simulation/hppc_udds_inputs/datasets` 下的两个基底工况：

- `HPPC_standard`
- `UDDS_c_rate_mapped`

输出分为三类：

- `datasets/`：加入噪声后的数据集
- `figures/`：噪声数据的电压电流图
- `error_analysis/`：在线辨识与误差统计结果

## 当前作用

这条链路的作用是先把 `HPPC + UDDS` 作为新的统一基底跑通，后面如果还要继续做偏差分解、SOP 映射或论文图，只需要继续在这条链上扩展。

## 重要提醒

基底数据本身已经记录过一个风险：

- 当前 `150Ah` 输入与现有 ECM 参数表之间仍有量级不一致
- 因此部分端电压会出现物理上不合理的负值

这个问题不是噪声脚本引入的，而是基底仿真本身已经存在。详细说明见：

- [RESULT_NOTES.md](/home/chendaren/data/Paper4-remote/Simulation/hppc_udds_inputs/RESULT_NOTES.md)
