%% ============================================================================
%  四路电池欧姆内阻 R0 在线辨识（RLS，含 95% 误差带）
%  - 保持原始输入/回归结构不变
%  - 使用创新的指数加权方差与 RLS 的 P(4,4) 给出 R0 置信带
%  - 结果（含 CI）导出到 Excel
%% ============================================================================

clc; clear; close all;

%% ============================================================================
%% 四路数据读取部分（保持你的输入不变）
%% ============================================================================
path4 = "1c_new50_0902.xlsx";
data = readtable(path4, "VariableNamingRule", "preserve");

% 提取四路电流电压数据（保持你的通道映射不变）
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
num_points   = length(t);         % 数据长度
num_channels = 4;                 % 四路
fprintf('数据读取完成，数据长度: %d\n', num_points);

%% ============================================================================
%% 四路 R0 在线辨识参数初始化（简化版，保持你的初始化不变）
%% ============================================================================
% 定义四路不同的初始化参数 [开路电压, 欧姆内阻]
init_params = [
    3.333, 0.0006;   % 通道1
    3.334, 0.00062;  % 通道2
    3.333, 0.00062;  % 通道3
    3.333, 0.00062   % 通道4
];
fprintf('四路初始化参数设置完成:\n');
for ch = 1:num_channels
    fprintf('通道%d: 电压=%.3f V, 内阻=%.6f Ω\n', ch, init_params(ch,1), init_params(ch,2));
end

theta   = zeros(6, num_points, num_channels);       % 参数向量 [a1; a2; c; b0; b1; b2]
P       = repmat(1E0 * eye(6), [1, 1, num_channels]);% 协方差矩阵初始化
lambda  = 0.9999;                                    % 遗忘因子

% 记录量
R0_record = nan(num_points, num_channels);           % R0 估计（Ω）
a1_record = nan(num_points, num_channels);
a2_record = nan(num_points, num_channels);
a3_record = nan(num_points, num_channels);
a4_record = nan(num_points, num_channels);
a5_record = nan(num_points, num_channels);
a6_record = nan(num_points, num_channels);

%% ============================================================================
%% 误差带统计量的初始化（新增）
%% ============================================================================
z95 = 1.96;                                     % 95% 置信系数
P44_record      = nan(num_points, num_channels);% 记录 P(4,4)
sigma_eps2_EW   = zeros(1, num_channels);       % 创新方差 EWMA（每路单值在线更新）
sigma_eps2_hist = nan(num_points, num_channels);% 记录每时刻 EWMA 创新方差
R0_SE_record    = nan(num_points, num_channels); % R0 标准差(Ω)
R0_CI_low       = nan(num_points, num_channels); % 95%下界(Ω)
R0_CI_high      = nan(num_points, num_channels); % 95%上界(Ω)

%% ============================================================================
%% 主循环：四路纯 RLS 算法（保持你的模型结构/输入不变）
%% ============================================================================
fprintf('开始四路 R0 在线参数辨识（纯 RLS 版）...\n');

for k = 1:num_points
    % 对四路分别处理
    for ch = 1:num_channels
        
        Current = Current_all(:, ch);
        Voltage = Voltage_all(:, ch);
        
        if k > 3
            % 构建回归向量（保持不变）
            phi = [Voltage(k-1), Voltage(k-2), 1, Current(k), Current(k-1), Current(k-2)]';
            
            % 当前时刻的测量值
            y_k = Voltage(k);
            
            % 预测误差（创新）
            y_tidle = (y_k - theta(:, k-1, ch)' * phi);
            
            % 计算增益向量
            L_k = P(:, :, ch) * phi / (lambda + phi' * P(:, :, ch) * phi);
            
            % 更新协方差矩阵
            P(:, :, ch) = (P(:, :, ch) - L_k * phi' * P(:, :, ch)) / lambda;
            
            % 更新参数估计
            theta(:, k, ch) = theta(:, k-1, ch) + L_k * y_tidle;

            % —— 新增：创新方差的指数加权估计（与遗忘因子一致） ——
            sigma_eps2_EW(ch)     = lambda * sigma_eps2_EW(ch) + (1 - lambda) * (y_tidle)^2;
            sigma_eps2_hist(k,ch) = sigma_eps2_EW(ch);

        else
            % 使用不同通道的初始化参数（保持你的初始化不变）
            theta(:, k, ch) = [0; 0; init_params(ch,1); init_params(ch,2); 0; 0];
            % k<=3 时暂不更新 sigma_eps2_hist，保持 NaN
        end
        
        % 记录参数与 R0
        R0_record(k, ch) = -theta(4, k, ch);  % R0 = -b0
        a1_record(k, ch) =  theta(1, k, ch);
        a2_record(k, ch) =  theta(2, k, ch);
        a3_record(k, ch) =  theta(3, k, ch);
        a4_record(k, ch) =  theta(4, k, ch);
        a5_record(k, ch) =  theta(5, k, ch);
        a6_record(k, ch) =  theta(6, k, ch);

        % 记录 P(4,4) 并计算 R0 的标准差与 95% CI
        P44_record(k, ch) = P(4, 4, ch);
        if k > 3
            % 数值安全：非负截断
            sig2 = max(sigma_eps2_hist(k, ch), 0);
            P44  = max(P44_record(k, ch), 0);
            R0_SE_record(k, ch) = sqrt(sig2 * P44);  % SE[R0] = sqrt(sig2 * P(4,4))
            R0_CI_low(k, ch)  = R0_record(k, ch) - z95 * R0_SE_record(k, ch);
            R0_CI_high(k, ch) = R0_record(k, ch) + z95 * R0_SE_record(k, ch);
        end
    end
    
    % 进度显示
    if mod(k, 10000) == 0
        fprintf('处理进度: %d/%d (%.1f%%)\n', k, num_points, k/num_points*100);
    end
end

fprintf('四路 R0 在线参数辨识完成!\n');

%% ============================================================================
%% SOC 计算部分（保持你的实现不变）
%% ============================================================================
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
    end_idx   = charge_segments(i, 2);
    if start_idx <= num_points && end_idx <= num_points
        SOC(start_idx:end_idx) = soc_values(i);
    end
end
% 为放电段分配SOC值
for i = 1:min(size(discharge_segments, 1), num_segments)
    start_idx = discharge_segments(i, 1);
    end_idx   = discharge_segments(i, 2);
    if start_idx <= num_points && end_idx <= num_points
        SOC(start_idx:end_idx) = soc_values(i);
    end
end

%% ============================================================================
%% 结果显示和可视化（含误差带）
%% ============================================================================
% 显示最终结果
fprintf('\n=== 四路最终欧姆内阻估计（末样本） ===\n');
for ch = 1:num_channels
    fprintf('通道%d: %.6f Ω (%.2f mΩ), 95%% CI = [%.2f, %.2f] mΩ\n', ...
        ch, R0_record(end, ch), R0_record(end, ch)*1000, ...
        R0_CI_low(end, ch)*1000, R0_CI_high(end, ch)*1000);
end

% 图1：四路电流
figure('Position', [100, 100, 1200, 800]);
subplot(2,2,1);
plot(t, Current_all, 'LineWidth', 1.2);
ylabel('电流 (A)');
title('四路电流数据');
legend('通道1', '通道2', '通道3', '通道4', 'Location', 'best');
grid on;

% 图1：四路电压
subplot(2,2,2);
plot(t, Voltage_all, 'LineWidth', 1.2);
ylabel('电压 (V)');
title('四路电压数据');
legend('通道1', '通道2', '通道3', '通道4', 'Location', 'best');
grid on;

% 图1：四路 R0 曲线（与你原图风格一致，从第7点开始）
subplot(2,2,3:4);
plot(t(7:end), R0_record(7:end,:)*1000, 'LineWidth', 2);
ylabel('内阻 R_0 (mΩ)');
xlabel('时间 (s)');
title('四路在线辨识内阻对比');
legend('通道1', '通道2', '通道3', '通道4', 'Location', 'best');
grid on;

% 图2：六个参数随时间（与你原代码一致）
figure('Position', [120, 120, 1200, 600]); hold on;
plot(t(7:end), a1_record(7:end,:), 'LineWidth', 2);
plot(t(7:end), a2_record(7:end,:), 'LineWidth', 2);
plot(t(7:end), a3_record(7:end,:), 'LineWidth', 2);
plot(t(7:end), a4_record(7:end,:), 'LineWidth', 2);
plot(t(7:end), a5_record(7:end,:), 'LineWidth', 2);
plot(t(7:end), a6_record(7:end,:), 'LineWidth', 2);
legend('1', '2', '3', '4', '5', '6', 'Location', 'best');
title('六个回归参数随时间');
grid on;

% 图3：四路 R0 误差带（新增，每路一个子图）
figure('Position', [140, 140, 1200, 900]);
for ch = 1:num_channels
    subplot(2,2,ch); hold on; grid on;
    idx = (7:num_points)';               % 与上图一致的起始索引
    tplot = t(idx);

    R0_mOhm = 1000 * R0_record(idx, ch);
    L_mOhm  = 1000 * R0_CI_low(idx, ch);
    U_mOhm  = 1000 * R0_CI_high(idx, ch);

    % 若存在 NaN（极早期样本），剔除
    valid = ~isnan(L_mOhm) & ~isnan(U_mOhm) & ~isnan(R0_mOhm);
    tplot_v = tplot(valid);
    L_v = L_mOhm(valid);
    U_v = U_mOhm(valid);
    R0_v = R0_mOhm(valid);

    if ~isempty(tplot_v)
        % 阴影误差带
        xfill = [tplot_v; flipud(tplot_v)];
        yfill = [L_v;     flipud(U_v)];
        hpatch = fill(xfill, yfill, [0.8 0.85 1.0], 'LineStyle','none');
        set(hpatch,'FaceAlpha',0.35);

        % R0 估计曲线
        plot(tplot_v, R0_v, 'LineWidth', 2);
    end

    ylabel('R_0 (m\Omega)');
    xlabel('时间 (s)');
    title(sprintf('通道 %d：R_0 估计与 95%% 误差带', ch));
    legend('95% CI','\hat{R}_0','Location','best');
end

%% ============================================================================
%% 保存结果（包含误差带）
%% ============================================================================
results_table = table( ...
    t, ...
    R0_record(:,1)*1000, R0_record(:,2)*1000, R0_record(:,3)*1000, R0_record(:,4)*1000, ...
    (R0_CI_low(:,1))*1000,  (R0_CI_high(:,1))*1000, ...
    (R0_CI_low(:,2))*1000,  (R0_CI_high(:,2))*1000, ...
    (R0_CI_low(:,3))*1000,  (R0_CI_high(:,3))*1000, ...
    (R0_CI_low(:,4))*1000,  (R0_CI_high(:,4))*1000, ...
    SOC, ...
    'VariableNames', {'Time_s', ...
        'R0_Ch1_mOhm','R0_Ch2_mOhm','R0_Ch3_mOhm','R0_Ch4_mOhm', ...
        'R0_Ch1_CI_L_mOhm','R0_Ch1_CI_U_mOhm', ...
        'R0_Ch2_CI_L_mOhm','R0_Ch2_CI_U_mOhm', ...
        'R0_Ch3_CI_L_mOhm','R0_Ch3_CI_U_mOhm', ...
        'R0_Ch4_CI_L_mOhm','R0_Ch4_CI_U_mOhm', ...
        'SOC' } );

output_path = "四路内阻辨识结果_new.xlsx";  % 复用你原来的文件名
writetable(results_table, output_path);
fprintf('\n结果已保存到: %s\n', output_path);

%% ============================ 结束 ============================
