# HPPC 与 UDDS 工况说明

本目录单独存放基于 `HPPC + UDDS` 的电流输入仿真结果，不与前面的 `B1-B4` 合成工况混用。

## 1. 这两个工况是不是“倍率定死”

结论先说清楚：

- `HPPC` 不是一个单一固定倍率工况，而是一套固定脉冲结构的测试流程。
- `UDDS` 官方上是车辆速度工况，不是电池固定倍率工况。

因此，如果要把它们变成电池端电流输入，需要分别做不同处理。

## 2. HPPC 的采用口径

参考文档：

- USABC / FreedomCAR Power Assist Battery Test Manual
- 文档中 `3.3 Hybrid Pulse Power Characterization Test` 给出了低电流 HPPC 的标准脉冲结构

本项目采用的结构化口径是：

- 放电脉冲：`10 s`
- 放电脉冲电流：`I_discharge = max(0.25 * Imax, 5C)`
- 静置：`40 s`
- 回充脉冲：`10 s`
- 回充脉冲电流：`0.75 * I_discharge`
- 在 `10% DOD` 步进上重复
- 步进之间按 `C1/1` 放电
- 每个 DOD 测点之间插入 `1 h` 静置

由于当前仓库里没有可直接对应到该手册定义的 `Imax` 标定值，这里采用显式假设：

- 电池容量：`150 Ah`
- `5C = 750 A`
- 因此 `I_discharge = 750 A`
- 回充脉冲电流：`-562.5 A`
- 步进间放电电流：`150 A`

这意味着这里生成的是“按官方 HPPC 结构搭建的标准化电流输入”，不是直接复用仓库里已有的 `0.5C-dcr / 1C-dcr` 实测脉冲文件。

## 3. UDDS 的采用口径

参考文档：

- EPA 官方 `Dynamometer Drive Schedules`
- 其中 `UDDS` 给的是车辆速度时间序列，核心信息包括 `1369 s`、`7.45 miles`、`58 mph` 最大车速

这份官方文档没有直接给出电池电流倍率，所以项目里不能把 `UDDS` 简单理解成某个固定 `C-rate`。

当前仓库中已有一个电池侧电流轨迹文件：

- [SOP_estimation_demo/input/UDDS.csv](/home/chendaren/data/Paper4-remote/SOP_estimation_demo/input/UDDS.csv)

该文件头部注明其来源是 `SLIDE` 的 UDDS 电流轨迹，并标注最大电流约 `8.1 A`。本项目采用的映射方式是：

- 先把这条轨迹看作参考电池上的电流输入
- 再换算成 `C-rate`
- 最后映射到当前 `150 Ah` 电池

换算公式为：

`I_target = I_reference / C_reference * C_target`

本轮采用：

- 参考容量：`5 Ah`
- 目标容量：`150 Ah`

所以：

- `UDDS@150Ah = UDDS@5Ah * 30`

这表示这里的 `UDDS` 是“电池电流代理轨迹按倍率映射后的版本”，不是直接从 EPA 速度曲线反演出来的整车功率电流。

在当前版本里，`UDDS` 不是只跑单个循环，而是：

- 从 `100% SOC` 开始
- 重复整条映射后的 `UDDS` 轨迹
- 直到 `SOC` 下降到 `0%`

## 4. 本目录输出内容

- `datasets/HPPC_standard_simulation_dataset.csv`
- `datasets/UDDS_c_rate_mapped_simulation_dataset.csv`
- `figures/HPPC_standard_current_voltage.png`
- `figures/UDDS_c_rate_mapped_current_voltage.png`
- `tables/simulation_manifest.csv`

数据表中保留了：

- `time_s`
- `I_true_a`
- `current_c_rate`
- `U_true_v`
- `SOC`
- ECM 参数与状态量

## 5. 使用边界

这套结果适合做：

- 基于 `HPPC` 与 `UDDS` 的输入工况对比
- 后续噪声注入
- 在线辨识稳定性和误差带分析

这套结果暂时不代表：

- 严格车辆级功率需求反演
- 严格试验台真实 `HPPC` 原始记录重现

另外，本轮直接拿当前 ECM 参数表去跑时，`HPPC` 和 `UDDS` 都出现了负端电压，说明“`150Ah` 电流输入”和“当前参数表量级”还没有完全对齐。这个现象已经单独记录在 [RESULT_NOTES.md](/home/chendaren/data/Paper4-remote/Simulation/hppc_udds_inputs/RESULT_NOTES.md)。

如果后面你希望完全对齐实验台原始记录，下一步应改成：

- `HPPC` 直接读取实测原始脉冲文件
- `UDDS` 直接读取整车或电池端实测功率/电流轨迹

## 6. 参考链接

- EPA UDDS 页面：<https://www.epa.gov/vehicle-and-fuel-emissions-testing/dynamometer-drive-schedules>
- FreedomCAR / USABC Battery Test Manual PDF：<https://uscar.org/download/250/archived-usabc-manuals/12864/freedomcar-power-assist-battery-test-manual.pdf>
