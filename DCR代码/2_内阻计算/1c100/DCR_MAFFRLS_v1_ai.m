%% 全分解（按分量）遗忘因子 RLS
clc; clear; close all;

%% 读取数据（修正了电流通道）
path4 = "1c_new_0902.xlsx";
data = readtable(path4, "VariableNamingRule", "preserve");

Current_1 = data.("电流2");     % <--- 修正
Voltage_1 = data.("电压1");

% 选择通道（此处只用一路）
Current = Current_1(:);
Voltage = Voltage_1(:);
t = (0:numel(Current)-1)';    
N = numel(t);
fprintf('数据读取完成，数据长度: %d\n', N);

%% RLS 初始化
% 参数: [V_{k-1}, V_{k-2}, 1, I_k, I_{k-1}, I_{k-2}]
theta = zeros(6, N);
R0_record = zeros(N,1);

% 各分量初始协方差（可按经验调）
P = [1e2; 1e2; 1e3; 1; 1; 1];  % 当前时刻的 P_i
P_hist = zeros(6, N); P_hist(:,1) = P;

% 自适应遗忘参数 ζ_i（量纲与 s_i=phi_i^2*P_i 一致）
zeta = [10; 10; 10; 10; 10; 10];

% λ 的上下限与数值保护
lam_min = 0.95; 
lam_max = 0.9999;
eps_s   = 1e-12;

lambda_hist = lam_max * ones(6,N);   % 记录 λ_i(k)

%% 递推
for k = 1:N
    if k < 3
        theta(:,k) = [0; 0; 0; 0; 0; 0];  % 或你的 init_params
        R0_record(k) = -theta(4,k);
        P_hist(:,k) = P;
        continue;
    end

    % 回归向量与测量
    phi = [Voltage(k-1); Voltage(k-2); 1; Current(k); Current(k-1); Current(k-2)];
    yk  = Voltage(k);
    e   = yk - theta(:,k-1).' * phi;   % 预测误差

    % s_i = phi_i^2 * P_i
    s = (phi.^2) .* P;

    % 稳健 λ_i = zeta/(zeta + s)
    lam = zeta ./ (s + zeta + eps_s);
    lam = min(max(lam, lam_min), lam_max);
    lambda_hist(:,k) = lam;

    % 时间更新: Pminus_i = P_i / λ_i
    Pminus = P ./ lam;

    % 公共分母 denom = 1 + sum(phi_i^2 * Pminus_i)
    denom = 1 + sum((phi.^2) .* Pminus);

    % 增益（与 θ 更新一致）
    K = (Pminus .* phi) / denom;

    % 参数更新
    theta(:,k) = theta(:,k-1) + K * e;

    % 协方差更新（保持对角、与 K 一致）
    P = Pminus .* (1 - phi .* K);
    P = max(P, 1e-12);   % 防止负数/退化

    % 记录
    P_hist(:,k) = P;
    R0_record(k) = -theta(4,k);  % 若模型定义相反，可去掉负号
    if mod(k, 10000) == 0
        fprintf('处理进度: %d/%d (%.1f%%)\n', k, N, 100*k/N);
    end
end

%% 可视化
figure;
plot(t(7:end), R0_record(7:end)*1000, ':', 'LineWidth', 1.2);
grid on;
ylabel('内阻 R_0 (mΩ)'); xlabel('时间 (s)');
title('在线辨识内阻（全分解 RLS）'); ylim([0 1]);

%% 保存到 .mat
out = struct();
out.theta        = theta;
out.R0_record    = R0_record;
out.lambda_hist  = lambda_hist;
out.P_hist       = P_hist;
out.t            = t;
save('rls_full_decomp_result.mat','-struct','out','-v7.3');
fprintf('已保存结果到 rls_full_decomp_result.mat\n');
