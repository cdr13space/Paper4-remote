%% 用全分解遗忘因子递推最小二乘算法
%
clc,clear,close all;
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
% 选择通道
Current_chosen = [Current_1];
Voltage_chosen = [Voltage_1];
t = (0:length(Current_1)-1)';    % 时间向量
num_points = length(t);          % 数据长度
fprintf('数据读取完成，数据长度: %d\n', num_points);

%% ============================================================================
%% 四路R0在线辨识参数初始化
%% ============================================================================
% 定义[开路电压, 欧姆内阻]
init_params = [0, 0];
fprintf('初始化参数设置完成:\n');
theta = zeros(6, num_points);    % 参数向量 [6x点数]
P = 1E6 * eye(6); % 协方差矩阵初始化 [6x6x4路]
lambda = 0.9999;                                 % 遗忘因子
R0_record = zeros(num_points, 1);   % 内阻记录
%% ============================================================================
%% 主循环：四路纯RLS算法
%% ============================================================================
fprintf('开始四路R0在线参数辨识（纯RLS版）...\n');
for index = 1:length(Voltage_chosen)
    Current = Current_chosen(:);
    Voltage = Voltage_chosen(:);
    if index > 3
        % 构建回归向量
        phi = [Voltage(index-1), Voltage(index-2), 1, Current(index), Current(index-1), Current(index-2)]';
        % 当前时刻的测量值
        y_k = Voltage(index);
        % 预测误差
        y_tidle = (y_k - theta(:, index-1)' * phi);
        % 计算增益向量
        L_k = P * phi / (lambda + phi' * P * phi);
        % 更新协方差矩阵
        P = (P - L_k * phi' * P) / lambda;
        % 更新参数估计
        theta(:, index) = theta(:, index-1) + L_k * y_tidle;
    else
        % 使用不同通道的初始化参数
        theta(:, index) = [0; 0; init_params(1); init_params(2); 0; 0];
    end
    % 记录内阻值
    R0_record(index) = -theta(4, index);

    % 进度显示
    if mod(index, 10000) == 0
        fprintf('处理进度: %d/%d (%.1f%%)\n', index, num_points, index/num_points*100);
    end
end
fprintf('四路R0在线参数辨识完成!\n');


%% ============================================================================
%% 结果显示和可视化
%% ============================================================================
% 绘制结果

figure
% 绘制原始数据（虚线，半透明）
plot(t(7:end), R0_record(7:end)*1000, ':', 'LineWidth', 1.2);


hold off;
ylabel('内阻 R_0 (mΩ)');
xlabel('时间 (s)');
title('在线辨识内阻');

grid on;
ylim([0 1])


save('FFRLS-R0.mat','R0_record');
fprintf('已保存结果\n');