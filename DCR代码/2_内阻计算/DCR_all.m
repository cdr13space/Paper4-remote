%% ============================================================================
%  脚本说明:
%  - 功能：对四通道电池数据进行在线内阻（R0）辨识，并提供不确定性量化。
%  - 方法：基于递归最小二乘法（RLS）和Errors-in-Variables (EIV) 模型的理论推导。
%  - 核心：
%    1. 使用绝对电压模型：phi = [V_{k-1}, V_{k-2}, 1, I_k, I_{k-1}, I_{k-2}]'
%    2. 在线估计 R0，并实时计算其偏差（Bias）和方差（Variance）。
%    3. 绘制 R0 的去偏估计值，并附上其 ±2σ 的不确定性区间（误差带）。
%  - 理论依据:
%    - 偏差 (EIV): Bias(θ) ≈ -G^{-1} R_{Δφ} θ_hat
%    - 方差 (渐近): Var(θ) ≈ c_lambda * σ_e^2 * G^{-1}
%  - 作者: Gemini AI
%  - 日期: 2025-10-15
%% ============================================================================

clc; clear; close all;

%% 1. 配置参数
% ============================================================================
config = configure_parameters();

%% 2. 加载并预处理数据
% ============================================================================
[data, status] = load_battery_data(config.filePath);
if ~status.success
    error(status.message);
end
fprintf('数据读取完成, 数据长度: %d\n', data.num_points);

%% 3. 估计测量噪声方差
% ============================================================================
noise_vars = estimate_measurement_noise(data.Voltage_all, data.Current_all, config.noise.MA_window);
fprintf('估计噪声方差: σ_U^2 per ch = [%g %g %g %g]\n', noise_vars.sigmaU2);
fprintf('估计噪声方差: σ_I^2 per ch = [%g %g %g %g]\n', noise_vars.sigmaI2);

%% 4. 执行在线参数辨识
% ============================================================================
results = run_online_identification(data, config, noise_vars);
fprintf('四路R0在线参数辨识完成（含推导误差带）!\n');

%% 5. 计算SOC分段
% ============================================================================
results.SOC = calculate_soc_segments(data.num_points, config.soc);
fprintf('SOC分段计算完成。\n');

%% 6. 可视化结果
% ============================================================================
plot_identification_results(data, results, config);
fprintf('结果绘图完成。\n');

%% 7. 保存结果到Excel
% ============================================================================
save_results_to_excel(results, config.output.filePath);
fprintf('\n结果已保存到: %s\n', config.output.filePath);

%% ============================================================================
%% 函数定义区
%% ============================================================================

function config = configure_parameters()
% ------------------- 1. 文件路径配置 -------------------
config.filePath = "1c50/1c_new50_0902.xlsx";

% ------------------- 2. RLS 算法配置 -------------------
config.rls.lambda = 0.9999;           % 遗忘因子 (接近1可获得更平滑的估计)
config.rls.P_initial_val = 1E0;      % 协方差矩阵P的初始值

% ------------------- 3. 偏差与方差估计算法配置 -------------------
config.eiv.alpha_G = 0.01;           % G矩阵EWMA更新的学习率
config.eiv.beta_e = 0.01;            % 创新方差σ_e^2 EWMA更新的学习率
config.eiv.G_initial_val = 1e-6;     % G矩阵初始对角值，防奇异

% ------------------- 4. 噪声估计算法配置 -------------------
config.noise.MA_window = 31;         % 移动平均窗口（奇数），用于去趋势

% ------------------- 5. 通道初始化参数 [OCV, R0] -------------------
config.channels.init_params = [
    3.333, 0.0006;   % 通道1
    3.334, 0.00062;  % 通道2
    3.333, 0.00062;  % 通道3
    3.333, 0.00062   % 通道4
    ];

% ------------------- 6. SOC分段定义 -------------------
% Python索引+1转换为MATLAB索引
config.soc.charge_segments = [64,73; 2739,2749; 5415,5423; 8090,8099; 10765,10774;
    13441,13450; 16116,16125; 18791,18800; 21466,21475; 24142,24151;
    26817,26826; 29492,29501; 32168,32177; 34843,34852; 37519,37527;
    40194,40203] + 1;
config.soc.discharge_segments = [13,22; 2688,2698; 5364,5373; 8039,8048; 10715,10724;
    13390,13399; 16065,16074; 18740,18750; 21416,21425; 24091,24100;
    26766,26775; 29442,29451; 32117,32127; 34792,34801; 37468,37477;
    40143,40152] + 1;
config.soc.values = 0.95:-0.05:0.20;

% ------------------- 7. 绘图与输出配置 -------------------
config.plot.start_idx = 7;           % 绘图时跳过前面的初始点
config.output.filePath = "四路内阻辨识结果_with_uncertainty.xlsx";
end

function [data, status] = load_battery_data(filePath)
data = struct();
status = struct('success', true, 'message', '');
try
    T = readtable(filePath, "VariableNamingRule", "preserve");

    % ========================[ 代码修正处 ]========================
    % 严格遵循原始脚本的列名映射，以避免“无法识别变量名称”的错误。
    % 注意：这里通道1和通道2的电流都使用了 "电流2" 列的数据。
    data.Current_all = [T.("电流2"), T.("电流2"), T.("电流3"), T.("电流4")];
    % ===============================================================

    data.Voltage_all = [T.("电压1"), T.("电压2"), T.("电压3"), T.("电压4")];
    data.t = (0:height(T)-1)';
    data.num_points = height(T);
    data.num_channels = size(data.Current_all, 2);
catch ME
    status.success = false;
    status.message = sprintf('文件读取失败: %s. 错误信息: %s', filePath, ME.message);
end
end

function noise_vars = estimate_measurement_noise(Voltage_all, Current_all, MAW)
num_channels = size(Voltage_all, 2);
sigmaU2 = zeros(1, num_channels);
sigmaI2 = zeros(1, num_channels);

for ch = 1:num_channels
    V_res = Voltage_all(:, ch) - movmean(Voltage_all(:, ch), MAW);
    I_res = Current_all(:, ch) - movmean(Current_all(:, ch), MAW);

    % 使用中位数绝对偏差(MAD)鲁棒地估计标准差
    madV = median(abs(V_res - median(V_res)));
    madI = median(abs(I_res - median(I_res)));

    % MAD转换为标准差，再平方得到方差。eps避免为0。
    sigmaU2(ch) = (1.4826 * madV)^2 + eps;
    sigmaI2(ch) = (1.4826 * madI)^2 + eps;
end

noise_vars.sigmaU2 = sigmaU2;
noise_vars.sigmaI2 = sigmaI2;
end

function results = run_online_identification(data, config, noise_vars)
% 初始化
num_params = 6;
theta = zeros(num_params, data.num_points, data.num_channels);
P = repmat(config.rls.P_initial_val * eye(num_params), [1, 1, data.num_channels]);
G = repmat(config.eiv.G_initial_val * eye(num_params), [1, 1, data.num_channels]);
sigma2_e = 1e-6 * ones(1, data.num_channels);

R0_debias = zeros(data.num_points, data.num_channels);
R0_std = zeros(data.num_points, data.num_channels);
all_params_record = zeros(num_params, data.num_points, data.num_channels);

condG  = nan(data.num_points, data.num_channels);
sigmaE = nan(data.num_points, data.num_channels);
c_lambda = (1 - config.rls.lambda) / (1 + config.rls.lambda);

fprintf('开始四路R0在线参数辨识...\n');
% 主循环
for k = 1:data.num_points
    for ch = 1:data.num_channels
        if k > 3
            % --- RLS 核心更新 ---
            phi = [data.Voltage_all(k-1, ch); data.Voltage_all(k-2, ch); 1; ...
                data.Current_all(k, ch); data.Current_all(k-1, ch); data.Current_all(k-2, ch)];
            y_k = data.Voltage_all(k, ch);
            y_tidle = y_k - theta(:, k-1, ch)' * phi;

            L_k = P(:, :, ch) * phi / (config.rls.lambda + phi' * P(:, :, ch) * phi);
            P(:, :, ch) = (P(:, :, ch) - L_k * phi' * P(:, :, ch)) / config.rls.lambda;
            theta(:, k, ch) = theta(:, k-1, ch) + L_k * y_tidle;

            % --- EIV 偏差与方差计算 ---
            % (A) 更新信息矩阵 G_k
            G(:,:,ch) = (1 - config.eiv.alpha_G) * G(:,:,ch) + config.eiv.alpha_G * (phi * phi');
            Ginv = pinv(G(:,:,ch)); % 使用pinv更稳健

            % (B) 构造噪声协方差 R_{Δφ}
            R_dphi = diag([noise_vars.sigmaU2(ch), noise_vars.sigmaU2(ch), 0, ...
                noise_vars.sigmaI2(ch), noise_vars.sigmaI2(ch), noise_vars.sigmaI2(ch)]);

            % (C) 计算偏差
            bias_theta = -Ginv * R_dphi * theta(:, k, ch);
            bias_R0 = -bias_theta(4);

            % (D) 更新创新方差 σ_e^2
            sigma2_e(ch) = (1 - config.eiv.beta_e) * sigma2_e(ch) + config.eiv.beta_e * (y_tidle^2);

            condG(k, ch)  = cond(G(:,:,ch));   % 信息矩阵的条件数
            sigmaE(k, ch) = sigma2_e(ch);      % 创新方差的EWMA

            % (E) 计算方差
            var_R0 = c_lambda * sigma2_e(ch) * Ginv(4, 4);

            % (F) 记录去偏均值与标准差
            R0_debias(k, ch) = -theta(4, k, ch) - bias_R0;
            R0_std(k, ch) = sqrt(max(var_R0, 0)); % 避免对负数开方
        else
            % 初始化前几步
            init_p = config.channels.init_params(ch, :);
            theta(:, k, ch) = [0; 0; init_p(1); -init_p(2); 0; 0]; % 注意R0符号
            R0_debias(k, ch) = init_p(2);
            R0_std(k, ch) = 0; % 初始标准差为0
        end
        all_params_record(:, k, ch) = theta(:, k, ch);
    end
    if mod(k, 10000) == 0
        fprintf('处理进度: %d/%d (%.1f%%)\n', k, data.num_points, k/data.num_points*100);
    end
end
results.R0_debias   = R0_debias;
results.R0_std      = R0_std;
results.all_params  = all_params_record;
results.condG       = condG;       % 新增：条件数轨迹
results.sigmaE      = sigmaE;      % 新增：创新方差轨迹
end

function SOC = calculate_soc_segments(num_points, soc_config)
SOC = NaN(num_points, 1);

% 为充电段分配SOC值
num_charge_seg = min(size(soc_config.charge_segments, 1), length(soc_config.values));
for i = 1:num_charge_seg
    start_idx = soc_config.charge_segments(i, 1);
    end_idx = soc_config.charge_segments(i, 2);
    if start_idx <= num_points && end_idx <= num_points
        SOC(start_idx:end_idx) = soc_config.values(i);
    end
end

% 为放电段分配SOC值
num_discharge_seg = min(size(soc_config.discharge_segments, 1), length(soc_config.values));
for i = 1:num_discharge_seg
    start_idx = soc_config.discharge_segments(i, 1);
    end_idx = soc_config.discharge_segments(i, 2);
    if start_idx <= num_points && end_idx <= num_points
        SOC(start_idx:end_idx) = soc_config.values(i);
    end
end
end

function plot_identification_results(data, results, config)
% ------------------- 图1: 输入数据预览 -------------------
figure('Position', [100, 100, 1200, 400]);
subplot(1, 2, 1);
plot(data.t, data.Current_all, 'LineWidth', 1.2);
title('四路输入电流'); ylabel('电流 (A)'); xlabel('时间 (s)');
legend('通道1', '通道2', '通道3', '通道4', 'Location', 'best');
grid on;

subplot(1, 2, 2);
plot(data.t, data.Voltage_all, 'LineWidth', 1.2);
title('四路输入电压'); ylabel('电压 (V)'); xlabel('时间 (s)');
legend('通道1', '通道2', '通道3', '通道4', 'Location', 'best');
grid on;

% ------------------- 图2: 各通道内阻辨识结果（独立子图） -------------------
figure('Position', [100, 100, 1200, 800]);
sgtitle('四路在线内阻辨识结果 (去偏均值 \pm 2\sigma)', 'FontSize', 16, 'FontWeight', 'bold');

idx0 = config.plot.start_idx;
tt = data.t(idx0:end);
C = lines(data.num_channels); % 获取颜色

for ch = 1:data.num_channels
    subplot(2, 2, ch);
    hold on;

    mu = results.R0_debias(idx0:end, ch) * 1000; % 去偏均值 (mΩ)
    sd = results.R0_std(idx0:end, ch) * 1000;    % 标准差 (mΩ)
    lcl = mu - 2 * sd; % Lower Confidence Limit
    ucl = mu + 2 * sd; % Upper Confidence Limit

    % 绘制误差带
    fill([tt; flipud(tt)], [lcl; flipud(ucl)], C(ch,:), ...
        'FaceAlpha', 0.18, 'EdgeColor', 'none', 'DisplayName', '95%置信区间');

    % 绘制均值曲线
    plot(tt, mu, 'LineWidth', 2, 'Color', C(ch,:), 'DisplayName', '去偏估计值');

    hold off;
    title(sprintf('通道 %d', ch));
    xlabel('时间 (s)');
    ylabel('内阻 R_0 (mΩ)');
    legend('Location', 'best');
    grid on;
    ylim('auto');
end

% ------------------- 图3: 所有参数追踪（可选） -------------------
figure('Position', [100, 100, 1200, 600]);
sgtitle('各通道参数 \theta 辨识轨迹 (原始值)', 'FontSize', 14);
param_labels = {'a_1 (V_{k-1})', 'a_2 (V_{k-2})', 'b_0 (OCV)', 'b_1 (-R_0)', 'b_2', 'b_3'};
for i = 1:6
    subplot(2,3,i); hold on;
    for ch = 1:data.num_channels
        plot(data.t(idx0:end), squeeze(results.all_params(i, idx0:end, ch)), 'LineWidth', 1.5, 'DisplayName', sprintf('Ch%d', ch));
    end
    hold off;
    grid on;
    title(param_labels{i});
    xlabel('时间 (s)');
    if i==1
        legend('Location', 'best');
    end
end
figure('Position', [100, 100, 1200, 600]);
tiledlayout(2, data.num_channels, "TileSpacing","compact","Padding","compact");

idx0 = config.plot.start_idx;
tt   = data.t(idx0:end);

for ch = 1:data.num_channels
    % cond(G)
    nexttile;
    plot(tt, results.condG(idx0:end, ch), 'LineWidth', 1.2);
    title(sprintf('cond(G), Ch%d', ch));
    xlabel('时间 (s)'); ylabel('条件数');
    grid on;
    ylim([0, max(results.condG(idx0:end, ch),[],'omitnan')*1.1 + eps]);

    % σ_e^2
    nexttile;
    plot(tt, results.sigmaE(idx0:end, ch), 'LineWidth', 1.2);
    title(sprintf('\\sigma_e^2, Ch%d', ch));
    xlabel('时间 (s)'); ylabel('\sigma_e^2');
    grid on;
    ylim([0, max(results.sigmaE(idx0:end, ch),[],'omitnan')*1.1 + eps]);
end
sgtitle('诊断图：信息矩阵条件数与创新方差轨迹', 'FontSize', 14, 'FontWeight', 'bold');
end

function save_results_to_excel(results, filePath)
% 将结果转换为mΩ
R0mOhm_debias = results.R0_debias * 1000;
stdR0mOhm = results.R0_std * 1000;

% 计算置信区间
LCL = R0mOhm_debias - 2 * stdR0mOhm;
UCL = R0mOhm_debias + 2 * stdR0mOhm;

% 创建Table
results_table = table((0:length(results.SOC)-1)', ...
    R0mOhm_debias(:,1), LCL(:,1), UCL(:,1), ...
    R0mOhm_debias(:,2), LCL(:,2), UCL(:,2), ...
    R0mOhm_debias(:,3), LCL(:,3), UCL(:,3), ...
    R0mOhm_debias(:,4), LCL(:,4), UCL(:,4), ...
    results.SOC, ...
    'VariableNames', {'Time_s', ...
    'R0_Ch1_debias_mOhm', 'R0_Ch1_LCL_mOhm', 'R0_Ch1_UCL_mOhm', ...
    'R0_Ch2_debias_mOhm', 'R0_Ch2_LCL_mOhm', 'R0_Ch2_UCL_mOhm', ...
    'R0_Ch3_debias_mOhm', 'R0_Ch3_LCL_mOhm', 'R0_Ch3_UCL_mOhm', ...
    'R0_Ch4_debias_mOhm', 'R0_Ch4_LCL_mOhm', 'R0_Ch4_UCL_mOhm', ...
    'SOC'});

% 写入文件
try
    writetable(results_table, filePath);
catch ME
    fprintf('警告: 结果保存失败！文件可能被占用。\n错误信息: %s\n', ME.message);
end
end

%% ============================================================================
%% 附录：原脚本中未使用的绘图工具函数 (可选)
%% 功能：用于对比不同数据集（如'1c50', '1c100'）的内阻-SOC曲线
%% ============================================================================
% ... (此处省略原有的附录函数体)