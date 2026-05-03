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
P = 1E6 * eye(6); % 协方差矩阵初始化 [6x6]
lambda = 0.9999;  % 遗忘因子
lambda1(1:2) = 0.999;
lambda2(1:2) = 0.999;
lambda3(1:2) = 1;
lambda4(1:2) = 0.995;
lambda5(1:2) = 0.995;
lambda6(1:2) = 0.995;
% 初始协方差（只改数值，不改结构/算法）
P1(1:2) = 100;   % V_{k-1}
P2(1:2) = 100;   % V_{k-2}
P3(1:2) = 1000;      % 常数项 1
P4(1:2) = 10; % I_k
P5(1:2) = 10; % I_{k-1}
P6(1:2) = 10; % I_{k-2}
% 自适应参数
R0_record = zeros(num_points, 1);   % 内阻记录
eta = [10, 10, 10, 10, 10, 10];
for index = 1:length(Voltage_chosen)
    Current = Current_chosen(:);
    Voltage = Voltage_chosen(:);
    if index >= 3
        % 构建回归向量
        phi = [Voltage(index-1), Voltage(index-2), 1, Current(index), Current(index-1), Current(index-2)]';
        % 当前时刻的测量值
        y_k = Voltage(index);
        % 预测误差
        y_tidle = (y_k - theta(:, index-1)' * phi);

        % 分解式遗忘因子递推表达式
        lambda1(index) = eta(1)/(eta(1) + (phi(1)^2*P1(index-1)));
        lambda2(index) = eta(2)/(eta(2) + (phi(2)^2*P2(index-1)));
        lambda3(index) = eta(3)/(eta(3) + (phi(3)^2*P3(index-1)));
        lambda4(index) = eta(4)/(eta(4) + (phi(4)^2*P4(index-1)));
        lambda5(index) = eta(5)/(eta(5) + (phi(5)^2*P5(index-1)));
        lambda6(index) = eta(6)/(eta(6) + (phi(6)^2*P6(index-1)));

        L1 = P1(index-1)*phi(1)/(lambda1(index)+phi(1)^2*P1(index-1));
        L2 = P2(index-1)*phi(2)/(lambda2(index)+phi(2)^2*P2(index-1));
        L3 = P3(index-1)*phi(3)/(lambda3(index)+phi(3)^2*P3(index-1));
        L4 = P4(index-1)*phi(4)/(lambda4(index)+phi(4)^2*P4(index-1));
        L5 = P5(index-1)*phi(5)/(lambda5(index)+phi(5)^2*P5(index-1));
        L6 = P6(index-1)*phi(6)/(lambda6(index)+phi(6)^2*P6(index-1));

        sum1 = P1(index-1)*phi(1)^2/lambda1(index)+P2(index-1)*phi(2)^2/lambda2(index)+P3(index-1)*phi(3)^2/lambda3(index)...
            +P4(index-1)*phi(4)^2/lambda4(index)+P5(index-1)*phi(5)^2/lambda5(index)+P6(index-1)*phi(6)^2/lambda6(index);
        % 更新增益
        L_k = (1/(1+sum1)).*[P1(index-1)*phi(1)/lambda1(index);...
            P2(index-1)*phi(2)/lambda2(index);
            P3(index-1)*phi(3)/lambda3(index);
            P4(index-1)*phi(4)/lambda4(index);
            P5(index-1)*phi(5)/lambda5(index);
            P6(index-1)*phi(6)/lambda6(index)];

        P1(index) = P1(index-1)*(1-L1*phi(1))/lambda1(index);
        P2(index) = P2(index-1)*(1-L2*phi(2))/lambda2(index);
        P3(index) = P3(index-1)*(1-L3*phi(3))/lambda3(index);
        P4(index) = P4(index-1)*(1-L4*phi(4))/lambda4(index);
        P5(index) = P5(index-1)*(1-L5*phi(5))/lambda5(index);
        P6(index) = P6(index-1)*(1-L6*phi(6))/lambda6(index);

        theta(:,index) = theta(:,index-1) + L_k * y_tidle;

    else
        theta(:, index) = [0; 0; init_params(1); init_params(2); 0; 0];
    end
    % 记录内阻值
    R0_record(index) = -theta(4, index);
    % 进度显示
    if mod(index, 10000) == 0
        fprintf('处理进度: %d/%d (%.1f%%)\n', index, num_points, index/num_points*100);
    end
end
figure
% 绘制原始数据（虚线，半透明）
plot(t(7:end), R0_record(7:end)*1000, ':', 'LineWidth', 1.2);
hold off;
ylabel('内阻 R_0 (mΩ)');
xlabel('时间 (s)');
title('在线辨识内阻对比');
grid on;
ylim([0 1])
hold off

figure
hold on
plot(lambda1,"DisplayName",'\lambda_1');
plot(lambda2,"DisplayName",'\lambda_2');
plot(lambda3,"DisplayName",'\lambda_3');
plot(lambda4,"DisplayName",'\lambda_4');
plot(lambda5,"DisplayName",'\lambda_5');
plot(lambda6,"DisplayName",'\lambda_6');
legend
ylim([0.99 1])
save('MAFFRLS-R0.mat','R0_record');
fprintf('已保存结果\n');