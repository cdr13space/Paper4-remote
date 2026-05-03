# HPPC 与 UDDS 输入仿真结果记录

本文件记录的是当前这版 `HPPC + UDDS` 输入生成后的直接观察结果，避免把“输入定义问题”和“ECM 参数量级问题”混在一起。

## 1. 已生成的输入数据

- [HPPC_standard_simulation_dataset.csv](/home/chendaren/data/Paper4-remote/Simulation/hppc_udds_inputs/datasets/HPPC_standard_simulation_dataset.csv)
- [UDDS_c_rate_mapped_simulation_dataset.csv](/home/chendaren/data/Paper4-remote/Simulation/hppc_udds_inputs/datasets/UDDS_c_rate_mapped_simulation_dataset.csv)
- [simulation_manifest.csv](/home/chendaren/data/Paper4-remote/Simulation/hppc_udds_inputs/tables/simulation_manifest.csv)
- [HPPC_standard_current_voltage.png](/home/chendaren/data/Paper4-remote/Simulation/hppc_udds_inputs/figures/HPPC_standard_current_voltage.png)
- [UDDS_c_rate_mapped_current_voltage.png](/home/chendaren/data/Paper4-remote/Simulation/hppc_udds_inputs/figures/UDDS_c_rate_mapped_current_voltage.png)

## 2. 当前输入量级

### HPPC

- 初始 `SOC = 0.9`
- 终止约 `SOC = 0.1`
- 最大放电脉冲：`750 A = 5C`
- 最大回充脉冲：`-562.5 A = -3.75C`
- 步进放电：`150 A = 1C`
- 总时长约 `8.91 h`

### UDDS

- 使用本地 `UDDS.csv` 电池电流代理轨迹
- 先按 `5 Ah` 参考容量还原 `C-rate`
- 再映射到 `150 Ah`
- 电流范围约 `-90.504 A ~ 143.928 A`
- 倍率范围约 `-0.603C ~ 0.960C`
- 单循环时长约 `0.381 h`

## 3. 关键观察

这次最重要的发现不是输入没生成出来，而是：

- `HPPC` 与 `UDDS` 的电流输入已经按现在的口径生成成功
- 但把这两条输入直接喂给当前 ECM 参数表后，端电压出现了明显负值

具体表现：

- `HPPC` 最低端电压约 `-35.34 V`
- `UDDS` 最低端电压约 `-4.19 V`

## 4. 这说明什么

这通常说明“输入电流尺度”和“ECM 参数尺度”没有完全对齐。

当前参数表中的 `R0` 量级大约在：

- `0.038 ~ 0.039 ohm`

如果直接乘上当前输入：

- `143.9 A * 0.039 ohm ≈ 5.6 V`
- `750 A * 0.039 ohm ≈ 29.3 V`

而单体 `OCV` 只有约 `3.3 V`

所以只要继续直接使用这张参数表，较大的放电脉冲就会把端电压拉到负值。这不是 `HPPC` 或 `UDDS` 文档本身错了，而是说明当前模型至少存在下面几种可能之一：

- 参数表仍是较小容量单体参数，不能直接与 `150 Ah` 电流输入混用
- 当前 ECM 参数对应对象不是单体，而输入电流和 OCV 却按单体口径在算
- 容量已经改到 `150 Ah`，但阻抗参数没有做对应尺度校正

## 5. 对后续工作的影响

因此，现阶段可以明确分成两件事：

1. `HPPC + UDDS` 输入口径已经单独建立完成，可以继续作为后续数据入口。
2. 但在继续做噪声注入、误差带、辨识误差分析之前，需要先确认 `150Ah` 对应的 ECM 参数尺度。

如果不先处理参数尺度问题，后面的误差分析会把“模型对象不一致”的误差当成“算法误差”。
