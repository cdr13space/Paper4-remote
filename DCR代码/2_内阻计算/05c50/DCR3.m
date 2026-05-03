%% ============================================================================
clc, clear, close all;

%% 四路数据读取部分
path4 = "05c_new.xlsx";
data = readtable(path4, "VariableNamingRule", "preserve");

% TODO(可选)：如果表里有“电流1”，把下一行改回 data.("电流1")
Current_1 = data.("电流2");  % <--- 检查列名
Voltage_1 = data.("电压1");

Current_2 = data.("电流2");
Voltage_2 = data.("电压2");

Current_3 = data.("电流3");
Voltage_3 = data.("电压3");

Current_4 = data.("电流4");
Voltage_4 = data.("电压4");

Current_all = [Current_1, Current_2, Current_3, Current_4];
Voltage_all = [Voltage_1, Voltage_2, Voltage_3, Voltage_4];

t = (0:length(Current_1)-1)';    % 时间向量（假定 1 Hz）
num_points = length(t);
num_channels = 4;
fprintf('数据读取完成，数据长度: %d\n', num_points);

%% ============================================================================
%% 四路R0在线辨识参数初始化
%% ============================================================================
init_params = [
    3.336, 0.00056;  % 通道1
    3.336, 0.00058;  % 通道2
    3.335, 0.00058;  % 通道3
    3.332, 0.00058   % 通道4
];

fprintf('四路初始化参数设置完成:\n');
for ch = 1:num_channels
    fprintf('通道%d: 电压=%.3f V, 内阻=%.6f Ω\n', ch, init_params(ch,1), init_params(ch,2));
end

theta = zeros(6, num_points, num_channels);           % [a1 a2 b0 b1 b2 b3]
P      = repmat(1E0 * eye(6), [1, 1, num_channels]);  % 协方差
P_all  = zeros(6,6,num_points,num_channels);          % 记录每时刻协方差
lambda = 0.9999;
R0_record = zeros(num_points, num_channels);
a1_record = zeros(num_points, num_channels);
a2_record = zeros(num_points, num_channels);
a3_record = zeros(num_points, num_channels);
a4_record = zeros(num_points, num_channels);
a5_record = zeros(num_points, num_channels);
a6_record = zeros(num_points, num_channels);

%% ============================================================================
%% 主循环：四路纯RLS
%% ============================================================================
fprintf('开始四路R0在线参数辨识（纯RLS版）...\n');

for k = 1:num_points
    for ch = 1:num_channels
        Current = Current_all(:, ch);
        Voltage = Voltage_all(:, ch);

        if k > 3
            phi = [Voltage(k-1), Voltage(k-2), 1, Current(k), Current(k-1), Current(k-2)]';
            y_k = Voltage(k);

            y_tilde = (y_k - theta(:, k-1, ch)' * phi);
            L_k = P(:, :, ch) * phi / (lambda + phi' * P(:, :, ch) * phi);

            P(:, :, ch) = (P(:, :, ch) - L_k * phi' * P(:, :, ch)) / lambda;
            theta(:, k, ch) = theta(:, k-1, ch) + L_k * y_tilde;
        else
            theta(:, k, ch) = [0; 0; init_params(ch,1); init_params(ch,2); 0; 0];
        end

        a1_record(k, ch) = theta(1, k, ch);
        a2_record(k, ch) = theta(2, k, ch);
        a3_record(k, ch) = theta(3, k, ch);
        a4_record(k, ch) = theta(4, k, ch);
        a5_record(k, ch) = theta(5, k, ch);
        a6_record(k, ch) = theta(6, k, ch);
        R0_record(k, ch) = theta(6, k, ch)/max(theta(2, k, ch), eps);
        P_all(:,:,k,ch) = P(:,:,ch);
    end

    if mod(k, 10000) == 0
        fprintf('处理进度: %d/%d (%.1f%%)\n', k, num_points, k/num_points*100);
    end
end

fprintf('四路R0在线参数辨识完成!\n');

%% ============================================================================
%% SOC（与原脚本一致）
%% ============================================================================
charge_segments = [64,73; 3333,3342; 6602,6611; 9871,9880; 13140,13149; 
    16409,16418; 19678,19687; 22947,22956; 26216,26225; 29485,29494; 
    32753,32762; 36022,36031; 39291,39299; 42560,42569; 45828,45837; 
    49097,49106] + 1;

discharge_segments = [13,22; 3283,3291; 6552,6560; 9820,9829; 13089,13099; 
    16359,16367; 19628,19637; 22897,22906; 26166,26174; 29434,29443; 
    32703,32712; 35971,35980; 39240,39250; 42509,42518; 45777,45786; 
    49046,49055] + 1;

SOC = NaN(num_points, 1);
soc_values = 0.95:-0.05:0.20;
num_segments = min(size(charge_segments, 1), length(soc_values));
for i = 1:min(size(charge_segments, 1), num_segments)
    start_idx = charge_segments(i, 1);
    end_idx = charge_segments(i, 2);
    if start_idx <= num_points && end_idx <= num_points
        SOC(start_idx:end_idx) = soc_values(i);
    end
end
for i = 1:min(size(discharge_segments, 1), num_segments)
    start_idx = discharge_segments(i, 1);
    end_idx = discharge_segments(i, 2);
    if start_idx <= num_points && end_idx <= num_points
        SOC(start_idx:end_idx) = soc_values(i);
    end
end

%% ============================================================================
%% 参数蒙特卡洛 + Fieller（解析）  % === 新增/更新 ===
%% ============================================================================
fprintf('开始参数蒙特卡洛不确定性评估（含 Fieller）...\n');
M = 2048;                 % MC样本（对偶后总数为M）
mc_stride = 1;            % === 新增：每秒一次（如太慢可改大些）
tol_a2 = 1e-6;            % 防止分母过小
use_student_t = false;    % 小样本可开 true
alpha_ci = 0.05;
c_lambda = (1+lambda)/(1-lambda);

% Sobol + 对偶样本（通用随机数，时间上复用）
sob = sobolset(6,'Skip',1e3,'Leap',1e2);
sob = scramble(sob,'MatousekAffineOwen');
U = net(sob, M/2);
Z = icdf('Normal', U, 0, 1);
Z = [Z; -Z];

R0_med = NaN(num_points, num_channels);
R0_L   = NaN(num_points, num_channels);
R0_U   = NaN(num_points, num_channels);
R0L_Fi = NaN(num_points, num_channels);   % === 新增：Fieller 下界
R0U_Fi = NaN(num_points, num_channels);   % === 新增：Fieller 上界
p_small_a2 = NaN(num_points, num_channels);

idx_mc = (7:num_points);
idx_mc = idx_mc(mod(idx_mc, mc_stride)==0);

for ch = 1:num_channels
    for k = idx_mc
        th = theta(:,k,ch);
        Sig = c_lambda * (P_all(:,:,k,ch) + P_all(:,:,k,ch)')/2;

        % 先解析 Fieller 区间（快速稳健）
        [ciFi, fi_ok, fi_unbounded] = fieller_interval_analytic(th, Sig, alpha_ci);

        % MC + 控制变量 + 稳定性修复
        [med, ciMC, p_s, info] = mc_r0_ci(th, Sig, Z, tol_a2, use_student_t);

        % 选择策略：若分母不稳(p_s偏大) 或 Fieller 有效，则用 Fieller；否则用 MC
        use_fieller = (p_s > 0.05) || (fi_ok && ~fi_unbounded);

        if use_fieller
            R0_med(k,ch) = med;          % 中位数仍用MC的
            R0_L(k,ch)   = ciFi(1);
            R0_U(k,ch)   = ciFi(2);
        else
            R0_med(k,ch) = med;
            R0_L(k,ch)   = ciMC(1);
            R0_U(k,ch)   = ciMC(2);
        end

        % 同时把 Fieller 区间也记录下来用于对比展示
        if fi_ok && ~fi_unbounded
            R0L_Fi(k,ch) = ciFi(1);
            R0U_Fi(k,ch) = ciFi(2);
        end
        p_small_a2(k,ch) = p_s;
    end

    % 前向/后向填充成全长序列
    R0_med(:,ch) = fillmissing(R0_med(:,ch),'previous'); R0_med(:,ch) = fillmissing(R0_med(:,ch),'next');
    R0_L(:,ch)   = fillmissing(R0_L(:,ch),'previous');   R0_L(:,ch)   = fillmissing(R0_L(:,ch),'next');
    R0_U(:,ch)   = fillmissing(R0_U(:,ch),'previous');   R0_U(:,ch)   = fillmissing(R0_U(:,ch),'next');
    R0L_Fi(:,ch) = fillmissing(R0L_Fi(:,ch),'previous'); R0L_Fi(:,ch) = fillmissing(R0L_Fi(:,ch),'next');
    R0U_Fi(:,ch) = fillmissing(R0U_Fi(:,ch),'previous'); R0U_Fi(:,ch) = fillmissing(R0U_Fi(:,ch),'next');
    p_small_a2(:,ch) = fillmissing(p_small_a2(:,ch),'previous'); p_small_a2(:,ch) = fillmissing(p_small_a2(:,ch),'next');
end
fprintf('参数蒙特卡洛评估完成。\n');

%% ============================================================================
%% 可视化（叠加 Fieller 虚线）  % === 新增/更新 ===
%% ============================================================================
fprintf('\n=== 四路最终内阻值 ===\n');
for ch = 1:num_channels
    fprintf('通道%d: %.4f Ω (%.2f mΩ)\n', ch, R0_record(end, ch), R0_record(end, ch)*1000);
end

figure('Position', [100, 100, 1200, 950]);

subplot(3,2,1);
plot(t, Current_all, 'LineWidth', 1.2);
ylabel('电流 (A)'); title('四路电流数据');
legend('通道1', '通道2', '通道3', '通道4', 'Location', 'best'); grid on;

subplot(3,2,2);
plot(t, Voltage_all, 'LineWidth', 1.2);
ylabel('电压 (V)'); title('四路电压数据');
legend('通道1', '通道2', '通道3', '通道4', 'Location', 'best'); grid on;

for ch = 1:num_channels
    subplot(3,2,2+ch);
    tt = t(7:end);
    r0  = R0_record(7:end,ch)*1000;
    r0L = R0_L(7:end,ch)*1000;
    r0U = R0_U(7:end,ch)*1000;
    r0Lfi = R0L_Fi(7:end,ch)*1000;
    r0Ufi = R0U_Fi(7:end,ch)*1000;

    hold on;
    fill([tt; flipud(tt)], [r0L; flipud(r0U)], [0.85 0.85 1.0], 'EdgeColor','none', 'FaceAlpha',0.45);
    plot(tt, r0, 'LineWidth', 1.8);
    % Fieller 虚线（若存在）
    if all(isfinite([r0Lfi(1), r0Ufi(1)]))
        plot(tt, r0Lfi, '--', 'LineWidth', 1.0);
        plot(tt, r0Ufi, '--', 'LineWidth', 1.0);
        lgd = legend('95% CI(选用)','R_0 中位数','Fieller 下界','Fieller 上界','Location','best');
    else
        lgd = legend('95% CI(选用)','R_0 中位数','Location','best');
    end
    ylabel(sprintf('R_0 通道%d (mΩ)', ch));
    xlabel('时间 (s)'); grid on;
    title(sprintf('R_0 及95%%置信带（p(|a_2|<%.0e)≈%.2f%%）', tol_a2, 100*nanmean(p_small_a2(:,ch))));
    hold off;
end

% 原始六个参数轨迹（可选）
figure('Position', [100, 100, 1200, 600]); hold on
plot(t(7:end), a1_record(7:end,:), 'LineWidth', 1.2);
plot(t(7:end), a2_record(7:end,:), 'LineWidth', 1.2);
plot(t(7:end), a3_record(7:end,:), 'LineWidth', 1.2);
plot(t(7:end), a4_record(7:end,:), 'LineWidth', 1.2);
plot(t(7:end), a5_record(7:end,:), 'LineWidth', 1.2);
plot(t(7:end), a6_record(7:end,:), 'LineWidth', 1.2);
legend('a1','a2','b0','b1','b2','b3','Location','best'); grid on; hold off

%% ============================================================================
%% 保存结果（含 MC 与 Fieller）  % === 新增/更新 ===
%% ============================================================================
results_table = table(...
    t, ...
    R0_record(:,1)*1000, R0_record(:,2)*1000, R0_record(:,3)*1000, R0_record(:,4)*1000, ...
    R0_L(:,1)*1000, R0_U(:,1)*1000, ...
    R0_L(:,2)*1000, R0_U(:,2)*1000, ...
    R0_L(:,3)*1000, R0_U(:,3)*1000, ...
    R0_L(:,4)*1000, R0_U(:,4)*1000, ...
    R0L_Fi(:,1)*1000, R0U_Fi(:,1)*1000, ...
    R0L_Fi(:,2)*1000, R0U_Fi(:,2)*1000, ...
    R0L_Fi(:,3)*1000, R0U_Fi(:,3)*1000, ...
    R0L_Fi(:,4)*1000, R0U_Fi(:,4)*1000, ...
    p_small_a2(:,1), p_small_a2(:,2), p_small_a2(:,3), p_small_a2(:,4), ...
    SOC, ...
    'VariableNames', {'Time_s', ...
    'R0_Ch1_mOhm','R0_Ch2_mOhm','R0_Ch3_mOhm','R0_Ch4_mOhm', ...
    'R0L_Selected_Ch1_mOhm','R0U_Selected_Ch1_mOhm', ...
    'R0L_Selected_Ch2_mOhm','R0U_Selected_Ch2_mOhm', ...
    'R0L_Selected_Ch3_mOhm','R0U_Selected_Ch3_mOhm', ...
    'R0L_Selected_Ch4_mOhm','R0U_Selected_Ch4_mOhm', ...
    'R0L_Fieller_Ch1_mOhm','R0U_Fieller_Ch1_mOhm', ...
    'R0L_Fieller_Ch2_mOhm','R0U_Fieller_Ch2_mOhm', ...
    'R0L_Fieller_Ch3_mOhm','R0U_Fieller_Ch3_mOhm', ...
    'R0L_Fieller_Ch4_mOhm','R0U_Fieller_Ch4_mOhm', ...
    'p_small_a2_Ch1','p_small_a2_Ch2','p_small_a2_Ch3','p_small_a2_Ch4', ...
    'SOC'} );

output_path = "四路内阻辨识结果_with_CI_Fieller.xlsx";
writetable(results_table, output_path);
fprintf('\n结果已保存到: %s\n', output_path);

%% ============================================================================
%% ----------------------------- 本地函数 ------------------------------------
%% ============================================================================

function [med, ci_final, p_small, info] = mc_r0_ci(theta_hat, Sigma, Z, tol_a2, use_student_t)
% 参数蒙特卡洛: 返回 R0 的中位数/95%CI（MC），并输出信息结构体
    M = size(Z,1);

    % 鲁棒Cholesky
    L = chol_psd(Sigma);
    samples = theta_hat' + Z * L';  % [M x 6]

    % 物理/稳定性修复
    samples = project_to_stable_and_positive(samples, 1e-4, tol_a2);

    a2 = samples(:,2);
    b3 = samples(:,6);

    % R0 = b3/a2 + 控制变量（线性化）
    g0 = theta_hat(6)/max(theta_hat(2), eps);
    grad = [0; -theta_hat(6)/max(theta_hat(2),eps)^2; 0;0;0; 1/max(theta_hat(2), eps)]; % 6x1
    g_lin = g0 + (samples - theta_hat') * grad;  % [M x 1]

    R0 = b3 ./ max(a2, -tol_a2);

    vgl = var(g_lin);
    if vgl > 0
        beta = cov(R0, g_lin); beta = beta(1,2) / vgl;
    else
        beta = 0;
    end
    R0_cv = R0 - beta*(g_lin - mean(g_lin));

    med  = median(R0_cv);
    ciMC = quantile(R0_cv, [0.025, 0.975]);
    p_small = mean(abs(a2) < tol_a2);

    info.ci_mc = ciMC;
    info.R0_samples = R0_cv;
end

function [ci, ok, unbounded] = fieller_interval_analytic(theta_hat, Sigma, alpha)
% 解析 Fieller 区间（正态近似），基于 a2,b3 的 2x2 协方差
% 返回 ci=[L U]；ok 表示是否得到有限区间；unbounded 表示是否出现无界情形
    x = theta_hat(2);    % a2
    y = theta_hat(6);    % b3
    sxx = Sigma(2,2);
    syy = Sigma(6,6);
    sxy = Sigma(2,6);

    z = norminv(1 - alpha/2);
    c = z^2;

    A = x^2 - c*sxx;
    B = x*y - c*sxy;
    C = y^2 - c*syy;

    disc = B^2 - A*C;

    ok = false; unbounded = false; ci = [NaN NaN];

    if disc < 0
        % 无实根 -> 无法形成有限区间
        return
    end

    if abs(A) < eps
        unbounded = true; return
    end

    if A > 0
        r1 = (B - sqrt(disc))/A;
        r2 = (B + sqrt(disc))/A;
        ci = [min(r1,r2), max(r1,r2)];
        ok = true;
    else
        % A < 0 -> 区间为两侧无界并集（不便于画/存）
        unbounded = true;
    end
end

function L = chol_psd(S)
% 对称半正定的鲁棒Cholesky，如非PD则加抖动
    S = (S+S')/2;
    jitter = 1e-12; max_try = 8;
    for i=1:max_try
        [L,flag] = chol(S + jitter*eye(size(S)));
        if flag==0, return; end
        jitter = jitter * 10;
    end
    [U,D,~] = svd(S); D = max(D, 0); L = U*sqrt(D);
end

function Theta = project_to_stable_and_positive(Theta, epsAlpha, epsA2)
% 将样本从 (a1,a2,...) 修复到稳定 α∈(0,1)、a2< -epsA2、R0>0
    a1 = Theta(:,1);
    a2 = Theta(:,2);
    b3 = Theta(:,6);

    D = a1.^2 + 4*a2;
    D = max(D, 0);
    sD = sqrt(D);
    alpha1 = 0.5*(a1 + sD);
    alpha2 = 0.5*(a1 - sD);

    alpha1 = min(max(alpha1, epsAlpha), 1-epsAlpha);
    alpha2 = min(max(alpha2, epsAlpha), 1-epsAlpha);

    a1_new = alpha1 + alpha2;
    a2_new = -alpha1 .* alpha2;
    a2_new = min(a2_new, -epsA2);

    b3_new = sign(a2_new) .* abs(b3);

    Theta(:,1) = a1_new;
    Theta(:,2) = a2_new;
    Theta(:,6) = b3_new;
end
