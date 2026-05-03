%% ============================================================================
clc, clear, close all;

%% 四路数据读取部分
path4 = "1c_new_0902.xlsx";
data = readtable(path4, "VariableNamingRule", "preserve");

% 提取四路电流电压数据
Current_1 = data.("电流2");
Voltage_1 = data.("电压1");
Current_2 = data.("电流2"); 
Voltage_2 = data.("电压2");
Current_3 = data.("电流3");
Voltage_3 = data.("电压3");
Current_4 = data.("电流4");
Voltage_4 = data.("电压4");


% 打包为矩阵便于处理
Current_all = [Current_1, Current_2, Current_3, Current_4];
Voltage_all = [Voltage_1, Voltage_2, Voltage_3, Voltage_4];

t = (0:length(Current_1)-1)';    % 时间向量
num_points = length(t);          % 数据长度
num_channels = 4;                % 四路
fprintf('数据读取完成，数据长度: %d\n', num_points);



%% ============================================================================
%% 四路R0在线辨识参数初始化（简化版）
%% ============================================================================
% 定义四路不同的初始化参数 [开路电压, 欧姆内阻]
init_params = [
    3.335, 0.00056;  % 通道1
    3.335, 0.00057;  % 通道2
    3.334, 0.00057;  % 通道3
    3.331, 0.00057   % 通道4
];
fprintf('四路初始化参数设置完成:\n');
for ch = 1:num_channels
    fprintf('通道%d: 电压=%.3f V, 内阻=%.6f Ω\n', ch, init_params(ch,1), init_params(ch,2));
end

theta = zeros(6, num_points, num_channels);    % 参数向量 [6x点数x4路]
P = repmat(1E6 * eye(6), [1, 1, num_channels]); % 协方差矩阵初始化 [6x6x4路]
%P = repmat(1E0 * diag([1, 1, 1]), [1, 1, num_channels]);
lambda = 0.9999;                                 % 遗忘因子
R0_record = zeros(num_points, num_channels);   % 四路内阻记录


%% ============================================================================
%% 主循环：四路纯RLS算法
%% ============================================================================
fprintf('开始四路R0在线参数辨识（纯RLS版）...\n');

for k = 1:num_points

    % 对四路分别处理
    for ch = 1:num_channels

        Current = Current_all(:, ch);
        Voltage = Voltage_all(:, ch);

        if k > 3
            % 构建回归向量
            phi = [Voltage(k-1), Voltage(k-2), 1, Current(k), Current(k-1), Current(k-2)]';

            % 当前时刻的测量值
            y_k = Voltage(k);

            % 预测误差
            y_tidle = (y_k - theta(:, k-1, ch)' * phi);

            % 计算增益向量
            L_k = P(:, :, ch) * phi / (lambda + phi' * P(:, :, ch) * phi);

            % 更新协方差矩阵
            P(:, :, ch) = (P(:, :, ch) - L_k * phi' * P(:, :, ch)) / lambda;

            % 更新参数估计
            theta(:, k, ch) = theta(:, k-1, ch) + L_k * y_tidle;

        else

            % 使用不同通道的初始化参数
            theta(:, k, ch) = [0; 0; init_params(ch,1); init_params(ch,2); 0; 0];
        end

        % 记录内阻值
        R0_record(k, ch) = -theta(4, k, ch);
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
charge_segments = [64,73; 2740,2749; 5415,5424; 8090,8099; 10766,10775; 
    13441,13450; 16117,16126; 18792,18801; 21467,21477; 24143,24152; 
    26818,26827; 29494,29503; 32169,32178; 34844,34853; 37520,37529; 
    40195,40204] + 1;

% 放电段索引 (Python索引+1转换为MATLAB索引)  
discharge_segments = [13,22; 2689,2698; 5364,5373; 8040,8049; 10715,10724; 
    13391,13399; 16066,16075; 18741,18750; 21417,21426; 24092,24101; 
    26767,26777; 29443,29452; 32118,32127; 34794,34803; 37469,37478; 
    40144,40154] + 1;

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

% 子图1: 四路电流
subplot(2,2,1);
plot(t, Current_all, 'LineWidth', 1.2);
ylabel('电流 (A)');
title('四路电流数据');
legend('通道1', '通道2', '通道3', '通道4', 'Location', 'best');
grid on;

% 子图2: 四路电压
subplot(2,2,2);
plot(t, Voltage_all, 'LineWidth', 1.2);
ylabel('电压 (V)');
title('四路电压数据');
legend('通道1', '通道2', '通道3', '通道4', 'Location', 'best');
grid on;

% 子图3: 四路内阻对比
subplot(2,2,3:4);
%plot(t, R0_record*1000, 'LineWidth', 2);
plot(t(7:end), R0_record(7:end,:)*1000, 'LineWidth', 2);
ylabel('内阻 R_0 (mΩ)');
xlabel('时间 (s)');
title('四路在线辨识内阻对比');
legend('通道1', '通道2', '通道3', '通道4', 'Location', 'best');
grid on;

% 保存结果
% 保存结果（包含SOC列）
results_table = table(t, R0_record(:,1)*1000, R0_record(:,2)*1000, ...
                     R0_record(:,3)*1000, R0_record(:,4)*1000, SOC, ...
                     'VariableNames', {'Time_s', 'R0_Ch1_mOhm', 'R0_Ch2_mOhm', ...
                     'R0_Ch3_mOhm', 'R0_Ch4_mOhm', 'SOC'});

output_path = "四路内阻辨识结果_new.xlsx";
writetable(results_table, output_path);
fprintf('\n结果已保存到: %s\n', output_path);


