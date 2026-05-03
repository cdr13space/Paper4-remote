clear; clc; close all;

% 读取四路内阻辨识结果
filename = "四路内阻辨识结果_new.xlsx";
data = readtable(filename);

% 提取数据
Time_s = data.Time_s;
R0_Ch1 = data.R0_Ch1_mOhm;
R0_Ch2 = data.R0_Ch2_mOhm;
R0_Ch3 = data.R0_Ch3_mOhm;
R0_Ch4 = data.R0_Ch4_mOhm;
SOC = data.SOC;

fprintf('数据读取完成，数据长度: %d\n', length(Time_s));

% 充电段索引 (Python索引+1转换为MATLAB索引)
charge_segments = [64,73; 3333,3342; 6602,6611; 9871,9880; 13140,13149; 
    16409,16418; 19678,19687; 22947,22956; 26216,26225; 29485,29494; 
    32753,32762; 36022,36031; 39291,39299; 42560,42569; 45828,45837; 
    49097,49106] + 1;
% 放电段索引 (Python索引+1转换为MATLAB索引)  
discharge_segments = [13,22; 3283,3291; 6552,6560; 9820,9829; 13089,13099; 
    16359,16367; 19628,19637; 22897,22906; 26166,26174; 29434,29443; 
    32703,32712; 35971,35980; 39240,39250; 42509,42518; 45777,45786; 
    49046,49055] + 1;

% 定义SOC值序列
soc_values = 0.95:-0.05:0.20;

% 初始化结果存储
num_soc_points = length(soc_values);
num_channels = 4;

% 存储每个通道在不同SOC下的充放电内阻
charge_R0 = zeros(num_soc_points, num_channels);    % 充电内阻
discharge_R0 = zeros(num_soc_points, num_channels); % 放电内阻
average_R0 = zeros(num_soc_points, num_channels);   % 平均内阻

% 对四个通道分别处理
for ch = 1:num_channels
    switch ch
        case 1
            R0_data = R0_Ch1;
        case 2
            R0_data = R0_Ch2;
        case 3
            R0_data = R0_Ch3;
        case 4
            R0_data = R0_Ch4;
    end
    
    fprintf('处理通道%d...\n', ch);
    
    % 对每个SOC点计算充放电内阻
    for i = 1:num_soc_points
        % 计算充电段平均值
        charge_start = charge_segments(i, 1);
        charge_end = charge_segments(i, 2);
        if charge_start <= length(R0_data) && charge_end <= length(R0_data)
            charge_R0(i, ch) = mean(R0_data(charge_start:charge_end));
        else
            charge_R0(i, ch) = NaN;
        end
        
        % 计算放电段平均值
        discharge_start = discharge_segments(i, 1);
        discharge_end = discharge_segments(i, 2);
        if discharge_start <= length(R0_data) && discharge_end <= length(R0_data)
            discharge_R0(i, ch) = mean(R0_data(discharge_start:discharge_end));
        else
            discharge_R0(i, ch) = NaN;
        end
        
        % 计算平均内阻（充电段和放电段的平均值）
        if isnan(charge_R0(i, ch)) || isnan(discharge_R0(i, ch))
            average_R0(i, ch) = NaN;
        else
            average_R0(i, ch) = (charge_R0(i, ch) + discharge_R0(i, ch)) / 2;
        end
    end
end

% 显示结果
fprintf('\n=== 四路内阻计算结果 ===\n');
fprintf('SOC\t\tCh1_充电\tCh1_放电\tCh1_平均\tCh2_充电\tCh2_放电\tCh2_平均\tCh3_充电\tCh3_放电\tCh3_平均\tCh4_充电\tCh4_放电\tCh4_平均\n');
for i = 1:num_soc_points
    fprintf('%.2f\t\t%.4f\t%.4f\t%.4f\t%.4f\t%.4f\t%.4f\t%.4f\t%.4f\t%.4f\t%.4f\t%.4f\t%.4f\n', ...
        soc_values(i), ...
        charge_R0(i,1), discharge_R0(i,1), average_R0(i,1), ...
        charge_R0(i,2), discharge_R0(i,2), average_R0(i,2), ...
        charge_R0(i,3), discharge_R0(i,3), average_R0(i,3), ...
        charge_R0(i,4), discharge_R0(i,4), average_R0(i,4));
end


% 保存汇总结果到Excel文件
summary_data = table(soc_values', ...
    charge_R0(:,1), discharge_R0(:,1), average_R0(:,1), ...
    charge_R0(:,2), discharge_R0(:,2), average_R0(:,2), ...
    charge_R0(:,3), discharge_R0(:,3), average_R0(:,3), ...
    charge_R0(:,4), discharge_R0(:,4), average_R0(:,4), ...
    'VariableNames', {'SOC', ...
        'Ch1_充电内阻', 'Ch1_放电内阻', 'Ch1_平均内阻', ...
        'Ch2_充电内阻', 'Ch2_放电内阻', 'Ch2_平均内阻', ...
        'Ch3_充电内阻', 'Ch3_放电内阻', 'Ch3_平均内阻', ...
        'Ch4_充电内阻', 'Ch4_放电内阻', 'Ch4_平均内阻'});

writetable(summary_data, '四路内阻汇总结果.xlsx');
fprintf('汇总结果已保存到: 四路内阻汇总结果.xlsx\n');
% 
% % 绘制结果图
% figure('Position', [100, 100, 1200, 800]);
% 
% % 子图1: 通道1内阻对比
% subplot(2,2,1);
% plot(soc_values, charge_R0(:,1), 'r-o', 'LineWidth', 2, 'MarkerSize', 6, 'DisplayName', '充电内阻');
% hold on;
% plot(soc_values, discharge_R0(:,1), 'b-s', 'LineWidth', 2, 'MarkerSize', 6, 'DisplayName', '放电内阻');
% plot(soc_values, average_R0(:,1), 'g-d', 'LineWidth', 2, 'MarkerSize', 6, 'DisplayName', '平均内阻');
% xlabel('SOC');
% ylabel('内阻 (mΩ)');
% title('通道1 SOC vs 内阻');
% legend('Location', 'best');
% grid on;
% 
% % 子图2: 通道2内阻对比
% subplot(2,2,2);
% plot(soc_values, charge_R0(:,2), 'r-o', 'LineWidth', 2, 'MarkerSize', 6, 'DisplayName', '充电内阻');
% hold on;
% plot(soc_values, discharge_R0(:,2), 'b-s', 'LineWidth', 2, 'MarkerSize', 6, 'DisplayName', '放电内阻');
% plot(soc_values, average_R0(:,2), 'g-d', 'LineWidth', 2, 'MarkerSize', 6, 'DisplayName', '平均内阻');
% xlabel('SOC');
% ylabel('内阻 (mΩ)');
% title('通道2 SOC vs 内阻');
% legend('Location', 'best');
% grid on;
% 
% % 子图3: 通道3内阻对比
% subplot(2,2,3);
% plot(soc_values, charge_R0(:,3), 'r-o', 'LineWidth', 2, 'MarkerSize', 6, 'DisplayName', '充电内阻');
% hold on;
% plot(soc_values, discharge_R0(:,3), 'b-s', 'LineWidth', 2, 'MarkerSize', 6, 'DisplayName', '放电内阻');
% plot(soc_values, average_R0(:,3), 'g-d', 'LineWidth', 2, 'MarkerSize', 6, 'DisplayName', '平均内阻');
% xlabel('SOC');
% ylabel('内阻 (mΩ)');
% title('通道3 SOC vs 内阻');
% legend('Location', 'best');
% grid on;
% 
% % 子图4: 通道4内阻对比
% subplot(2,2,4);
% plot(soc_values, charge_R0(:,4), 'r-o', 'LineWidth', 2, 'MarkerSize', 6, 'DisplayName', '充电内阻');
% hold on;
% plot(soc_values, discharge_R0(:,4), 'b-s', 'LineWidth', 2, 'MarkerSize', 6, 'DisplayName', '放电内阻');
% plot(soc_values, average_R0(:,4), 'g-d', 'LineWidth', 2, 'MarkerSize', 6, 'DisplayName', '平均内阻');
% xlabel('SOC');
% ylabel('内阻 (mΩ)');
% title('通道4 SOC vs 内阻');
% legend('Location', 'best');
% grid on;
% 
% % 保存图形
% saveas(gcf, '四路内阻对比图.png');
% fprintf('结果图已保存到: 四路内阻对比图.png\n');
% 
% fprintf('\n处理完成！\n');

