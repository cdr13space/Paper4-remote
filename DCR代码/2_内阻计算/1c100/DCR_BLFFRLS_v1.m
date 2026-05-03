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
%% ============================================================================
%% 主循环
%% ============================================================================
fprintf('开始R0在线参数辨识（BLRLS版）...\n');
%% ================= 分块 RLS 版（追加，不改上面任何代码） =================
% 块定义：phiV = [V_{k-1}, V_{k-2}]^T, phi1 = 1, phiI = [I_k, I_{k-1}, I_{k-2}]^T
% 协方差块：PV(2x2), P1b(1x1), PI(3x3) —— 块内保留全矩阵，块间截断

theta = zeros(6, num_points);
R0_record = zeros(num_points, 1);

% 按你原来标量规模设置各块初值
PV = diag([100, 100]);    % 对应 [V_{k-1}, V_{k-2}]
P1b = 1000;               % 对应常数 1
PI = diag([10, 10, 10]);     % 对应 [I_k, I_{k-1}, I_{k-2}]

% 分块遗忘因子及自适应参数
lambdaV = 0.999*ones(num_points,1);
lambda1b = 1*ones(num_points,1);
lambdaI = 0.995*ones(num_points,1);
zetaV = 10; zeta1 = 10; zetaI = 10;


for index = 1:length(Voltage_chosen)
    Current = Current_chosen(:);
    Voltage = Voltage_chosen(:);

    if index >= 3
        % 回归分块
        phiV = [Voltage(index-1); Voltage(index-2)];
        phi1 = 1;
        phiI = [Current(index); Current(index-1); Current(index-2)];

        % 当前测量与残差（对分块theta）
        y_k = Voltage(index);
        e = y_k - theta(:, index-1).' * [phiV; phi1; phiI];

        % —— 分块自适应遗忘：lambda_b = zeta_b / (zeta_b + phi_b' * P_b * phi_b) ——
        sV = phiV' * PV * phiV;
        s1 = (phi1^2) * P1b;
        sI = phiI' * PI * phiI;

        lambdaV(index)  = zetaV/(zetaV + sV);
        lambda1b(index) = zeta1/(zeta1 + s1);
        lambdaI(index)  = zetaI/(zetaI + sI);

        % 遗忘后协方差
        PVm = PV / lambdaV(index);
        P1m = P1b / lambda1b(index);
        PIm = PI / lambdaI(index);

        % 公共分母（块和）
        denom = 1 + phiV'*PVm*phiV + (phi1^2)*P1m + phiI'*PIm*phiI;

        % 分块增益
        KV = (PVm * phiV) / denom;   % 2x1
        K1 = (P1m * phi1) / denom;   % 1x1
        KI = (PIm * phiI) / denom;   % 3x1

        % 参数更新（按块写回到6维）
        theta(1:2, index) = theta(1:2, index-1) + KV * e;
        theta(3,   index) = theta(3,   index-1) + K1 * e;
        theta(4:6, index) = theta(4:6, index-1) + KI * e;

        % 协方差更新（块内全矩阵，块间截断）
        PV = PVm - (PVm * (phiV' * PVm *phiV)) / denom;
        P1b = P1m - (P1m * (phi1^2) * P1m) / denom;          % 标量
        PI = PIm - (PIm * (phiI' * PIm * phiI)) / denom;

    else
        % 与你原始初始化保持一致
        theta(:, index) = [0; 0; init_params(1); init_params(2); 0; 0];
    end

    % 记录内阻
    R0_record(index) = -theta(4, index);

    if mod(index, 10000) == 0
        fprintf('分块处理进度: %d/%d (%.1f%%)\n', index, num_points, index/num_points*100);
    end
end

% 可选：对比分块估计
figure;
plot(t(7:end), R0_record(7:end)*1000, '-.', 'LineWidth', 1.2);
grid on;
ylabel('内阻 R_0 (mΩ)'); xlabel('时间 (s)');
title('在线辨识内阻（分块RLS：V | 1 | I）'); ylim([0 1]);

% 保存分块结果
save('BLFFRLS-R0.mat', ...
     'R0_record');
fprintf('已保存分块结果：MAFFRLS-R0-block.mat\n');
