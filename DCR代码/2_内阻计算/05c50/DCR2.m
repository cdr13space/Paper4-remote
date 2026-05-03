%% =========================================================================
%  四路电池 ARX(2,2) 纯RLS + 在线计算 R0, R1, R2（最小改动整合版）
%  模型: V_k = a1 V_{k-1} + a2 V_{k-2} + b0 + b1 I_k + b2 I_{k-1} + b3 I_{k-2}
%  关系: alpha1,2 = (a1 ± sqrt(a1^2 + 4 a2))/2
%        R0 = b3 / a2,  S1 = -(b1 + R0), S2 = b2 - a1 R0
%        beta1 = (S2 - alpha1 S1)/(alpha2 - alpha1), beta2 = (alpha2 S1 - S2)/(alpha2 - alpha1)
%        R1 = beta1/(1 - alpha1),  R2 = beta2/(1 - alpha2)
%% =========================================================================

clc, clear, close all;

%% -------------------- 数据读取 --------------------
path4 = "05c_new.xlsx";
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

% 打包为矩阵
Current_all = [Current_1, Current_2, Current_3, Current_4];
Voltage_all = [Voltage_1, Voltage_2, Voltage_3, Voltage_4];

t = (0:length(Current_1)-1)';    % 时间向量
num_points = length(t);
num_channels = 4;
fprintf('数据读取完成，数据长度: %d\n', num_points);

%% -------------------- 初始化（纯RLS） --------------------
init_params = [
    3.336, 0.00056;  % 通道1 [OCV, R0]
    3.336, 0.00058;  % 通道2
    3.335, 0.00058;  % 通道3
    3.332, 0.00058   % 通道4
];

fprintf('四路初始化参数设置完成:\n');
for ch = 1:num_channels
    fprintf('通道%d: 电压=%.3f V, 内阻=%.6f Ω\n', ch, init_params(ch,1), init_params(ch,2));
end

theta   = zeros(6, num_points, num_channels);       % [a1; a2; b0; b1; b2; b3]
P       = repmat(1E0 * eye(6), [1, 1, num_channels]);
lambda  = 0.9999;

R0_record = zeros(num_points, num_channels);        % R0 = b3/a2
R1_record = NaN(num_points, num_channels);          % 新增：R1
R2_record = NaN(num_points, num_channels);          % 新增：R2

a1_record = zeros(num_points, num_channels);
a2_record = zeros(num_points, num_channels);
a3_record = zeros(num_points, num_channels);
a4_record = zeros(num_points, num_channels);
a5_record = zeros(num_points, num_channels);
a6_record = zeros(num_points, num_channels);

epsDen = 1e-12;                                     % 分母保护

%% -------------------- 主循环（纯RLS + R0/R1/R2） --------------------
fprintf('开始四路R0在线参数辨识（纯RLS版）并计算R1/R2...\n');

for k = 1:num_points
    for ch = 1:num_channels
        Current = Current_all(:, ch);
        Voltage = Voltage_all(:, ch);

        if k > 3
            % 回归向量与观测
            phi = [Voltage(k-1), Voltage(k-2), 1, Current(k), Current(k-1), Current(k-2)]';
            y_k = Voltage(k);

            % RLS
            y_tidle = (y_k - theta(:, k-1, ch)' * phi);
            L_k = P(:, :, ch) * phi / (lambda + phi' * P(:, :, ch) * phi);
            P(:, :, ch) = (P(:, :, ch) - L_k * phi' * P(:, :, ch)) / lambda;
            theta(:, k, ch) = theta(:, k-1, ch) + L_k * y_tidle;

        else
            % 初始三步
            theta(:, k, ch) = [0; 0; init_params(ch,1); -init_params(ch,2); 0; 0];
        end

        % ---- 记录 R0（严格推导：R0 = b3/a2 = theta(6)/theta(2)） ----
        a2k = theta(2, k, ch);
        b3k = theta(6, k, ch);
        if abs(a2k) > epsDen
            R0_record(k, ch) = b3k / a2k;
        else
            if k > 1
                R0_record(k, ch) = R0_record(k-1, ch);
            else
                R0_record(k, ch) = init_params(ch,2);
            end
        end

        % ---- 在线计算 R1, R2（充足点数后） ----
        if k > 3
            a1k = theta(1, k, ch);
            b1k = theta(4, k, ch);
            b2k = theta(5, k, ch);

            disc = a1k^2 + 4*a2k;      % 判别式
            if disc >= 0 && abs(a2k) > epsDen
                sqrtDisc = sqrt(disc);
                alpha1 = (a1k + sqrtDisc)/2;
                alpha2 = (a1k - sqrtDisc)/2;

                R0_here = R0_record(k, ch);  % 等价于 b3/a2

                % 方程组: beta1+beta2=S1, alpha2*beta1 + alpha1*beta2=S2
                S1 = -(b1k + R0_here);
                S2 = (b2k - a1k * R0_here);

                denom = (alpha2 - alpha1);
                if abs(denom) > epsDen && abs(1 - alpha1) > epsDen && abs(1 - alpha2) > epsDen
                    beta1 = (S2 - alpha1 * S1) / denom;
                    beta2 = (alpha2 * S1 - S2) / denom;

                    R1_record(k, ch) = beta1 / (1 - alpha1);
                    R2_record(k, ch) = beta2 / (1 - alpha2);
                else
                    if k > 1
                        R1_record(k, ch) = R1_record(k-1, ch);
                        R2_record(k, ch) = R2_record(k-1, ch);
                    end
                end
            else
                if k > 1
                    R1_record(k, ch) = R1_record(k-1, ch);
                    R2_record(k, ch) = R2_record(k-1, ch);
                end
            end
        else
            % 起步阶段保持 NaN/上一值
            if k > 1
                if isnan(R1_record(k-1,ch)), R1_record(k,ch)=NaN; else, R1_record(k,ch)=R1_record(k-1,ch); end
                if isnan(R2_record(k-1,ch)), R2_record(k,ch)=NaN; else, R2_record(k,ch)=R2_record(k-1,ch); end
            end
        end

        % θ 轨迹记录
        a1_record(k, ch) = theta(1, k, ch);
        a2_record(k, ch) = theta(2, k, ch);
        a3_record(k, ch) = theta(3, k, ch);
        a4_record(k, ch) = theta(4, k, ch);
        a5_record(k, ch) = theta(5, k, ch);
        a6_record(k, ch) = theta(6, k, ch);
    end

    % 进度显示
    if mod(k, 10000) == 0
        fprintf('处理进度: %d/%d (%.1f%%)\n', k, num_points, k/num_points*100);
    end
end

fprintf('四路R0在线参数辨识完成，并得到R1/R2轨迹！\n');

%% -------------------- SOC 标注 --------------------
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
    s = charge_segments(i, 1); e = charge_segments(i, 2);
    if s <= num_points && e <= num_points, SOC(s:e) = soc_values(i); end
end
for i = 1:min(size(discharge_segments, 1), num_segments)
    s = discharge_segments(i, 1); e = discharge_segments(i, 2);
    if s <= num_points && e <= num_points, SOC(s:e) = soc_values(i); end
end

%% -------------------- 结果打印 --------------------
fprintf('\n=== 四路最终内阻值（最后一个样本） ===\n');
for ch = 1:num_channels
    fprintf('Ch%d: R0=%.6f Ω (%.2f mΩ), R1=%s, R2=%s\n', ...
        ch, R0_record(end,ch), 1000*R0_record(end,ch), ...
        ternary_print(R1_record(end,ch)), ternary_print(R2_record(end,ch)));
end

%% -------------------- 可视化 --------------------
idx0 = 7;  % 与你原图一致，跳过前若干点

% 图1：输入数据
figure('Position', [100, 100, 1200, 800]);
subplot(2,2,1);
plot(t, Current_all, 'LineWidth', 1.2);
ylabel('电流 (A)'); title('四路电流数据'); legend('通道1','通道2','通道3','通道4','Location','best'); grid on;

subplot(2,2,2);
plot(t, Voltage_all, 'LineWidth', 1.2);
ylabel('电压 (V)'); title('四路电压数据'); legend('通道1','通道2','通道3','通道4','Location','best'); grid on;

% 图2：R0 对比（限制到 0~2 mΩ）
subplot(2,2,3:4);
plot(t(idx0:end), R0_record(idx0:end,:)*1000, 'LineWidth', 2);
ylabel('内阻 R_0 (mΩ)'); xlabel('时间 (s)');
title('四路在线辨识内阻对比'); legend('通道1','通道2','通道3','通道4','Location','best'); grid on;
ylim([0 2]);   % 按你的需求限制 2 mΩ 以内

% 图3：θ 轨迹（可选）
figure
hold on
plot(t(idx0:end), a1_record(idx0:end,:), 'LineWidth', 2);
plot(t(idx0:end), a2_record(idx0:end,:), 'LineWidth', 2);
plot(t(idx0:end), a3_record(idx0:end,:), 'LineWidth', 2);
plot(t(idx0:end), a4_record(idx0:end,:), 'LineWidth', 2);
plot(t(idx0:end), a5_record(idx0:end,:), 'LineWidth', 2);
plot(t(idx0:end), a6_record(idx0:end,:), 'LineWidth', 2);
legend('a1','a2','b0','b1','b2','b3','Location', 'best');
title('\theta 参数轨迹'); grid on;

% 图4：R1 / R2（单位 mΩ）
figure('Position', [100, 100, 1200, 500]);
subplot(2,1,1);
plot(t(idx0:end), R1_record(idx0:end,:)*1000, 'LineWidth', 1.8);
grid on; ylabel('R_1 (mΩ)'); title('四路 R_1 在线估计'); legend('通道1','通道2','通道3','通道4','Location','best');

subplot(2,1,2);
plot(t(idx0:end), R2_record(idx0:end,:)*1000, 'LineWidth', 1.8);
grid on; ylabel('R_2 (mΩ)'); xlabel('时间 (s)'); title('四路 R_2 在线估计'); legend('通道1','通道2','通道3','通道4','Location','best');

%% -------------------- 导出 Excel --------------------
results_table = table( ...
    t, ...
    R0_record(:,1)*1000, R0_record(:,2)*1000, R0_record(:,3)*1000, R0_record(:,4)*1000, ...
    R1_record(:,1)*1000, R1_record(:,2)*1000, R1_record(:,3)*1000, R1_record(:,4)*1000, ...
    R2_record(:,1)*1000, R2_record(:,2)*1000, R2_record(:,3)*1000, R2_record(:,4)*1000, ...
    SOC, ...
    'VariableNames', {'Time_s', ...
    'R0_Ch1_mOhm','R0_Ch2_mOhm','R0_Ch3_mOhm','R0_Ch4_mOhm', ...
    'R1_Ch1_mOhm','R1_Ch2_mOhm','R1_Ch3_mOhm','R1_Ch4_mOhm', ...
    'R2_Ch1_mOhm','R2_Ch2_mOhm','R2_Ch3_mOhm','R2_Ch4_mOhm', ...
    'SOC'} );

output_path = "四路内阻辨识结果_with_R1R2.xlsx";
writetable(results_table, output_path);
fprintf('\n结果已保存到: %s\n', output_path);

%% -------------------- 小工具函数 --------------------
function s = ternary_print(x)
    if isnan(x)
        s = 'NaN';
    else
        s = sprintf('%.6f Ω (%.2f mΩ)', x, 1000*x);
    end
end
