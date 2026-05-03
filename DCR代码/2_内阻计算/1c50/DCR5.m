%% ============================================================================
clc, clear, close all;
%% 四路数据读取部分

path4 = "1c_new50_0902.xlsx";

%% [修复] 在读取前检查输入文件是否存在
if ~isfile(path4)
    fprintf('错误: 输入数据文件 "%s" 不存在。\n', path4);
    fprintf('请确保文件在当前工作目录中，然后重试。\n');
    return; % 终止脚本
end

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
    3.333, 0.0006;   % 通道1
    3.334, 0.00062;  % 通道2
    3.333, 0.00062;  % 通道3
    3.333, 0.00062   % 通道4
];
fprintf('四路初始化参数设置完成:\n');
for ch = 1:num_channels
    fprintf('通道%d: 电压=%.3f V, 内阻=%.6f Ω\n', ch, init_params(ch,1), init_params(ch,2));
end
theta = zeros(6, num_points, num_channels);       % 参数向量 [6x点数x4路]
P = repmat(1E0 * eye(6), [1, 1, num_channels]);   % 协方差矩阵初始化 [6x6x4路]
lambda = 0.9999;                                  % 遗忘因子
R0_record = zeros(num_points, num_channels);      % 四路内阻记录
% 解析误差带：在线需要记录的量
beta_EWMA = 0.02;                                 % 残差方差EWMA系数
sigma2_EWMA = 1e-6 * ones(num_channels,1);        % 每路EWMA初值
SE_record = nan(num_points, num_channels);        % 解析SE_k = sqrt(sigma2_EWMA * P44)
P44_record = nan(num_points, num_channels);       % P(4,4)记录
res_record = nan(num_points, num_channels);       % 残差记录（可选）
%（可视化记录）六个参数轨迹
a1_record = zeros(num_points, num_channels);
a2_record = zeros(num_points, num_channels);
a3_record = zeros(num_points, num_channels);
a4_record = zeros(num_points, num_channels);
a5_record = zeros(num_points, num_channels);
a6_record = zeros(num_points, num_channels);
%% ============================================================================
%% 主循环：四路纯RLS算法（加入在线解析误差SE）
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
            % ========= 新增：在线解析SE（EWMA残差方差 × P44） =========
            sigma2_EWMA(ch) = (1 - beta_EWMA) * sigma2_EWMA(ch) + beta_EWMA * (y_tidle^2);
            P44_record(k, ch) = P(4,4,ch);
            SE_record(k, ch)  = sqrt(max(sigma2_EWMA(ch), eps) * max(P44_record(k, ch), eps));
            res_record(k, ch) = y_tidle;
        else
            % 使用不同通道的初始化参数
            theta(:, k, ch) = [0; 0; init_params(ch,1); init_params(ch,2); 0; 0];
            % 初始化解析SE记录
            P44_record(k, ch) = P(4,4,ch);
            SE_record(k, ch)  = sqrt(max(sigma2_EWMA(ch), eps) * max(P44_record(k, ch), eps));
            res_record(k, ch) = NaN;
        end
        % 记录内阻值与参数
        R0_record(k, ch) = -theta(4, k, ch);
        a1_record(k, ch) =  theta(1, k, ch);
        a2_record(k, ch) =  theta(2, k, ch);
        a3_record(k, ch) =  theta(3, k, ch);
        a4_record(k, ch) =  theta(4, k, ch);
        a5_record(k, ch) =  theta(5, k, ch);
        a6_record(k, ch) =  theta(6, k, ch);
    end
    % 进度显示
    if mod(k, 10000) == 0
        fprintf('处理进度: %d/%d (%.1f%%)\n', k, num_points, k/num_points*100);
    end
end
fprintf('四路R0在线参数辨识完成!\n');
%% ============================================================================
%% SOC计算部分（保持原有逻辑）
%% ============================================================================
% 定义充放电段索引（根据Python脚本获取的结果，将0-based索引转换为1-based）
charge_segments = [64,73; 2739,2749; 5415,5423; 8090,8099; 10765,10774;
    13441,13450; 16116,16125; 18791,18800; 21466,21475; 24142,24151;
    26817,26826; 29492,29501; 32168,32177; 34843,34852; 37519,37527;
    40194,40203] + 1;
discharge_segments = [13,22; 2688,2698; 5364,5373; 8039,8048; 10715,10724;
    13390,13399; 16065,16074; 18740,18750; 21416,21425; 24091,24100;
    26766,26775; 29442,29451; 32117,32127; 34792,34801; 37468,37477;
    40143,40152] + 1;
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
%% 结果显示和可视化（保留原图）
%% ============================================================================
fprintf('\n=== 四路最终内阻值 ===\n');
for ch = 1:num_channels
    fprintf('通道%d: %.4f Ω (%.2f mΩ)\n', ch, R0_record(end, ch), R0_record(end, ch)*1000);
end
figure('Position', [100, 100, 1200, 800]);
subplot(2,2,1);
plot(t, Current_all, 'LineWidth', 1.2);
ylabel('电流 (A)'); title('四路电流数据');
legend('通道1', '通道2', '通道3', '通道4', 'Location', 'best'); grid on;
subplot(2,2,2);
plot(t, Voltage_all, 'LineWidth', 1.2);
ylabel('电压 (V)'); title('四路电压数据');
legend('通道1', '通道2', '通道3', '通道4', 'Location', 'best'); grid on;
subplot(2,2,3:4);
plot(t(max(7,1):end), R0_record(max(7,1):end,:)*1000, 'LineWidth', 2);
ylabel('内阻 R_0 (mΩ)'); xlabel('时间 (s)'); title('四路在线辨识内阻对比');
legend('通道1', '通道2', '通道3', '通道4', 'Location', 'best'); grid on;
figure; hold on
plot(t(7:end), a1_record(7:end,:), 'LineWidth', 2);
plot(t(7:end), a2_record(7:end,:), 'LineWidth', 2);
plot(t(7:end), a3_record(7:end,:), 'LineWidth', 2);
plot(t(7:end), a4_record(7:end,:), 'LineWidth', 2);
plot(t(7:end), a5_record(7:end,:), 'LineWidth', 2);
plot(t(7:end), a6_record(7:end,:), 'LineWidth', 2);
legend('1','2','3','4','5','6','Location','best'); title('参数轨迹'); grid on;
% 保存结果（包含SOC列）
results_table = table(t, R0_record(:,1)*1000, R0_record(:,2)*1000, ...
                     R0_record(:,3)*1000, R0_record(:,4)*1000, SOC, ...
                     'VariableNames', {'Time_s','R0_Ch1_mOhm','R0_Ch2_mOhm','R0_Ch3_mOhm','R0_Ch4_mOhm','SOC'});
output_path = "四路内阻辨识结果_new.xlsx";

%% [修复] 使用 try-catch 保护文件写入操作
try
    writetable(results_table, output_path);
    fprintf('\n结果已保存到: %s\n', output_path);
catch ME
    fprintf('\n警告: 无法保存结果文件 "%s"。\n', output_path);
    fprintf('错误信息: %s\n', ME.message);
end

%% ============================================================================
%% 基于真实数据的误差带：解析SE + 移动块自助校准
%% ============================================================================
fprintf('\n[ERRBAND] 基于真实数据的误差带计算（解析+Bootstrap校准）...\n');
Rboot  = 300;                                           % Bootstrap重复
burn_in = 200;                                          % RLS收敛期
Lblock = max(50, round(sqrt(num_points)));              % 移动块长度（经验）
starts = 1:(num_points - Lblock + 1);
Bn = ceil(num_points / Lblock);                         % 块数
rng(42);                                                % 可复现
calib_scale = ones(1, num_channels);                    % 每路一个统一缩放因子
for ch = 1:num_channels
    fprintf('[ERRBAND] 通道 %d 自助校准...\n', ch);
    % 解析SE^2 的时间均值（去掉 burn-in）
    SE2_mean = mean(SE_record(burn_in+1:end, ch).^2, 'omitnan');
    if ~isfinite(SE2_mean) || SE2_mean <= 0
        calib_scale(ch) = 1;
        continue;
    end
    % 在线计算每个k处的自助方差（Welford）
    m1 = zeros(num_points,1);    % 均值
    m2 = zeros(num_points,1);    % 累计量
    cnt = zeros(num_points,1);   % 次数
    for r = 1:Rboot
        % 采样移动块索引
        pick = randi(numel(starts), Bn, 1);
        idx = [];
        for b = 1:Bn
            s = starts(pick(b));
            idx = [idx, s:(s+Lblock-1)]; %#ok<AGROW>
        end
        idx = idx(1:num_points);
        % 该通道重采样序列
        V_b = Voltage_all(idx, ch);
        I_b = Current_all(idx, ch);
        % 在重采样序列上复用同样的6维RLS（与主循环一致）
        [R0_hat_b, ~] = rls_series_R0(V_b, I_b, lambda, init_params(ch,:));
        % Welford 更新
        for k = 1:num_points
            x = R0_hat_b(k);
            cnt(k) = cnt(k) + 1;
            delta = x - m1(k);
            m1(k) = m1(k) + delta / cnt(k);
            m2(k) = m2(k) + delta * (x - m1(k));
        end
    end
    var_boot = m2 ./ max(cnt-1,1);                              % 每个k的自助方差
    var_boot_mean = mean(var_boot(burn_in+1:end), 'omitnan');   % 时间平均
    % 统一缩放因子：使解析SE的均方与自助方差匹配
    calib_scale(ch) = sqrt( max(var_boot_mean,0) / max(SE2_mean, eps) );
    if ~isfinite(calib_scale(ch)) || calib_scale(ch) <= 0
        calib_scale(ch) = 1;
    end
    fprintf('[ERRBAND] ch%d: mean(SE^2)=%.3e, mean(bootVar)=%.3e, scale=%.3f\n', ...
        ch, SE2_mean, var_boot_mean, calib_scale(ch));
end
% 生成最终“校准后的 95%% 误差带”
CI_lo = nan(num_points, num_channels);
CI_hi = nan(num_points, num_channels);
for ch = 1:num_channels
    SE_cal = calib_scale(ch) * SE_record(:, ch);
    CI_lo(:, ch) = (R0_record(:, ch) - 1.96 * SE_cal) * 1000; % mΩ
    CI_hi(:, ch) = (R0_record(:, ch) + 1.96 * SE_cal) * 1000; % mΩ
end
% 绘图：每路一张（也可做子图）
try
    for ch = 1:num_channels
        figure('Name', sprintf('Channel %d: R0 with Calibrated 95%% Band', ch), ...
               'Position',[100+220*(ch-1), 120, 600, 360]);
        hold on; grid on; box on;
        fill([t; flipud(t)], [CI_lo(:,ch); flipud(CI_hi(:,ch))], ...
             [0.85 0.90 1.00], 'EdgeColor','none', 'FaceAlpha',0.6);
        plot(t, R0_record(:,ch)*1000, 'k-', 'LineWidth',1.6);
        xlabel('Time (samples)'); ylabel('R_0 (m\Omega)');
        title(sprintf('Channel %d: Calibrated 95%% Error Band', ch));
        legend('Calibrated 95% band','R_0 estimate');
    end
catch ME_plot
    fprintf('警告: 绘制误差带图形时发生错误。\n');
    fprintf('错误信息: %s\n', ME_plot.message);
end
% 导出误差带
EB_table = table(t, CI_lo(:,1), CI_hi(:,1), CI_lo(:,2), CI_hi(:,2), CI_lo(:,3), CI_hi(:,3), CI_lo(:,4), CI_hi(:,4), ...
    'VariableNames', {'Time','CIlo_Ch1_mOhm','CIhi_Ch1_mOhm','CIlo_Ch2_mOhm','CIhi_Ch2_mOhm', ...
                      'CIlo_Ch3_mOhm','CIhi_Ch3_mOhm','CIlo_Ch4_mOhm','CIhi_Ch4_mOhm'});
%% [修复] 使用 try-catch 保护文件写入操作
try
    writetable(EB_table, 'R0_ErrorBand_Calibrated.xlsx');
    fprintf('[ERRBAND] 误差带数据已保存到 "R0_ErrorBand_Calibrated.xlsx"。\n');
catch ME
    fprintf('\n警告: 无法保存误差带文件 "R0_ErrorBand_Calibrated.xlsx"。\n');
    fprintf('错误信息: %s\n', ME.message);
end

dataset_folder = pwd;
%% [修复] 使用 try-catch 保护目录创建操作
try
    if ~exist(dataset_folder, 'dir')
        mkdir(dataset_folder);
    end
catch ME_dir
    fprintf('警告: 无法创建目录 "%s"。后续文件将保存在当前目录。\n', dataset_folder);
    fprintf('错误信息: %s\n', ME_dir.message);
    dataset_folder = '.'; % 如果创建失败，则保存在当前目录
end

% 对齐可用的SOC台阶个数
num_soc = min([size(charge_segments,1), size(discharge_segments,1), numel(soc_values)]);
soc_list = soc_values(1:num_soc).';  % 列向量
% 为每个通道、三种类型准备矩阵（num_soc x 1）
pred_charge = nan(num_soc, num_channels);
pred_dischg = nan(num_soc, num_channels);
pred_avg    = nan(num_soc, num_channels);
for ch = 1:num_channels
    for i = 1:num_soc
        % 该SOC台阶对应的充/放电时间片
        idc_c = charge_segments(i,1):charge_segments(i,2);
        idc_d = discharge_segments(i,1):discharge_segments(i,2);
        % 边界保护
        idc_c = idc_c( idc_c>=1 & idc_c<=num_points );
        idc_d = idc_d( idc_d>=1 & idc_d<=num_points );
        % 中位数更抗异常
        rc = median(R0_record(idc_c, ch), 'omitnan');
        rd = median(R0_record(idc_d, ch), 'omitnan');
        pred_charge(i, ch) = rc;
        pred_dischg(i, ch) = rd;
        pred_avg(i, ch)    = mean([rc, rd], 'omitnan');
    end
end
% 组装表格：SOC + 每通道(充/放/平均)
pred_tbl = table(soc_list, 'VariableNames', {'SOC'});
for ch = 1:num_channels
    pred_tbl.(sprintf('Ch%d充电内阻', ch)) = pred_charge(:, ch)*1000;
    pred_tbl.(sprintf('Ch%d放电内阻', ch)) = pred_dischg(:, ch)*1000;
    pred_tbl.(sprintf('Ch%d平均内阻', ch)) = pred_avg(:, ch)*1000;
end
% 写出到本数据集文件夹
pred_xlsx = fullfile(dataset_folder, '四路内阻汇总结果.xlsx');
%% [修复] 使用 try-catch 保护文件写入操作
try
    writetable(pred_tbl, pred_xlsx, 'FileType','spreadsheet');
    fprintf('[PRED] 已生成预测汇总：%s\n', pred_xlsx);
catch ME
    fprintf('\n警告: 无法保存预测汇总文件 "%s"。\n', pred_xlsx);
    fprintf('错误信息: %s\n', ME.message);
end

plot_resistance_by_channel('1c50')
%% ============================================================================
%% 局部函数 (已修复和优化)
%% ============================================================================

function [R0_hat, theta_all] = rls_series_R0(V, I, lambda_val, init_pair)
    % 功能：在一个数据序列上运行6维RLS算法，输出R0(k)估计值。
    % 状态：此函数为纯计算，无需修改。
    N = length(V);
    theta_all = zeros(6, N);
    P_loc = eye(6);
    R0_hat = nan(N,1);
    for k = 1:N
        if k > 3
            phi = [V(k-1); V(k-2); 1; I(k); I(k-1); I(k-2)];
            yk  = V(k);
            eps = yk - (theta_all(:,k-1)' * phi);
            Lk  = (P_loc * phi) / (lambda_val + phi' * P_loc * phi);
            P_loc = (P_loc - Lk * phi' * P_loc) / lambda_val;
            theta_all(:,k) = theta_all(:,k-1) + Lk * eps;
        else
            theta_all(:,k) = [0; 0; init_pair(1); init_pair(2); 0; 0];
        end
        R0_hat(k) = -theta_all(4, k);
    end
end

function plot_resistance_by_channel(dataset1)
    % 功能：为单个数据集生成所有内阻对比图。
    
    fprintf('开始生成 %s 的内阻对比图...\n', dataset1);
    
    % 创建输出文件夹
    output_folder = sprintf('内阻对比图_%s', dataset1);
    try
        if ~exist(output_folder, 'dir')
            mkdir(output_folder);
            fprintf('创建输出文件夹: %s\n', output_folder);
        end
    catch ME_dir
        fprintf('警告: 无法创建目录 "%s"。\n错误信息: %s\n', output_folder, ME_dir.message);
        return; % 如果目录都无法创建，后续无法保存图片，直接返回
    end
    
    % 读取数据集的数据
    try
        data_set1 = read_folder_data(dataset1);
    catch ME_read
        fprintf('错误: 读取数据集 "%s" 失败，无法生成图片。\n', dataset1);
        fprintf('错误信息: %s\n', ME_read.message);
        return;
    end
    
    % 生成12张图，分别对应4个通道×3种类型
    for channel = 1:4
        for type_idx = 1:3
            plot_single_comparison(channel, type_idx, data_set1, output_folder);
        end
    end
    
    % 生成放电内阻合成大图
    plot_discharge_resistance_composite(data_set1, output_folder);
    
    fprintf('所有对比图已保存到文件夹: %s\n', output_folder);
end

function data = read_folder_data(folder_name)
    % 功能：读取指定文件夹的所有数据。
    % [修复] 为文件读取操作增加了try-catch保护。
    
    % 读取真实值数据
    true_data = cell(1, 4);
    for i = 1:4
        filename = fullfile(folder_name, sprintf('内阻_%d.csv', i));
        if ~exist(filename, 'file')
            error('文件不存在: %s', filename);
        end
        try
            data_table = readtable(filename, 'VariableNamingRule', 'preserve');
            if height(data_table) > 1
                data_table = data_table(2:end, :);
            end
            true_data{i} = data_table;
        catch ME
            error('无法读取或处理文件 "%s": %s', filename, ME.message);
        end
    end
    
    % 读取预测值数据
    pred_filename = fullfile(folder_name, '四路内阻汇总结果.xlsx');
    if ~exist(pred_filename, 'file')
        error('文件不存在: %s', pred_filename);
    end
    try
        pred_data = readtable(pred_filename, 'VariableNamingRule', 'preserve');
        if height(pred_data) > 1
            pred_data = pred_data(2:end, :);
        end
    catch ME
        error('无法读取或处理文件 "%s": %s', pred_filename, ME.message);
    end
    
    data.true_data = true_data;
    data.pred_data = pred_data;
    data.folder_name = folder_name;
    
    fprintf('已读取%s文件夹数据（去除第一行）\n', folder_name);
end

function mape_value = calculate_mape(actual, predicted)
    % 功能：计算 MAPE。状态：纯计算，无需修改。
    valid_indices = actual ~= 0 & ~isnan(actual) & ~isnan(predicted);
    if sum(valid_indices) == 0, mape_value = NaN; return; end
    actual_valid = actual(valid_indices);
    predicted_valid = predicted(valid_indices);
    mape_value = mean(abs(actual_valid - predicted_valid) ./ abs(actual_valid)) * 100;
end

function rmse_value = calculate_rmse(actual, predicted)
    % 功能：计算 RMSE。状态：纯计算，无需修改。
    valid_indices = ~isnan(actual) & ~isnan(predicted);
    if sum(valid_indices) == 0, rmse_value = NaN; return; end
    actual_valid = actual(valid_indices);
    predicted_valid = predicted(valid_indices);
    rmse_value = sqrt(mean((actual_valid - predicted_valid).^2));
end

function mae_value = calculate_mae(actual, predicted)
    % 功能：计算 MAE。状态：纯计算，无需修改。
    valid_indices = ~isnan(actual) & ~isnan(predicted);
    if sum(valid_indices) == 0, mae_value = NaN; return; end
    actual_valid = actual(valid_indices);
    predicted_valid = predicted(valid_indices);
    mae_value = mean(abs(actual_valid - predicted_valid));
end

function plot_discharge_resistance_composite(data_set1, output_folder)
    % 功能：生成放电内阻4通道合成大图（单数据集版）。
    % [修复] 重构为只处理单个数据集。
    % [修复] 增加图像保存的try-catch保护。
    
    fprintf('生成放电内阻合成大图...\n');
    dataset1 = data_set1.folder_name;
    fig = figure('Position', [50, 50, 1600, 1200], 'Units', 'pixels', 'Visible', 'off');
    
    pred_var_names_set1 = data_set1.pred_data.Properties.VariableNames;
    type_idx = 2; % 放电内阻
    type_name = '放电内阻';
    
    for channel = 1:4
        subplot(2, 2, channel);
        hold on;
        
        true_soc = data_set1.true_data{channel}.SOC;
        true_values = data_set1.true_data{channel}.(type_name);
        pred_soc = data_set1.pred_data.SOC;
        
        pred_col_idx = get_pred_column_index(pred_var_names_set1, channel, type_idx);
        pred_values = data_set1.pred_data.(pred_var_names_set1{pred_col_idx});
        
        min_len = min(length(true_soc), length(pred_soc));
        common_soc = true_soc(1:min_len);
        true_vals = true_values(1:min_len);
        pred_vals = pred_values(1:min_len);
        
        mape = calculate_mape(true_vals, pred_vals);
        rmse = calculate_rmse(true_vals, pred_vals);
        mae = calculate_mae(true_vals, pred_vals);
        
        plot(common_soc, true_vals, 'r-o', 'LineWidth', 1.5, 'MarkerSize', 4, 'DisplayName', '真实值');
        plot(common_soc, pred_vals, 'b--s', 'LineWidth', 1.5, 'MarkerSize', 4, 'DisplayName', '预测值');
        
        hold off;
        
        title_str = sprintf('通道%d - %s\nMAPE=%.2f%%, RMSE=%.4f, MAE=%.4f', channel, type_name, mape, rmse, mae);
        title(title_str, 'FontSize', 10, 'FontWeight', 'bold');
        xlabel('SOC', 'FontSize', 10);
        ylabel(sprintf('%s (Ω)', type_name), 'FontSize', 10);
        
        if channel == 1, legend('Location', 'best', 'FontSize', 8); end
        
        grid on; xlim([0 1]); xticks(0:0.2:1); set(gca, 'FontSize', 9, 'Box', 'on');
        
        fprintf('通道%d %s: MAPE=%.2f%%, RMSE=%.4f, MAE=%.4f\n', channel, type_name, mape, rmse, mae);
    end
    
    sgtitle(sprintf('放电内阻四通道对比图 (%s)', dataset1), 'FontSize', 16, 'FontWeight', 'bold');
    
    composite_filename = fullfile(output_folder, sprintf('放电内阻四通道合成图_%s.png', dataset1));
    try
        print(fig, composite_filename, '-dpng', '-r300');
        fprintf('已保存放电内阻合成大图: %s\n', composite_filename);
    catch ME_print
        fprintf('警告: 无法保存合成大图 "%s"。\n', composite_filename);
        fprintf('错误信息: %s\n', ME_print.message);
    end
    close(fig);
end

function plot_single_comparison(channel, type_idx, data_set1, output_folder)
    % 功能：为指定通道和类型生成单个对比图（单数据集版）。
    % [修复] 重构为只处理单个数据集。
    % [修复] 增加图像保存的try-catch保护。
    
    type_names = {'充电内阻', '放电内阻', '平均内阻'};
    type_name = type_names{type_idx};
    dataset1 = data_set1.folder_name;
    
    fig = figure('Position', [100, 100, 800, 600], 'Units', 'pixels', 'Visible', 'off');
    
    pred_var_names_set1 = data_set1.pred_data.Properties.VariableNames;
    
    hold on;
    
    true_soc = data_set1.true_data{channel}.SOC;
    true_values = data_set1.true_data{channel}.(type_name);
    pred_soc = data_set1.pred_data.SOC;
    
    pred_col_idx = get_pred_column_index(pred_var_names_set1, channel, type_idx);
    pred_values = data_set1.pred_data.(pred_var_names_set1{pred_col_idx});
    
    min_len = min(length(true_soc), length(pred_soc));
    common_soc = true_soc(1:min_len);
    true_vals = true_values(1:min_len);
    pred_vals = pred_values(1:min_len);
    
    mape = calculate_mape(true_vals, pred_vals);
    rmse = calculate_rmse(true_vals, pred_vals);
    mae = calculate_mae(true_vals, pred_vals);
    
    plot(common_soc, true_vals, 'r-o', 'LineWidth', 2, 'MarkerSize', 6, 'DisplayName', '真实值');
    plot(common_soc, pred_vals, 'b--s', 'LineWidth', 2, 'MarkerSize', 6, 'DisplayName', '预测值');
    
    hold off;
    
    title_str = sprintf('通道%d - %s (%s)\nMAPE=%.2f%%, RMSE=%.4f, MAE=%.4f', channel, type_name, dataset1, mape, rmse, mae);
    title(title_str, 'FontSize', 12, 'FontWeight', 'bold');
    xlabel('SOC', 'FontSize', 14);
    ylabel(sprintf('%s (Ω)', type_name), 'FontSize', 14);
    legend('Location', 'best', 'FontSize', 12);
    grid on;
    xlim([0 1]);
    xticks(0:0.1:1);
    xtickangle(45);
    set(gca, 'FontSize', 12, 'Box', 'on', 'LineWidth', 1);
    
    filename = sprintf('通道%d_%s_%s.png', channel, type_name, dataset1);
    filepath = fullfile(output_folder, filename);
    
    try
        print(fig, filepath, '-dpng', '-r300');
        fprintf('已保存: %s\n', filename);
    catch ME_print
        fprintf('警告: 无法保存图片 "%s"。\n', filepath);
        fprintf('错误信息: %s\n', ME_print.message);
    end
    close(fig);
end

function col_idx = get_pred_column_index(pred_var_names, channel, type_idx)
    % 功能：根据通道和类型获取预测值列索引。状态：纯计算，无需修改。
    type_keywords = {'充电', '放电', '平均'};
    type_keyword = type_keywords{type_idx};
    
    matching_indices = find(contains(pred_var_names, sprintf('Ch%d', channel)) & ...
                           contains(pred_var_names, type_keyword));
    
    if isempty(matching_indices)
        error('找不到通道%d的%s预测值列', channel, type_keyword);
    end
    col_idx = matching_indices(1);
end