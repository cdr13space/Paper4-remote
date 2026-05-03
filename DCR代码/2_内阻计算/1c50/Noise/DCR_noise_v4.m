%% ============================================================================
% 单通道 R0 在线辨识 + 仅“电流测量误差”的 95% 误差带（同色配对）+ 加噪仿真对比
% 说明：
% - 控制变量法：只对“电流”加入测量噪声（1/5/10/20/30/50 mA），电压不加噪；
% - 误差带：对每个 σI 做 R 次复现（蒙特卡洛），取 R0 的样本标准差 sd_R0(k)，
%           95% CI = R0_hat(k) ± 1.96 * sd_R0(k)（不去偏中心）；
% - 弱激励（电流几乎不变）时屏蔽带，避免“蓝墙”；
% - 误差带与对应的带噪曲线颜色一致。
% ============================================================================

clc, clear, close all;

%% -------------------- 数据读取：单通道 --------------------
path4 = "../1c_new50_0902.xlsx";
data = readtable(path4, "VariableNamingRule", "preserve");

V_raw = data.("电压1");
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

%% -------------------- 主循环：纯 RLS（基线：无噪声） --------------------
fprintf('开始 R0 在线参数辨识（纯RLS，基线）...\n');
for k = 1:num_points
    if k > 3
        phi = [Voltage_all(k-1); Voltage_all(k-2); 1; ...
               Current_all(k);   Current_all(k-1); Current_all(k-2)];
        y_k = Voltage_all(k);

        eps_k = y_k - theta(:,k-1)'*phi;

        Pphi = P*phi;
        L_k  = Pphi / (lambda + phi'*Pphi);
        P    = (P - L_k*phi'*P) / lambda;
        theta(:,k) = theta(:,k-1) + L_k*eps_k;
    else
        theta(:,k) = [0; 0; init_params(1); init_params(2); 0; 0];
    end

    R0_record(k) = -theta(4,k);
end
fprintf('R0 在线参数辨识完成!\n');

%% -------------------- 仅“电流测量误差”的 95%% 误差带（蒙特卡洛法） --------------------
% 电流噪声标准差（单位 A）：1/5/10/20/30/50 mA
sigmaI_list = [1, 5, 10, 20, 30, 50]*1e-3;   % [A]

% 弱激励屏蔽参数（电流滑窗标准差阈值）
Wstd = 200;                                        % 按采样率调整
Ist  = movstd(Current_all, Wstd, 'omitnan');
thr  = max(0.01*std(Current_all, 'omitnan'), 1e-3);
mask = Ist > thr & (1:num_points)'>=Wstd;          % 有激励且窗已满

% 蒙特卡洛重复次数（可调，越大越稳，代价越慢）
Rmc = 50;
rng(7,'twister');                                  % 固定种子

% 为每个 σI 计算 sd_R0(k)（由 MC 产生）
sd_R0 = NaN(num_points, numel(sigmaI_list));       % 单位：Ω
R0_mOhm = R0_record*1000;

% 为展示叠加曲线，保存每个 σI 的“一次加噪”轨迹（非平均）
R0_noisyI = zeros(num_points, numel(sigmaI_list)); % 单次示例曲线（Ω）

fprintf('开始蒙特卡洛（仅电流噪声）...\n');
for jj = 1:numel(sigmaI_list)
    sigI = sigmaI_list(jj);

    % 存放本 σI 下 R 次复现得到的 R0 轨迹
    R0_stack = zeros(num_points, Rmc);

    for r = 1:Rmc
        % 给电流加噪（电压不加噪）
        In = Current_all + sigI*randn(size(Current_all));

        % 在噪声电流上跑一遍 RLS
        thet = zeros(6,num_points); Pn = eye(6);
        R0_hat = zeros(num_points,1);
        for k = 1:num_points
            if k > 3
                phi = [Voltage_all(k-1); Voltage_all(k-2); 1; ...
                       In(k); In(k-1); In(k-2)];
                yk  = Voltage_all(k);
                eps_k = yk - thet(:,k-1)'*phi;

                Pphi = Pn*phi; 
                Lk   = Pphi / (lambda + phi'*Pphi);
                Pn   = (Pn - Lk*phi'*Pn) / lambda;
                thet(:,k) = thet(:,k-1) + Lk*eps_k;
            else
                thet(:,k) = [0;0;init_params(1);init_params(2);0;0];
            end
            R0_hat(k) = -thet(4,k);
        end
        R0_stack(:,r) = R0_hat;

        % 保存第1次复现作为“示例曲线”（用于叠加展示）
        if r == 1
            R0_noisyI(:,jj) = R0_hat;
        end
    end

    % 样本标准差（不去偏中心）：仅在 mask 区间内有效
    s = std(R0_stack, 0, 2, 'omitnan');   % Ω
    s(~mask) = NaN;
    sd_R0(:,jj) = s;

    fprintf('σ_I = %4.0f mA 完成（R=%d）\n', sigI*1e3, Rmc);
end
fprintf('蒙特卡洛完成。\n');

% 由 sd_R0 形成 95% 误差带（单位 mΩ）
I_lo = NaN(num_points, numel(sigmaI_list));
I_hi = NaN(num_points, numel(sigmaI_list));
for jj = 1:numel(sigmaI_list)
    bw = 1.96 * sd_R0(:,jj) * 1000;  % 带宽 mΩ
    I_lo(:,jj) = R0_mOhm - bw;
    I_hi(:,jj) = R0_mOhm + bw;
end

%% -------------------- 图A：只看原始与“电流加噪”曲线（不带误差带） --------------------
figure('Position',[100,100,1200,420]); hold on; grid on; box on;
plot(t(7:end), R0_mOhm(7:end), 'k-', 'LineWidth', 2, 'DisplayName','原始');

% 6 色调色板（蓝/橙/绿/红/紫/棕）
palette = [0.121 0.466 0.705;   % blue
           1.000 0.498 0.054;   % orange
           0.172 0.627 0.172;   % green
           0.839 0.153 0.157;   % red
           0.580 0.404 0.741;   % purple
           0.549 0.337 0.294];  % brown

ls = {'--','-.',':','--','-.',':'};  % 线型区分

for jj = 1:numel(sigmaI_list)
    plot(t(7:end), R0_noisyI(7:end,jj)*1000, ls{jj}, 'Color', palette(jj,:), ...
        'LineWidth', 1.8, 'DisplayName', sprintf('电流加噪 %.0f mA', sigmaI_list(jj)*1e3));
end
ylabel('R_0 (m\Omega)'); xlabel('时间 (样本)'); ylim([0 0.8]);
title('R_0 估计：原始 vs 电流加噪仿真（不带误差带）');
legend('Location','best');

%% -------------------- 图B：误差带 + 曲线叠加（同色配对，不遮挡） --------------------
figure('Position',[100,100,1200,420]); hold on; grid on; box on;

% 1) 先画误差带（同色、半透明；先画=在底层）
for jj = 1:numel(sigmaI_list)
    m = ~isnan(I_lo(:,jj)) & ~isnan(I_hi(:,jj));
    if any(m)
        tt = t(m); lo = I_lo(m,jj); hi = I_hi(m,jj);
        fill([tt; flipud(tt)], [lo; flipud(hi)], palette(jj,:), ...
            'EdgeColor','none','FaceAlpha',0.25, ...
            'DisplayName', sprintf('95%%带 (\\sigma_I=%.0f mA)', sigmaI_list(jj)*1e3));
    end
end

% 2) 再画中心线与“电流加噪”示例曲线（同色）
plot(t, R0_mOhm, 'k-', 'LineWidth', 1.8, 'DisplayName','R_0估计(中心线)');
for jj = 1:numel(sigmaI_list)
    plot(t(7:end), R0_noisyI(7:end,jj)*1000, ls{jj}, ...
        'LineWidth', 2.0, 'Color', palette(jj,:), ...
        'DisplayName', sprintf('电流加噪 %.0f mA', sigmaI_list(jj)*1e3));
end

xlabel('时间 (样本)'); ylabel('R_0 (m\Omega)');
title('R_0：原始/电流加噪曲线 + 仅“电流测量误差”95%带（同色配对）');
legend('Location','best'); ylim([0 0.8]);

%% -------------------- 备注 --------------------
% 1) 这里的误差带只反映“电流测量噪声 σ_I”的影响；电压噪声与建模偏差未计入。
% 2) 弱激励屏蔽通过电流滑窗标准差实现（Ist<=thr 的时段不画带）；可调 Wstd 与 thr。
% 3) Rmc 可调；越大越稳但耗时更长。保持 rng 固定便于复现。
% 4) 不去偏：中心线为“无噪声”基线 R0 估计，误差带宽度来自 MC 的样本标准差。
