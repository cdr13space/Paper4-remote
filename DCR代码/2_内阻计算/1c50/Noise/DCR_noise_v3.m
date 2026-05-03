%% ============================================================================
% 单通道 R0 在线辨识 + 仅电压测量误差的 95% 误差带（同色配对）+ 加噪仿真对比
% 说明：
% - 误差带：R0_hat ± 1.96 * σ_U * sqrt( P(4,4) )，只考虑电压传感器噪声；
% - P(4,4) 来自 RLS 的协方差更新（与遗忘因子一致，数值更稳）；
% - 弱激励（电流几乎不变）时屏蔽带，避免“蓝色高墙”；
% - 误差带与对应噪声仿真曲线做“同色配对”。
% ============================================================================

clc, clear, close all;

%% -------------------- 数据读取：单通道 --------------------
path4 = "../1c_new50_0902.xlsx";
data = readtable(path4, "VariableNamingRule", "preserve");

V_raw = data.("电压2");
I_raw = data.("电流2");

% 防止 NaN/空值传入回归量：线性插值（端点用最近值）
Voltage_all = fillmissing(V_raw(:), 'linear', 'EndValues', 'nearest');
Current_all = fillmissing(I_raw(:), 'linear', 'EndValues', 'nearest');

t = (0:length(Voltage_all)-1)';    
num_points = length(t);
fprintf('数据读取完成，数据长度: %d\n', num_points);

%% -------------------- RLS 初始化（单通道） --------------------
init_params = [3.333, 0.0006];         % [初始开路电压，初始欧姆内阻]
theta  = zeros(6, num_points);         % 参数：[V(k-1) V(k-2) 1 I(k) I(k-1) I(k-2)]
P      = eye(6);                       % 协方差矩阵初始化
lambda = 0.9999;                       % 遗忘因子（越小越“短记忆”）

R0_record = zeros(num_points,1);       % R0 估计轨迹（Ω）

%% -------------------- 主循环：纯 RLS --------------------
fprintf('开始 R0 在线参数辨识（纯RLS）...\n');
for k = 1:num_points
    if k > 3
        % 回归向量与观测
        phi = [Voltage_all(k-1); Voltage_all(k-2); 1; ...
               Current_all(k);   Current_all(k-1); Current_all(k-2)];
        y_k = Voltage_all(k);

        % 预测误差 e_k = y_k - θ_{k-1}^T φ_k
        eps_k = y_k - theta(:,k-1)'*phi;

        % 增益与更新；括号顺序很重要
        Pphi = P*phi;
        L_k  = Pphi / (lambda + phi'*Pphi);
        P    = (P - L_k*phi'*P) / lambda;
        theta(:,k) = theta(:,k-1) + L_k*eps_k;
    else
        % 前 3 个样本用初始化
        theta(:,k) = [0; 0; init_params(1); init_params(2); 0; 0];
    end

    % R0 = -θ4
    R0_record(k) = -theta(4,k);
end
fprintf('R0 在线参数辨识完成!\n');

%% -------------------- 用 RLS 的 P(4,4) 画“电压-only” 95% 误差带 --------------------
% 思路：Std(R0_hat) ≈ σ_U * sqrt(P(4,4))  （仅考虑电压噪声，忽略电流噪声与建模偏差）
% 下面“再跑一遍 RLS”只为记录 P(4,4)。你也可以在上面的主循环里顺手存 P(4,4)。

sigmaU_list = [1e-3, 5e-3, 10e-3, 15e-3, 20e-3, 30e-3];  % 电压噪声标准差：1,5,10,15,20,30 mV
P44 = NaN(num_points,1);

theta2 = zeros(6, num_points);
P2 = eye(6);
for k = 1:num_points
    if k > 3
        phi = [Voltage_all(k-1); Voltage_all(k-2); 1; ...
               Current_all(k);   Current_all(k-1); Current_all(k-2)];
        yk  = Voltage_all(k);
        eps = yk - theta2(:,k-1)'*phi;

        Pphi = P2*phi; 
        Lk   = Pphi / (lambda + phi'*Pphi);
        P2   = (P2 - Lk*phi'*P2) / lambda;
        theta2(:,k) = theta2(:,k-1) + Lk*eps;

        P44(k) = P2(4,4);     % 记录每个样本时刻的 P(4,4)
    else
        theta2(:,k) = [0;0;init_params(1);init_params(2);0;0];
        P44(k) = P2(4,4);
    end
end

% 弱激励屏蔽：电流滑窗标准差太小 → 信息不足 → 不画带
Wstd = 200;                                          % 按采样率调整（窗口大小越大越平滑）
Ist  = movstd(Current_all, Wstd, 'omitnan');         % 电流的滑窗标准差
thr  = max(0.01*std(Current_all, 'omitnan'), 1e-3);  % 自适应门限（全局 std 的 1% 与 1e-3 取大者）
mask = Ist > thr & (1:num_points)'>=Wstd;            % 只有有激励且窗口已满才算带

R0_mOhm = R0_record * 1000;                          % 中心线（mΩ）
vol_lo = NaN(num_points, numel(sigmaU_list));        % 误差带下界
vol_hi = NaN(num_points, numel(sigmaU_list));        % 误差带上界
for jj = 1:numel(sigmaU_list)
    sd  = sqrt(max(P44,0)) * sigmaU_list(jj);        % Std(R0_hat) 近似
    bw  = 1.96 * sd * 1000;                          % 95% 带宽（mΩ）
    vol_lo(mask,jj) = R0_mOhm(mask) - bw(mask);
    vol_hi(mask,jj) = R0_mOhm(mask) + bw(mask);
end

%% -------------------- 电压加噪验证 —— 得到 R0_noisy（与误差带同档位） --------------------
rng(42,'twister');                                   % 固定随机种子，可复现
noise_std = sigmaU_list;                              % 保持与误差带档位一致
theta_noisy = zeros(6, num_points, numel(noise_std));
R0_noisy    = zeros(num_points, numel(noise_std));

for ii = 1:numel(noise_std)
    Vn = Voltage_all + noise_std(ii)*randn(size(Voltage_all));
    Pn = eye(6); thet = zeros(6,num_points);

    for k = 1:num_points
        if k > 3
            phi = [Vn(k-1); Vn(k-2); 1; ...
                   Current_all(k); Current_all(k-1); Current_all(k-2)];
            yk  = Vn(k);
            eps_k = yk - thet(:,k-1)'*phi;

            Pphi = Pn*phi; 
            Lk   = Pphi / (lambda + phi'*Pphi);
            Pn   = (Pn - Lk*phi'*Pn) / lambda;
            thet(:,k) = thet(:,k-1) + Lk*eps_k;
        else
            thet(:,k) = [0;0;init_params(1);init_params(2);0;0];
        end
        R0_noisy(k,ii) = -thet(4,k);
    end
    theta_noisy(:,:,ii) = thet;
end

%% -------------------- 图A：只看原始与“加噪”曲线（不带误差带） --------------------
figure('Position',[100,100,1200,420]); hold on; grid on; box on;
plot(t(7:end), R0_record(7:end)*1000, 'k-', 'LineWidth', 2, 'DisplayName','原始');

% 6 色调色板（ColorBrewer 风格）：蓝/橙/绿/红/紫/棕
palette = [0.121 0.466 0.705;   % blue
           1.000 0.498 0.054;   % orange
           0.172 0.627 0.172;   % green
           0.839 0.153 0.157;   % red
           0.580 0.404 0.741;   % purple
           0.549 0.337 0.294];  % brown

% 线型（可自定义：为了区分，给 6 条不同线型）
ls = {'--','-.',':','--','-.',':'};

for ii = 1:numel(noise_std)
    plot(t(7:end), R0_noisy(7:end,ii)*1000, ls{ii}, 'Color', palette(ii,:), ...
        'LineWidth', 1.8, 'DisplayName', sprintf('带噪 %.0f mV', noise_std(ii)*1e3));
end
ylabel('R_0 (m\Omega)'); xlabel('时间 (样本)'); ylim([0 0.8]);
title('R_0 估计：原始 vs 电压加噪仿真（不带误差带）');
legend('Location','best');

%% -------------------- 图B：误差带 + 曲线叠加（同色配对，不遮挡） --------------------
figure('Position',[100,100,1200,420]); hold on; grid on; box on;

% 1) 先画误差带（面片颜色=曲线颜色；先画=在底层，不遮线）
for jj = 1:numel(sigmaU_list)
    m = ~isnan(vol_lo(:,jj)) & ~isnan(vol_hi(:,jj));
    if any(m)
        tt = t(m); lo = vol_lo(m,jj); hi = vol_hi(m,jj);
        fill([tt; flipud(tt)], [lo; flipud(hi)], palette(jj,:), ...
             'EdgeColor','none','FaceAlpha',0.25, ...
             'DisplayName', sprintf('95%%带 (\\sigma_U=%.0f mV)', sigmaU_list(jj)*1e3));
    end
end

% 2) 再画中心线（黑色）与“加噪曲线”（同色）
plot(t, R0_mOhm, 'k-', 'LineWidth', 1.8, 'DisplayName','R_0估计(中心线)');

for jj = 1:numel(sigmaU_list)
    plot(t(7:end), R0_noisy(7:end,jj)*1000, ls{jj}, ...
        'LineWidth', 2.0, 'Color', palette(jj,:), ...
        'DisplayName', sprintf('带噪 %.0f mV', noise_std(jj)*1e3));
end

xlabel('时间 (样本)'); ylabel('R_0 (m\Omega)');
title('R_0：原始/加噪曲线 + 仅电压测量误差95%带（同色配对）');
legend('Location','best'); ylim([0 0.8]);

