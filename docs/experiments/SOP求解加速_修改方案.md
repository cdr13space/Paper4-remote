# SOP 求解加速修改方案

> 目标：在保留"搜索求解最大可行电流"基本框架的前提下，通过多层方法改进替代原始二分搜索，形成可堆叠的论文贡献结构。

---

## 1. 现状与瓶颈分析

### 1.1 原始方案回顾

#### SOP_estimation_demo：SPMe + 二分搜索

原始实现（`SOP_estimation_demo/scripts/estimation_SOP.py`）每个时间步的 SOP 求解流程：

```
设定搜索区间 [I_min, I_max] = [0, 30A]
while |I_max - I_min| > 0.1:
    I_mid = (I_max + I_min) / 2
    solution = CasadiSolver.step(SPMe, dt=10s, I=I_mid)
    if satisfy_constraints(solution):   # 检查 V, c_ss, η_plating, c_e
        I_min = I_mid
    else:
        I_max = I_mid
```

瓶颈：每次迭代调用一次 SPMe PDE 求解器（CasadiSolver），UDDS 全工况耗时约 20 分钟。

#### GPR 加速版

GPR 训练映射 `(c_avg, T, time_step) → I_max`，在线预测后缩小搜索区间至 `[I_pred - σ, I_pred + σ]`。效果：20 分钟 → 13 分钟，加速约 35%。

本质局限：GPR 只是缩小了搜索区间，每次迭代仍需调用 SPMe。且 GPR 的训练数据依赖 SPMe 仿真，外推能力有限。

#### ECM_SOP_Unified：ECM + 二分搜索

统一到 ECM 后模型单步极快，但搜索结构未变：

```python
# voltage_constraint.py 当前实现
for _ in range(40):                    # 40 次二分迭代
    midpoint = 0.5 * (low + high)
    if is_feasible(midpoint):          # 每次 is_feasible 内部：
        low = midpoint                 #   for _ in range(10):  10 步前向仿真
    else:                              #       OCV lookup + ECM.step
        high = midpoint
```

单次 SOP 求解：电压约束（充+放）40×10×2 = 800 步，热约束同理 800 步，总计约 1600 次模型评估。

### 1.2 瓶颈定位

| 环节 | 当前做法 | 浪费 |
|------|---------|------|
| 搜索策略 | 二分法，线性收敛 | 40 次迭代中只用到可行/不可行的布尔信息，未利用函数值和梯度 |
| 约束处理 | 分离求解（电压、热、教师各自独立搜索） | 三个约束各跑一遍完整搜索，总评估次数 ×3 |
| 前向仿真 | 每次迭代从 k=0 逐步仿真到 k=N | 恒定电流下 ECM 有闭式解，无需逐步递推 |
| 时序利用 | 每个时间步从 [0, I_max] 重新搜索 | 相邻时间步 SOP 变化 < 1%，但完全不利用历史信息 |

---

## 2. 修改方案总览

```
┌──────────────────────────────────────────────────────┐
│ 第五层：SOP 置信区间解析传播                           │
│   R0 方差 → ΔI_max → 保守/标称/激进 SOP               │
├──────────────────────────────────────────────────────┤
│ 第四层：Predictor-Corrector 时序估计                   │
│   上一步 SOP + 状态变化率 → 预测 → Newton 校正         │
├──────────────────────────────────────────────────────┤
│ 第三层：多约束联合搜索 + 活跃约束图谱                   │
│   单次搜索同时评估电压/热/教师约束                      │
├──────────────────────────────────────────────────────┤
│ 第二层：Safeguarded Newton 替代二分搜索                 │
│   ECM 解析 Jacobian + 二分保底                         │
├──────────────────────────────────────────────────────┤
│ 第一层：恒流闭式响应替代逐步仿真                        │
│   ECM 恒流 N 步闭式解，消除内层循环                     │
└──────────────────────────────────────────────────────┘
```

每一层独立可验证，支持消融实验。

---

## 3. 第一层：恒流闭式响应

### 3.1 数学推导

二阶 ECM 在恒定电流 I 下，第 k 步的状态有闭式解：

```
SOC(k) = SOC₀ - η·k·dt·I / (Q·3600)

V1(k) = α1^k · V1₀ + R1·(1 - α1^k) · I

V2(k) = α2^k · V2₀ + R2·(1 - α2^k) · I
```

其中 `α1 = exp(-dt/τ1)`，`α2 = exp(-dt/τ2)`，`τ1 = R1·C1`，`τ2 = R2·C2`。

端电压：

```
Vt(k, I) = OCV(SOC(k)) - I·R0 - V1(k) - V2(k)
```

展开：

```
Vt(k, I) = OCV(SOC₀ - η·k·dt·I/(Q·3600))
            - I·R0
            - α1^k · V1₀ - R1·(1-α1^k)·I
            - α2^k · V2₀ - R2·(1-α2^k)·I
```

### 3.2 约束端点分析

对于放电（I > 0），`Vt(k, I)` 关于 k 是递减的（SOC 下降 → OCV 下降，极化电压趋向稳态值增大），因此 **最严格约束发生在 k = N**（horizon 末端）。

对于充电（I < 0），类似分析表明最严格约束同样在 k = N。

结论：只需评估 `Vt(N, I)` 与 `V_limit` 的关系，无需逐步检查 k = 1, 2, ..., N。

### 3.3 效果

当前 `is_feasible()` 内部的 10 步循环 → 1 次闭式公式评估。

**内层循环消除，每次搜索迭代的代价从 O(N) 降至 O(1)。**

### 3.4 对应代码修改位置

- `src/sop/voltage_constraint.py`：`is_feasible()` 函数中的 for 循环替换为闭式公式
- `src/sop/thermal_constraint.py`：类似替换（热模型 ODE 同样有闭式解，见第三层）

---

## 4. 第二层：Safeguarded Newton 搜索

### 4.1 问题形式化

电压约束 SOP 求解等价于求方程的根：

```
f(I) = Vt(N, I) - V_limit = 0
```

其中 `f(I)` 关于 I 是单调递减函数（电流增大 → 端电压下降）。

### 4.2 解析 Jacobian 推导

对 `Vt(N, I)` 关于 I 求导：

```
dVt/dI = dOCV/dSOC · dSOC/dI - R0 - R1·(1-α1^N) - R2·(1-α2^N)
```

其中：

```
dSOC/dI = -η·N·dt / (Q·3600)
```

定义等效预测内阻：

```
R_eff = R0 + R1·(1-α1^N) + R2·(1-α2^N) + (dOCV/dSOC)·η·N·dt/(Q·3600)
```

则：

```
dVt/dI = -R_eff
```

`R_eff` 的物理含义：在预测时域 N·dt 内，单位电流变化引起的端电压总变化量。它统一了四个贡献源：

| 分量 | 物理含义 | 典型量级 |
|------|---------|---------|
| R0 | 欧姆压降 | 1.5 mΩ |
| R1·(1-α1^N) | 快极化在 N 步内的累积 | 0.8~1.2 mΩ |
| R2·(1-α2^N) | 慢极化在 N 步内的累积 | 0.2~0.5 mΩ |
| (dOCV/dSOC)·η·N·dt/(Q·3600) | OCV 斜率修正 | 0.01~0.1 mΩ |

### 4.3 Newton-Raphson 迭代

```
I_{k+1} = I_k + [Vt(N, I_k) - V_limit] / R_eff(I_k)
```

由于 `Vt` 关于 I 近似线性（R_eff 变化很小），实际收敛非常快。

### 4.4 Safeguarded 策略

纯 Newton 可能在极端初始值下发散。Safeguarded Newton 的策略：

```
Step 0: 用一次二分确定初始 bracket [a, b]，使 f(a) > 0, f(b) < 0
Step 1: 计算 Newton 步 I_newton = I_k + f(I_k)/R_eff
Step 2: 安全检查
        if I_newton ∈ [a, b]:
            I_{k+1} = I_newton        # 接受 Newton 步
            更新 bracket
        else:
            I_{k+1} = (a + b) / 2     # 退化为二分步
            更新 bracket
Step 3: 收敛判断 |f(I_{k+1})| < ε 或 |I_{k+1} - I_k| < δ
```

### 4.5 收敛性分析

**定理**：对于二阶 ECM 的电压约束 SOP 问题，Safeguarded Newton 方法在初始 bracket 确定后，至多 `max(1, ⌈log₂(|b-a|/δ)⌉)` 次二分步 + 后续二次收敛的 Newton 步内达到精度 δ。

**证明思路**：

1. `f(I)` 在 `[0, I_max]` 上连续、严格单调递减（因为 R_eff > 0）
2. `f'(I) = -R_eff(I)`，其中 R_eff 的变化来自 dOCV/dSOC 对 SOC 的依赖
3. 在 SOC 平坦区（0.2 < SOC < 0.8），`d²OCV/dSOC²` 很小，f 近似线性，Newton 一步收敛
4. 在 SOC 陡峭区（SOC < 0.1 或 SOC > 0.95），`d²OCV/dSOC²` 较大，但 safeguard 保证 bracket 每步至少缩小一半

实际表现：**3~5 次迭代**达到 0.01A 精度。

### 4.6 与其他根查找方法的对比

| 方法 | 收敛阶 | 典型迭代 | 需要导数 | 失败风险 | 论文适用性 |
|------|-------|---------|---------|---------|-----------|
| 二分法（Bisection） | 1.0（线性） | 40 | 否 | 无 | 基线 |
| 试位法（Regula Falsi） | 1.0（线性） | 30+ | 否 | 可能停滞 | 弱 |
| Illinois 修正 | ~1.442 | 10~15 | 否 | 极低 | 中 |
| Brent 方法 | ~1.618（超线性） | 8~12 | 否 | 无 | 中 |
| 割线法（Secant） | 1.618（超线性） | 6~10 | 否 | 可能发散 | 中 |
| Newton-Raphson | 2.0（二次） | 2~3 | 是（解析） | 可能发散 | 强 |
| **Safeguarded Newton** | **2.0（二次）** | **3~5** | **是（解析）** | **无** | **最强** |

Safeguarded Newton 在本问题中的优势：

1. **收敛速度最快**：二次收敛，且 Jacobian 解析可得（不增加计算量）
2. **鲁棒性等同二分法**：safeguard 机制保证全局收敛
3. **物理可解释性**：R_eff 有明确物理含义，不是纯数值技巧
4. **SPMe 不可用**：Newton 对 SPMe 不可行（无解析 Jacobian），这体现了 ECM 框架的结构性优势

---

## 5. 第三层：多约束联合搜索

### 5.1 当前分离式求解的问题

当前 `sop_solver.py` 的流程：

```python
# 分别求解各约束
voltage_discharge = search(voltage_constraint, ...)    # 40 次迭代
voltage_charge = search(voltage_constraint, ...)       # 40 次迭代
thermal_discharge = search(thermal_constraint, ...)    # 40 次迭代
thermal_charge = search(thermal_constraint, ...)       # 40 次迭代
teacher_discharge = lookup(teacher_table, ...)         # O(1)
teacher_charge = lookup(teacher_table, ...)            # O(1)

# 取交集
discharge = min(voltage_discharge, thermal_discharge, teacher_discharge)
charge = max(voltage_charge, thermal_charge, teacher_charge)
```

总搜索迭代：4 × 40 = 160 次（改为 Newton 后 4 × 5 = 20 次）。

### 5.2 联合约束函数

定义联合可行性函数：

```
g(I) = min(g_voltage(I), g_thermal(I), g_teacher(I))
```

其中：

```
g_voltage(I) = Vt(N, I) - V_min          （放电时 ≥ 0 为可行）
g_thermal(I) = T_max - T(N, I)            （≥ 0 为可行）
g_teacher(I) = I_teacher_limit - I        （≥ 0 为可行）
```

`g(I)` 仍然是关于 I 的单调递减函数（三个分量都单调递减），因此根查找方法仍然适用。

### 5.3 联合 Newton 迭代

在联合函数上做 Newton：

```
Step 1: 评估三个约束值 g_v(I_k), g_t(I_k), g_teacher(I_k)
Step 2: 找到活跃约束 j* = argmin_j g_j(I_k)
Step 3: 用活跃约束的梯度做 Newton 步
        I_{k+1} = I_k + g_{j*}(I_k) / R_eff_{j*}
```

其中各约束的等效内阻：

```
R_eff_voltage = R0 + R1·(1-α1^N) + R2·(1-α2^N) + (dOCV/dSOC)·η·N·dt/(Q·3600)

R_eff_thermal = 需要从热约束反推（见下文）

R_eff_teacher = ∞  （查表约束，不参与 Newton，直接截断）
```

### 5.4 热约束的解析处理

集总热模型在恒定电流 I 下是一阶线性 ODE：

```
dT/dt = (I²·R_total - (T - T_amb)/R_th) / C_th
```

定义 `τ_th = C_th · R_th`，`Q_gen = I² · R_total`，稳态温度 `T_ss = T_amb + Q_gen · R_th`。

解析解：

```
T(t) = T_ss + (T₀ - T_ss) · exp(-t/τ_th)
     = T_amb + I²·R_total·R_th·(1 - exp(-t/τ_th)) + (T₀ - T_amb)·exp(-t/τ_th)
```

令 `T(N·dt) = T_max`，解出：

```
I²_thermal = [T_max - T_amb - (T₀ - T_amb)·exp(-h/τ_th)] / [R_total·R_th·(1 - exp(-h/τ_th))]
```

其中 `h = N·dt` 为预测时域，`R_total = R0 + R1 + R2`。

热约束的等效梯度：

```
dT(N)/dI = 2·I·R_total·R_th·(1 - exp(-h/τ_th))
```

所以：

```
R_eff_thermal = 2·I·R_total·R_th·(1 - exp(-h/τ_th))   （注意这里是温度对电流的导数，不是电压）
```

### 5.5 活跃约束图谱

联合搜索的一个重要副产品是可以生成**活跃约束图谱**（Active Constraint Map）：

在 SOC × T 网格上标记每个工作点的活跃约束类型：

```
SOC ∈ [0, 1] × T ∈ [253K, 323K]:

  区域 A —— 电压约束主导
    条件：低 SOC 放电（OCV 陡降区）或高 SOC 充电（OCV 平台 → V_max 限制）
    特征：R_eff_voltage < R_eff_thermal，电压先触限

  区域 B —— 热约束主导
    条件：高温 + 高 SOC（R0 较大，发热严重）
    特征：T(N) 先达到 T_max

  区域 C —— 教师约束主导
    条件：极低温 + 高 SOC 充电（析锂风险区）
    特征：电化学安全边界 < 电压和热约束

  边界线 —— 约束切换条件
    电压-热切换线：I*_voltage = I*_thermal 的解析表达
    电压-教师切换线：I*_voltage = I*_teacher(SOC, T) 的数值边界
```

**论文价值**：这张图在电池 SOP 文献中很少见，但物理意义重要——它直接回答了"什么工况下 SOP 受什么因素限制"这个实际问题。

### 5.6 效果

搜索次数从 4 次独立搜索 × 5 次迭代 = 20 次 → 1 次联合搜索 × 5 次迭代 = 5 次（充/放各一次 = 10 次总计）。

---

## 6. 第四层：Predictor-Corrector 时序估计

### 6.1 时序连续性分析

在线 SOP 沿时间序列求解。相邻时间步之间的状态变化：

| 状态量 | 每秒变化量（典型值） | 对 SOP 的影响 |
|--------|-------------------|-------------|
| SOC | ~0.006%（1C 放电） | < 0.1A |
| V1 | < 0.1 mV | < 0.05A |
| V2 | < 0.01 mV | < 0.005A |
| T | < 0.05K | < 0.2A |

结论：**相邻时间步的 SOP 变化通常 < 0.5A**，而搜索区间是 [0, 300A]。每步从全区间重新搜索是极大的浪费。

### 6.2 预测步（Predictor）

利用上一步的 SOP 结果和状态变化率，线性外推下一步的 SOP：

```
I*_pred(k) = I*(k-1) + (dI*/dx)^T · Δx(k)
```

其中状态变化量：

```
Δx(k) = [ΔSOC, ΔV1, ΔV2, ΔT]^T
```

SOP 对状态的灵敏度（从隐函数定理推导）：

对于电压约束 `f(I*, x) = Vt(N, I*, x) - V_limit = 0`，由隐函数定理：

```
dI*/dx = -(∂f/∂x) / (∂f/∂I) = (∂Vt/∂x) / R_eff
```

各分量的偏导数：

```
∂Vt/∂SOC₀ = dOCV/dSOC · (1 - 0)  = dOCV/dSOC        # OCV 对初始 SOC 的响应
∂Vt/∂V1₀   = -α1^N                                    # 初始极化电压的衰减传播
∂Vt/∂V2₀   = -α2^N                                    # 同上
∂Vt/∂T₀    = ∂OCV/∂T                                  # OCV 温度系数（如有）
```

因此预测公式展开为：

```
I*_pred(k) = I*(k-1) + [(dOCV/dSOC)·ΔSOC - α1^N·ΔV1 - α2^N·ΔV2] / R_eff
```

### 6.3 校正步（Corrector）

预测值 `I*_pred` 作为 Newton 迭代的初始点，做一次校正：

```
I*_corr = I*_pred + [Vt(N, I*_pred) - V_limit] / R_eff(I*_pred)
```

由于预测值已经很接近真实解，**通常一次 Newton 步即收敛**（残差 < 0.01A）。

### 6.4 异常检测与退化机制

预测-校正不总是有效，需要检测异常并退化：

```
Step 1: 计算预测值 I*_pred
Step 2: 评估残差 r = |Vt(N, I*_pred) - V_limit|
Step 3: 判断
        if r < ε_loose:                     # 预测足够好
            做 1 次 Newton 校正 → 完成
        elif r < ε_strict:                   # 预测偏差适中
            做完整 Safeguarded Newton（3~5 次） → 完成
        else:                                # 预测失效（工况剧变）
            丢弃预测，从全区间 Safeguarded Newton → 完成
```

建议阈值：`ε_loose = 0.05V`，`ε_strict = 0.5V`。

### 6.5 计算量分析

| 工况类型 | 占比（典型） | 每步迭代次数 | 说明 |
|---------|------------|------------|------|
| 稳态（匀速/静置） | ~60% | 1 次 | 预测 + 1 次校正 |
| 缓变（加减速） | ~30% | 3~5 次 | 完整 Newton |
| 突变（脉冲切换） | ~10% | 5~8 次 | 全区间搜索 |
| **加权平均** | | **~2.3 次** | |

对比二分法的 40 次/步，平均加速约 **17 倍**。

### 6.6 与经典预测-校正方法的类比

本方法的结构类比数值 ODE 求解中的经典预测-校正格式：

| | Adams-Bashforth-Moulton | 本方法 |
|---|---|---|
| 预测步 | 用历史斜率外推 y_{n+1}^p | 用历史 SOP + 状态灵敏度外推 I*_pred |
| 校正步 | 用预测值重新评估斜率修正 | 用预测值做 Newton 修正 |
| 自适应 | 步长控制（误差估计） | 退化机制（残差检测） |
| 阶数 | 多步法可提升阶数 | 可用二阶外推提升预测精度 |

论文中可以引用这一类比来建立方法论基础。

---

## 7. 第五层：SOP 置信区间解析传播

### 7.1 R0 不确定性来源

RLS-ARX 在线辨识不应只输出一个原始 `R0` 点值，而应输出“去偏后的 DCR 点估计 + 其标准误差”。结合 `RLS_DCR误差传播完整推导.md`，建议在 SOP 链路中优先使用：

```
R0_corr ≈ −b̂0 − γŝ − e₄'·(P·Σnφ·ŵ)
```

即先减去结构偏差（遗漏 OCV）和一阶 EIV 偏差，再进入 SOP 求解。

随后由 RLS 协方差得到：

```
Var(R0_corr) ≈ (1+λ) · σ²_ε' · P4,4
SE(R0_corr) = √[(1+λ) · σ²_ε' · P4,4]
```

如果工程实现仍沿用 `uncertainty.py` 中的梯度传播写法，也可写成：

```
σ²(R0_corr) = g^T · P · g · σ²_innovation
```

其中 `g = ∂R0/∂θ` 是从 ARX 参数到 R0 的梯度向量。关键不是具体形式，而是 **SOP 侧输入的应是 `R0_corr` 与 `SE(R0_corr)`，而不是只有方差、没有去偏的原始 `R0`**。

### 7.2 SOP 置信区间推导

电压约束的 SOP 解为：

```
I*_voltage,nom = [OCV(SOC₀) - α1^N·V1₀ - α2^N·V2₀ - V_limit] / R_eff
```

其中 `R_eff` 包含 R0：

```
R_eff = R0_corr + R1·(1-α1^N) + R2·(1-α2^N) + (dOCV/dSOC)·η·N·dt/(Q·3600)
```

SOP 对 R0 的灵敏度：

```
∂I*/∂R0 = -[OCV(SOC₀) - α1^N·V1₀ - α2^N·V2₀ - V_limit] / R_eff²
         = -I*_voltage,nom / R_eff
```

SOP 方差的一阶传播：

```
σ²(I*) = (∂I*/∂R0)² · σ²(R0_corr)
       = (I*_voltage,nom / R_eff)² · σ²(R0_corr)
```

等价地，电流标准差可写成：

```
σ(I*) = |I*_voltage,nom| · SE(R0_corr) / R_eff
```

但工程上更推荐“先构造电阻上下界，再回代到 SOP 方程”，这样比直接做 `I* ± 1.96σ(I*)` 更稳：

```
R0_upper = R0_corr + 1.96 · SE(R0_corr)
R0_lower = max(0, R0_corr - 1.96 · SE(R0_corr))

I*_voltage,cons = ΔV / [R_eff + 1.96 · SE(R0_corr)]
I*_voltage,aggr = ΔV / [R_eff - 1.96 · SE(R0_corr)]
```

其中 `ΔV = OCV(SOC₀) - α1^N·V1₀ - α2^N·V2₀ - V_limit` 表示电压余量。

### 7.3 扩展到多参数不确定性

如果 R1、R2 也有不确定性估计（从 ARX 参数恢复的协方差传播），完整的 SOP 方差为：

```
σ²(I*) = J_R^T · Σ_R · J_R
```

其中：

```
J_R = [∂I*/∂R0, ∂I*/∂R1, ∂I*/∂R2]^T

∂I*/∂R0 = -I* / R_eff
∂I*/∂R1 = -I*·(1-α1^N) / R_eff
∂I*/∂R2 = -I*·(1-α2^N) / R_eff

Σ_R = Cov(R0, R1, R2)   （从 ARX 协方差矩阵传播）
```

### 7.4 三线 SOP 输出

最终 SOP 输出不再是单一值，而是三条线。但注意置信传播应先作用于**电压约束分支**，再与其他约束取交集，而不是对最终结果做事后平移。

放电方向：

```
I_dis^x = min(I_volt^x, I_thermal, I_teacher, I_hw),   x ∈ {cons, nom, aggr}
```

充电方向建议先对电流幅值做同样处理，再恢复符号。

因此最终输出为：

```
SOP_conservative = OCV · I^cons     （供 BMS 安全策略使用）
SOP_nominal      = OCV · I^nom      （标称估计）
SOP_aggressive   = OCV · I^aggr     （供性能优化使用）
```

**进一步建议：**

1. 当 `SE(R0_corr)/R0_corr` 或 `2·1.96·σ(I*)/|I*|` 超过阈值时，标记当前 SOP 为“低信度”。
2. 若当前活跃约束不是电压约束，则 R0 不确定性对最终 SOP 的一阶影响可能很弱；这时应把“低信度”更多视为诊断信号，而不是无差别收紧所有约束。
3. 论文表述上，建议明确写出“先去偏，再传播，再交集”的顺序，这是从 DCR 误差建模走向 SOP 风险感知输出的关键方法学增量。

**论文价值**：置信区间的宽度本身也是有意义的信号。它不仅表示参数辨识不确定性高，还直接说明“当前 SOP 安全余量需要收紧多少”，因此可以作为实时功率放权策略的依据。

---

## 8. 消融实验设计

### 8.1 实验矩阵

| 配置编号 | 第一层（闭式） | 第二层（Newton） | 第三层（联合） | 第四层（时序） | 第五层（置信） |
|---------|:---:|:---:|:---:|:---:|:---:|
| A（基线） | - | - | - | - | - |
| B | + | - | - | - | - |
| C | + | + | - | - | - |
| D | + | + | + | - | - |
| E | + | + | + | + | - |
| F（完整） | + | + | + | + | + |

### 8.2 评估指标

**精度指标**（与高精度基线对比）：

- SOP 绝对误差：`|I*_method - I*_baseline|`，基线用二分法 100 次迭代
- SOP 相对误差：`|I*_method - I*_baseline| / I*_baseline`
- 最大误差：全工况最差情况

**效率指标**：

- 每步平均迭代次数
- 每步平均模型评估次数（含闭式公式评估）
- 总计算时间
- 相比基线的加速比

**鲁棒性指标**：

- 不同 SOC 区间的收敛行为（特别是 SOC < 5% 和 SOC > 95%）
- 不同温度下的收敛行为
- 大电流脉冲切换时的跟踪性能

### 8.3 对比工况

| 工况 | 特点 | 验证重点 |
|------|------|---------|
| UDDS | 城市工况，频繁启停 | 时序预测在脉冲切换时的表现 |
| HWFET | 高速公路，平稳 | 时序预测的稳态加速效果 |
| US06 | 激进驾驶，大电流 | Newton 在极端 SOC 区域的鲁棒性 |
| 恒流放电 | 从 100% → 0% SOC | OCV 非线性区域的收敛性 |
| 脉冲充放电 | 交替大电流 | 联合约束切换的正确性 |

### 8.4 预期结果

| 配置 | 平均迭代/步 | 加速比（vs 基线 A） | SOP 误差 |
|------|-----------|-------------------|---------|
| A（二分 + 逐步仿真 + 分离） | 40 × 10 × 4 = 1600 eval | 1× | 基准 |
| B（闭式 + 二分 + 分离） | 40 × 4 = 160 eval | ~10× | 0 |
| C（闭式 + Newton + 分离） | 5 × 4 = 20 eval | ~80× | < 0.01A |
| D（闭式 + Newton + 联合） | 5 × 2 = 10 eval | ~160× | < 0.01A |
| E（闭式 + Newton + 联合 + 时序） | ~2.3 × 2 = 4.6 eval | ~350× | < 0.05A |
| F（E + 置信区间） | ~5 eval（额外 1 次方差计算） | ~320× | 附带置信带 |

---

## 9. 论文叙事框架

### 9.1 标题建议

> Accelerated State-of-Power Estimation for Lithium-Ion Batteries Based on Second-Order ECM with Model-Informed Predictor-Corrector Search

或中文：

> 基于模型驱动预测-校正搜索的二阶等效电路模型锂电池功率状态快速估计方法

### 9.2 方法论段落结构

```
Section III: SOP Solving Methodology

  A. Problem Formulation
     - 多约束 SOP 的根查找问题形式化
     - 可行性函数的单调性证明

  B. Closed-Form ECM Response under Constant Current
     - 闭式状态演化公式
     - 约束端点分析（最严约束在 horizon 末端）

  C. Model-Jacobian Accelerated Newton Search
     - R_eff 推导与物理含义
     - Safeguarded Newton 算法
     - 收敛性定理与证明

  D. Multi-Constraint Joint Search
     - 联合可行性函数
     - 活跃约束切换分析
     - 活跃约束图谱

  E. Predictor-Corrector Temporal Estimation
     - 状态灵敏度推导（隐函数定理）
     - 预测-校正格式
     - 自适应退化机制

  F. Confidence-Aware SOP with Uncertainty Propagation
     - R0 方差到 SOP 方差的解析传播
     - 三线 SOP 输出
```

### 9.3 与现有文献的定位

| 文献方法 | 本文改进 |
|---------|---------|
| 恒流假设 + 端电压代数方程求 SOP | 引入多步 horizon 滚动预测，考虑极化动态 |
| ECM + 二分搜索 SOP | 解析 Jacobian → Newton 加速，证明收敛性 |
| SPMe + 数值搜索 SOP | ECM 替代 SPMe，计算量降低数个量级 |
| GPR 代理模型加速 | 模型驱动的解析加速，无需训练数据，可解释性更强 |
| 单约束 SOP | 多约束联合搜索 + 活跃约束图谱分析 |
| 点估计 SOP | 置信区间 SOP，融合参数辨识不确定性 |

---

## 10. 实施优先级

| 优先级 | 层次 | 实施内容 | 工作量 | 论文贡献权重 |
|-------|------|---------|-------|------------|
| P0 | 第一层 | 闭式响应替代 `is_feasible()` 内层循环 | 小 | 基础，非独立贡献 |
| P1 | 第二层 | Safeguarded Newton + R_eff 推导 | 中 | 核心方法贡献 |
| P2 | 第三层 | 联合搜索 + 活跃约束图谱 | 中 | 重要分析贡献 |
| P3 | 第四层 | Predictor-Corrector + 自适应退化 | 中 | 核心方法贡献 |
| P4 | 第五层 | SOP 置信区间传播 | 小 | 差异化贡献 |

建议实施顺序：P0 → P1 → P2 → P4 → P3（P4 依赖 P1 的 R_eff，P3 依赖 P1 和 P2）。
