%% ============================================================================
clc, clear, close all;

%% 四路数据读取部分
path4 = "../1c_new50_0902.xlsx";
data = readtable(path4, "VariableNamingRule", "preserve");

% 提取四路电流电压数据
Current_1 = data.("电流2");
Voltage_1 = data.("电压1");
% Current_2 = data.("电流2");
% Voltage_2 = data.("电压2");
% Current_3 = data.("电流3");
% Voltage_3 = data.("电压3");
% Current_4 = data.("电流4");
% Voltage_4 = data.("电压4");

% 打包为矩阵便于处理
% Current_all = [Current_1, Current_2, Current_3, Current_4];
% Voltage_all = [Voltage_1, Voltage_2, Voltage_3, Voltage_4];
Current_all = [Current_1];
Voltage_all = [Voltage_1];
t = (0:length(Current_1)-1)';    % 时间向量
num_points = length(t);          % 数据长度
num_channels = 1;                % 单路
fprintf('数据读取完成，数据长度: %d\n', num_points);



%% ============================================================================
%% 四路R0在线辨识参数初始化（简化版）
%% ============================================================================
% 定义四路不同的初始化参数 [开路电压, 欧姆内阻]
init_params = [
    3.333, 0.0006;  % 通道1
    3.334, 0.00062;  % 通道2
    3.333, 0.00062;  % 通道3
    3.333, 0.00062   % 通道4
    ];
fprintf('四路初始化参数设置完成:\n');
for ch = 1:num_channels
    fprintf('通道%d: 电压=%.3f V, 内阻=%.6f Ω\n', ch, init_params(ch,1), init_params(ch,2));
end

theta = zeros(6, num_points);    % 参数向量 [6x点数]
P = repmat(1E0 * eye(6), [1, 1]); % 协方差矩阵初始化 [6x6]
%P = repmat(1E0 * diag([1, 1, 1]), [1, 1);
lambda = 0.9999;                                 % 遗忘因子
R0_record = [0];   % 四路内阻记录


%% ============================================================================
%% 主循环：四路纯RLS算法
%% ============================================================================
fprintf('开始四路R0在线参数辨识（纯RLS版）...\n');

for k = 1:num_points

    % 对四路分别处理
    for ch = 1

        Current = Current_all(:);
        Voltage = Voltage_all(:);

        if k > 3
            % 构建回归向量
            phi = [Voltage(k-1), Voltage(k-2), 1,Current(k), Current(k-1), Current(k-2)]';

            % 当前时刻的测量值
            y_k = Voltage(k);

            % 预测误差
            y_tidle = (y_k - theta(:, k-1)' * phi);

            % 计算增益向量
            L_k = P* phi / (lambda + phi' * P * phi);

            % 更新协方差矩阵
            P = (P - L_k * phi' * P) / lambda;

            % 更新参数估计
            theta(:, k) = theta(:, k-1) + L_k * y_tidle;

        else

            % 使用不同通道的初始化参数
            theta(:, k, ch) = [0; 0; init_params(1); init_params(2); 0; 0];
        end

        % 记录内阻值
        R0_record(k, ch) = -theta(4, k);
        a1_record(k, ch) = theta(1, k);
        a2_record(k, ch) = theta(2, k);
        a3_record(k, ch) = theta(3, k);
        a4_record(k, ch) = theta(4, k);
        a5_record(k, ch) = theta(5, k);
        a6_record(k, ch) = theta(6, k);
    end

    % 进度显示
    if mod(k, 10000) == 0
        fprintf('处理进度: %d/%d (%.1f%%)\n', k, num_points, k/num_points*100);
    end
end

fprintf('四路R0在线参数辨识完成!\n');

%% ============================================================================
%% SOC计算部分
%% ============================================================================
% 定义充放电段索引（根据Python脚本获取的结果，将0-based索引转换为1-based）

% 充电段索引 (Python索引+1转换为MATLAB索引)
charge_segments = [64,73; 2739,2749; 5415,5423; 8090,8099; 10765,10774;
    13441,13450; 16116,16125; 18791,18800; 21466,21475; 24142,24151;
    26817,26826; 29492,29501; 32168,32177; 34843,34852; 37519,37527;
    40194,40203] + 1;

% 放电段索引 (Python索引+1转换为MATLAB索引)
discharge_segments = [13,22; 2688,2698; 5364,5373; 8039,8048; 10715,10724;
    13390,13399; 16065,16074; 18740,18750; 21416,21425; 24091,24100;
    26766,26775; 29442,29451; 32117,32127; 34792,34801; 37468,37477;
    40143,40152] + 1;

% 初始化SOC数组，使用NaN表示非充放电段
SOC = NaN(num_points, 1);

% 定义SOC值序列（从0.95递减到0.2，步长0.05）
soc_values = 0.95:-0.05:0.20;

% 为充电段和放电段分配SOC值
num_segments = min(size(charge_segments, 1), length(soc_values));

% 为充电段分配SOC值
for i = 1:min(size(charge_segments, 1), num_segments)
    start_idx = charge_segments(i, 1);
    end_idx = charge_segments(i, 2);
    if start_idx <= num_points && end_idx <= num_points
        SOC(start_idx:end_idx) = soc_values(i);
    end
end
% 为放电段分配SOC值
for i = 1:min(size(discharge_segments, 1), num_segments)
    start_idx = discharge_segments(i, 1);
    end_idx = discharge_segments(i, 2);
    if start_idx <= num_points && end_idx <= num_points
        SOC(start_idx:end_idx) = soc_values(i);
    end
end

%% ============================================================================
%% 结果显示和可视化
%% ============================================================================

% 显示最终结果
fprintf('\n=== 四路最终内阻值 ===\n');
for ch = 1:num_channels
    fprintf('通道%d: %.4f Ω (%.2f mΩ)\n', ch, R0_record(end, ch), R0_record(end, ch)*1000);
end

% 绘制结果
figure('Position', [100, 100, 1200, 800]);
plot(t, Voltage_all, 'LineWidth', 1.2);
ylabel('电压 (V)');
title('四路电压数据');
legend('通道1', '通道2', '通道3', '通道4', 'Location', 'best');
grid on;

figure('Position', [100, 100, 1200, 800]);
%plot(t, R0_record*1000, 'LineWidth', 2);
plot(t(7:end), R0_record(7:end)*1000, 'LineWidth', 2);
ylabel('内阻 R_0 (mΩ)');
xlabel('时间 (s)');
ylim([0 0.8])
title('四路在线辨识内阻对比');
legend('通道1', '通道2', '通道3', '通道4', 'Location', 'best');
grid on;

figure
hold on
plot(t(7:end), a1_record(7:end,:), 'LineWidth', 2);
plot(t(7:end), a2_record(7:end,:), 'LineWidth', 2);
plot(t(7:end), a3_record(7:end,:), 'LineWidth', 2);
plot(t(7:end), a4_record(7:end,:), 'LineWidth', 2);
plot(t(7:end), a5_record(7:end,:), 'LineWidth', 2);
plot(t(7:end), a6_record(7:end,:), 'LineWidth', 2);
legend('1', '2', '3', '4', '5','6','Location', 'best');

%% ========================================================================
%% 纯RLS算法（带噪声电压版本）— 与原始结果做对比
%% ========================================================================
fprintf('开始四路R0在线参数辨识（带5mV测量噪声的电压）...\n');

rng(42, 'twister');            % 固定随机种子，保证可复现
noise_std = [0.005,0.01,0.02];             % 5 mV 的标准差（单位：V）
% 你的原始 R0 绘图
figure
plot(t(7:end), R0_record(7:end)*1000, 'LineWidth', 2);  % 原始
hold on;
for noise_idx = 1:length(noise_std)
    Voltage_all_noisy = Voltage_all + noise_std(noise_idx) * randn(size(Voltage_all));
    theta_noisy = zeros(6, num_points);
    P_noisy     = repmat(1E0 * eye(6), [1, 1]);
    R0_record_noisy = [0];


    for k = 1:num_points
        for ch = 1:1
            Current = Current_all(:);
            Voltage = Voltage_all_noisy(:);

            if k > 3
                phi = [Voltage(k-1), Voltage(k-2), 1, Current(k), Current(k-1), Current(k-2)]';
                y_k = Voltage(k);
                y_tidle = (y_k - theta_noisy(:, k-1, ch)' * phi);

                L_k = P_noisy * phi / (lambda + phi' * P_noisy * phi);
                P_noisy = (P_noisy- L_k * phi' * P_noisy / lambda);
                theta_noisy(:, k) = theta_noisy(:, k-1) + L_k * y_tidle;
            else
                theta_noisy(:, k) = [0; 0; init_params(1); init_params(2); 0; 0];
            end

            R0_record_noisy(k) = -theta_noisy(4, k);
            a1_record_noisy(k) =  theta_noisy(1, k);
            a2_record_noisy(k) =  theta_noisy(2, k);
            a3_record_noisy(k) =  theta_noisy(3, k);
            a4_record_noisy(k) =  theta_noisy(4, k);
            a5_record_noisy(k) =  theta_noisy(5, k);
            a6_record_noisy(k) =  theta_noisy(6, k);
        end

        if mod(k, 10000) == 0
            fprintf('（带噪）处理进度: %d/%d (%.1f%%)\n', k, num_points, k/num_points*100);
        end
    end

    fprintf('\n=== 四路最终内阻值（带噪声） ===\n');

    fprintf('通道%d: %.4f Ω (%.2f mΩ)\n', ch, R0_record_noisy(end), R0_record_noisy(end)*1000);


    % 终值相对偏差（带噪 vs 原始）
    fprintf('\n=== 终值相对偏差（带噪 vs 原始） ===\n');

    rel_err = (R0_record_noisy(end) - R0_record(end)) / R0_record(end) * 100;
    fprintf('通道%d: %+6.3f %%\n', ch, rel_err);

    plot(t(7:end), R0_record_noisy(7:end)*1000, '--', 'LineWidth', 1.6); % 带噪

    ylabel('内阻 R_0 (mΩ)');
    xlabel('时间 (s)');
    ylim([0 0.8])
end
hold off
leg1 = arrayfun(@(c) sprintf('通道%d-原始', c), 1:num_channels, 'UniformOutput', false);
leg2 = arrayfun(@(c) sprintf('通道%d-带噪5mV', c), 1:num_channels, 'UniformOutput', false);
leg3 = arrayfun(@(c) sprintf('通道%d-带噪10mV', c), 1:num_channels, 'UniformOutput', false);
leg4 = arrayfun(@(c) sprintf('通道%d-带噪20mV', c), 1:num_channels, 'UniformOutput', false);
legend([leg1, leg2, leg3, leg4], 'Location', 'best');
grid on;