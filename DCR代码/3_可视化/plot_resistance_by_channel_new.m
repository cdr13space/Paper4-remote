function plot_resistance_by_channel_new(dataset1, dataset2)
    % 按内阻通道生成对比图：12张独立图片 + 1张放电内阻合成大图
    % 4个通道 × 3种类型（充电/放电/平均）= 12张图
    % 每张图包含dataset1和dataset2的真实值和预测值
    % 
    % 输入参数:
    % dataset1: 第一个数据集文件夹名 (如 '1c50', '05c50', '1c100')
    % dataset2: 第二个数据集文件夹名 (如 '1c50', '05c50', '1c100')
    %
    % 使用示例:
    % plot_resistance_by_channel_new('1c50', '1c100')  % 1c50 vs 1c100
    % plot_resistance_by_channel_new('1c50', '05c50')  % 1c50 vs 05c50
    % plot_resistance_by_channel_new('05c50', '1c100') % 05c50 vs 1c100
    
    % 参数检查
    if nargin < 2
        error('请提供两个数据集参数，例如: plot_resistance_by_channel_new(''1c50'', ''1c100'')');
    end
    
    fprintf('开始生成 %s vs %s 的内阻对比图...\n', dataset1, dataset2);
    
    % 创建输出文件夹
    output_folder = sprintf('内阻对比图_%s_vs_%s', dataset1, dataset2);
    if ~exist(output_folder, 'dir')
        mkdir(output_folder);
        fprintf('创建输出文件夹: %s\n', output_folder);
    end
    
    % 分别读取两个数据集的数据
    data_set1 = read_folder_data(dataset1);
    data_set2 = read_folder_data(dataset2);
    
    % 生成12张图，分别对应4个通道×3种类型
    for channel = 1:4
        for type_idx = 1:3
            plot_single_comparison(channel, type_idx, data_set1, data_set2, output_folder, dataset1, dataset2);
        end
    end
    
    % 生成放电内阻合成大图
    plot_discharge_resistance_composite(data_set1, data_set2, output_folder, dataset1, dataset2);
    
    fprintf('所有对比图已保存到文件夹: %s\n', output_folder);
    fprintf('共生成12张独立图片 + 1张放电内阻合成大图\n');
end

function data = read_folder_data(folder_name)
    % 读取指定文件夹的所有数据
    
    % 读取真实值数据
    true_data = cell(1, 4);
    for i = 1:4
        filename = fullfile(folder_name, sprintf('内阻_%d.csv', i));
        if exist(filename, 'file')
            data_table = readtable(filename, 'VariableNamingRule', 'preserve');
            % 去除第一行数据
            if height(data_table) > 1
                data_table = data_table(2:end, :);
            end
            true_data{i} = data_table;
        else
            error('文件不存在: %s', filename);
        end
    end
    
    % 读取预测值数据
    pred_filename = fullfile(folder_name, '四路内阻汇总结果.xlsx');
    if exist(pred_filename, 'file')
        pred_data = readtable(pred_filename, 'VariableNamingRule', 'preserve');
        % 去除第一行数据
        if height(pred_data) > 1
            pred_data = pred_data(2:end, :);
        end
    else
        error('文件不存在: %s', pred_filename);
    end
    
    % 正确的赋值方式
    data.true_data = true_data;
    data.pred_data = pred_data;
    data.folder_name = folder_name;
    
    fprintf('已读取%s文件夹数据（去除第一行）\n', folder_name);
end

function mape_value = calculate_mape(actual, predicted)
    % 计算MAPE (Mean Absolute Percentage Error)
    % MAPE = mean(|actual - predicted| / |actual|) * 100
    
    % 移除actual为0的数据点，避免除零错误
    valid_indices = actual ~= 0 & ~isnan(actual) & ~isnan(predicted);
    
    if sum(valid_indices) == 0
        mape_value = NaN;
        return;
    end
    
    actual_valid = actual(valid_indices);
    predicted_valid = predicted(valid_indices);
    
    % 计算MAPE
    percentage_errors = abs(actual_valid - predicted_valid) ./ abs(actual_valid);
    mape_value = mean(percentage_errors) * 100;
end

function rmse_value = calculate_rmse(actual, predicted)
    % 计算RMSE (Root Mean Square Error)
    % RMSE = sqrt(mean((actual - predicted)^2))
    
    % 移除NaN值
    valid_indices = ~isnan(actual) & ~isnan(predicted);
    
    if sum(valid_indices) == 0
        rmse_value = NaN;
        return;
    end
    
    actual_valid = actual(valid_indices);
    predicted_valid = predicted(valid_indices);
    
    % 计算RMSE
    squared_errors = (actual_valid - predicted_valid).^2;
    rmse_value = sqrt(mean(squared_errors));
end

function mae_value = calculate_mae(actual, predicted)
    % 计算MAE (Mean Absolute Error)
    % MAE = mean(|actual - predicted|)
    
    % 移除NaN值
    valid_indices = ~isnan(actual) & ~isnan(predicted);
    
    if sum(valid_indices) == 0
        mae_value = NaN;
        return;
    end
    
    actual_valid = actual(valid_indices);
    predicted_valid = predicted(valid_indices);
    
    % 计算MAE
    absolute_errors = abs(actual_valid - predicted_valid);
    mae_value = mean(absolute_errors);
end

function plot_discharge_resistance_composite(data_set1, data_set2, output_folder, dataset1, dataset2)
    % 生成放电内阻4通道合成大图
    
    fprintf('生成放电内阻合成大图...\n');
    
    % 创建高分辨率大图
    fig = figure('Position', [50, 50, 1600, 1200], 'Units', 'pixels');
    set(fig, 'PaperPositionMode', 'auto');
    
    % 获取预测数据列名
    pred_var_names_set1 = data_set1.pred_data.Properties.VariableNames;
    pred_var_names_set2 = data_set2.pred_data.Properties.VariableNames;
    
    % 放电内阻对应type_idx = 2
    type_idx = 2;
    type_name = '放电内阻';
    
    % 生成2×2子图布局
    for channel = 1:4
        subplot(2, 2, channel);
        hold on;
        
        % 数据集1数据
        true_soc_set1 = data_set1.true_data{channel}.SOC;
        true_values_set1 = data_set1.true_data{channel}.(type_name);
        pred_soc_set1 = data_set1.pred_data.SOC;
        
        % 获取数据集1预测值
        pred_col_idx_set1 = get_pred_column_index(pred_var_names_set1, channel, type_idx);
        pred_values_set1 = data_set1.pred_data.(pred_var_names_set1{pred_col_idx_set1});
        
        % 匹配长度
        min_length_set1 = min(length(true_soc_set1), length(pred_soc_set1));
        common_soc_set1 = true_soc_set1(1:min_length_set1);
        true_vals_set1 = true_values_set1(1:min_length_set1);
        pred_vals_set1 = pred_values_set1(1:min_length_set1);
        
        % 数据集2数据
        true_soc_set2 = data_set2.true_data{channel}.SOC;
        true_values_set2 = data_set2.true_data{channel}.(type_name);
        pred_soc_set2 = data_set2.pred_data.SOC;
        
        % 获取数据集2预测值
        pred_col_idx_set2 = get_pred_column_index(pred_var_names_set2, channel, type_idx);
        pred_values_set2 = data_set2.pred_data.(pred_var_names_set2{pred_col_idx_set2});
        
        % 匹配长度
        min_length_set2 = min(length(true_soc_set2), length(pred_soc_set2));
        common_soc_set2 = true_soc_set2(1:min_length_set2);
        true_vals_set2 = true_values_set2(1:min_length_set2);
        pred_vals_set2 = pred_values_set2(1:min_length_set2);
        
        % 计算误差指标
        mape_set1 = calculate_mape(true_vals_set1, pred_vals_set1);
        mape_set2 = calculate_mape(true_vals_set2, pred_vals_set2);
        rmse_set1 = calculate_rmse(true_vals_set1, pred_vals_set1);
        rmse_set2 = calculate_rmse(true_vals_set2, pred_vals_set2);
        mae_set1 = calculate_mae(true_vals_set1, pred_vals_set1);
        mae_set2 = calculate_mae(true_vals_set2, pred_vals_set2);
        
        % 绘制线条
        h1 = plot(common_soc_set1, true_vals_set1, 'r-o', 'LineWidth', 1.5, 'MarkerSize', 4, ...
                  'DisplayName', sprintf('%s真实值', dataset1));
        h2 = plot(common_soc_set1, pred_vals_set1, 'r--s', 'LineWidth', 1.5, 'MarkerSize', 4, ...
                  'DisplayName', sprintf('%s预测值', dataset1));
        h3 = plot(common_soc_set2, true_vals_set2, 'b-o', 'LineWidth', 1.5, 'MarkerSize', 4, ...
                  'DisplayName', sprintf('%s真实值', dataset2));
        h4 = plot(common_soc_set2, pred_vals_set2, 'b--s', 'LineWidth', 1.5, 'MarkerSize', 4, ...
                  'DisplayName', sprintf('%s预测值', dataset2));
        
        % 计算y轴范围用于标注偏移量
        all_y_values = [true_vals_set1; pred_vals_set1; true_vals_set2; pred_vals_set2];
        y_range = max(all_y_values) - min(all_y_values);
        if y_range == 0
            y_range = 1;
        end
        y_offset = y_range * 0.02;
        x_offset = 0.01;
        
        % 添加数据点标注（每8个点标注一个）
        step_set1 = max(1, floor(length(common_soc_set1)/8));
        if step_set1 > 0
            for j = 1:step_set1:length(common_soc_set1)
                if j <= length(common_soc_set1)
                    text(common_soc_set1(j) + x_offset, true_vals_set1(j) + y_offset, sprintf('%.3f', true_vals_set1(j)), ...
                         'Color', 'red', 'FontSize', 4, 'FontWeight', 'bold', 'HorizontalAlignment', 'left');
                    text(common_soc_set1(j) + x_offset, pred_vals_set1(j) - y_offset, sprintf('%.3f', pred_vals_set1(j)), ...
                         'Color', 'red', 'FontSize', 4, 'FontWeight', 'bold', 'HorizontalAlignment', 'left');
                end
            end
        end
        
        step_set2 = max(1, floor(length(common_soc_set2)/8));
        if step_set2 > 0
            for j = 1:step_set2:length(common_soc_set2)
                if j <= length(common_soc_set2)
                    text(common_soc_set2(j) - x_offset, true_vals_set2(j) + y_offset, sprintf('%.3f', true_vals_set2(j)), ...
                         'Color', 'blue', 'FontSize', 4, 'FontWeight', 'bold', 'HorizontalAlignment', 'right');
                    text(common_soc_set2(j) - x_offset, pred_vals_set2(j) - y_offset, sprintf('%.3f', pred_vals_set2(j)), ...
                         'Color', 'blue', 'FontSize', 4, 'FontWeight', 'bold', 'HorizontalAlignment', 'right');
                end
            end
        end
        
        hold off;
        
        % 设置子图标题，包含所有误差指标信息
        title_str = sprintf('内阻%d - %s\n%s: MAPE=%.2f%% RMSE=%.4f MAE=%.4f\n%s: MAPE=%.2f%% RMSE=%.4f MAE=%.4f', ...
                           channel, type_name, ...
                           dataset1, mape_set1, rmse_set1, mae_set1, ...
                           dataset2, mape_set2, rmse_set2, mae_set2);
        title(title_str, 'FontSize', 10, 'FontWeight', 'bold');
        xlabel('SOC', 'FontSize', 10);
        ylabel(sprintf('%s (Ω)', type_name), 'FontSize', 10);
        
        % 只在第一个子图显示图例
        if channel == 1
            legend('Location', 'best', 'FontSize', 8);
        end
        
        grid on;
        xlim([0 1]);
        xticks(0:0.2:1);
        xtickangle(45);
        set(gca, 'FontSize', 9);
        set(gca, 'Box', 'on');
        
        % 输出误差指标信息到命令窗口
        fprintf('内阻%d %s - %s: MAPE=%.2f%%, RMSE=%.4f, MAE=%.4f\n', ...
                channel, type_name, dataset1, mape_set1, rmse_set1, mae_set1);
        fprintf('内阻%d %s - %s: MAPE=%.2f%%, RMSE=%.4f, MAE=%.4f\n', ...
                channel, type_name, dataset2, mape_set2, rmse_set2, mae_set2);
    end
    
    % 设置总标题
    sgtitle(sprintf('放电内阻四通道对比图 (%s vs %s)', dataset1, dataset2), 'FontSize', 16, 'FontWeight', 'bold');
    
    % 保存合成大图
    composite_filename = fullfile(output_folder, sprintf('放电内阻四通道合成对比图_%s与%s.png', dataset1, dataset2));
    print(fig, composite_filename, '-dpng', '-r300');
    
    fprintf('已保存放电内阻合成大图: %s\n', composite_filename);
    
    close(fig);
end

function plot_single_comparison(channel, type_idx, data_set1, data_set2, output_folder, dataset1, dataset2)
    % 为指定通道和类型生成单个对比图
    
    % 类型名称映射
    type_names = {'充电内阻', '放电内阻', '平均内阻'};
    type_name = type_names{type_idx};
    
    % 创建图形 - 调整为合适的单图尺寸
    fig = figure('Position', [100, 100, 800, 600], 'Units', 'pixels');
    set(fig, 'PaperPositionMode', 'auto');
    
    % 获取预测数据列名
    pred_var_names_set1 = data_set1.pred_data.Properties.VariableNames;
    pred_var_names_set2 = data_set2.pred_data.Properties.VariableNames;
    
    hold on;
    
    % 数据集1数据
    true_soc_set1 = data_set1.true_data{channel}.SOC;
    true_values_set1 = data_set1.true_data{channel}.(type_name);
    pred_soc_set1 = data_set1.pred_data.SOC;
    
    % 获取数据集1预测值列名
    pred_col_idx_set1 = get_pred_column_index(pred_var_names_set1, channel, type_idx);
    pred_values_set1 = data_set1.pred_data.(pred_var_names_set1{pred_col_idx_set1});
    
    % 匹配长度
    min_length_set1 = min(length(true_soc_set1), length(pred_soc_set1));
    common_soc_set1 = true_soc_set1(1:min_length_set1);
    true_vals_set1 = true_values_set1(1:min_length_set1);
    pred_vals_set1 = pred_values_set1(1:min_length_set1);
    
    % 数据集2数据
    true_soc_set2 = data_set2.true_data{channel}.SOC;
    true_values_set2 = data_set2.true_data{channel}.(type_name);
    pred_soc_set2 = data_set2.pred_data.SOC;
    
    % 获取数据集2预测值列名
    pred_col_idx_set2 = get_pred_column_index(pred_var_names_set2, channel, type_idx);
    pred_values_set2 = data_set2.pred_data.(pred_var_names_set2{pred_col_idx_set2});
    
    % 匹配长度
    min_length_set2 = min(length(true_soc_set2), length(pred_soc_set2));
    common_soc_set2 = true_soc_set2(1:min_length_set2);
    true_vals_set2 = true_values_set2(1:min_length_set2);
    pred_vals_set2 = pred_values_set2(1:min_length_set2);
    
    % 计算误差指标
    mape_set1 = calculate_mape(true_vals_set1, pred_vals_set1);
    mape_set2 = calculate_mape(true_vals_set2, pred_vals_set2);
    rmse_set1 = calculate_rmse(true_vals_set1, pred_vals_set1);
    rmse_set2 = calculate_rmse(true_vals_set2, pred_vals_set2);
    mae_set1 = calculate_mae(true_vals_set1, pred_vals_set1);
    mae_set2 = calculate_mae(true_vals_set2, pred_vals_set2);
    
    % 计算y轴范围用于标注偏移量
    all_y_values = [true_vals_set1; pred_vals_set1; true_vals_set2; pred_vals_set2];
    y_range = max(all_y_values) - min(all_y_values);
    if y_range == 0
        y_range = 1;  % 避免除零
    end
    y_offset = y_range * 0.03;
    x_offset = 0.015; % SOC范围固定0-1，所以用固定值
    
    % 绘制线条
    % 数据集1真实值（红色实线圆点）
    h1 = plot(common_soc_set1, true_vals_set1, 'r-o', 'LineWidth', 2, 'MarkerSize', 6, ...
              'DisplayName', sprintf('%s真实值', dataset1));
    % 数据集1预测值（红色虚线方形）
    h2 = plot(common_soc_set1, pred_vals_set1, 'r--s', 'LineWidth', 2, 'MarkerSize', 6, ...
              'DisplayName', sprintf('%s预测值', dataset1));
    % 数据集2真实值（蓝色实线圆点）
    h3 = plot(common_soc_set2, true_vals_set2, 'b-o', 'LineWidth', 2, 'MarkerSize', 6, ...
              'DisplayName', sprintf('%s真实值', dataset2));
    % 数据集2预测值（蓝色虚线方形）
    h4 = plot(common_soc_set2, pred_vals_set2, 'b--s', 'LineWidth', 2, 'MarkerSize', 6, ...
              'DisplayName', sprintf('%s预测值', dataset2));
    
    % 添加关键数据点标注（每6个点标注一个）
    step_set1 = max(1, floor(length(common_soc_set1)/6));
    if step_set1 > 0
        for j = 1:step_set1:length(common_soc_set1)
            if j <= length(common_soc_set1)
                % 数据集1真实值标注（红色）- 右上
                text(common_soc_set1(j) + x_offset, true_vals_set1(j) + y_offset, sprintf('%.4f', true_vals_set1(j)), ...
                     'Color', 'red', 'FontSize', 4, 'FontWeight', 'bold', 'HorizontalAlignment', 'left');
                % 数据集1预测值标注（红色）- 右下
                text(common_soc_set1(j) + x_offset, pred_vals_set1(j) - y_offset, sprintf('%.4f', pred_vals_set1(j)), ...
                     'Color', 'red', 'FontSize', 4, 'FontWeight', 'bold', 'HorizontalAlignment', 'left');
            end
        end
    end
    
    step_set2 = max(1, floor(length(common_soc_set2)/6));
    if step_set2 > 0
        for j = 1:step_set2:length(common_soc_set2)
            if j <= length(common_soc_set2)
                % 数据集2真实值标注（蓝色）- 左上
                text(common_soc_set2(j) - x_offset, true_vals_set2(j) + y_offset, sprintf('%.4f', true_vals_set2(j)), ...
                     'Color', 'blue', 'FontSize', 4, 'FontWeight', 'bold', 'HorizontalAlignment', 'right');
                % 数据集2预测值标注（蓝色）- 左下
                text(common_soc_set2(j) - x_offset, pred_vals_set2(j) - y_offset, sprintf('%.4f', pred_vals_set2(j)), ...
                     'Color', 'blue', 'FontSize', 4, 'FontWeight', 'bold', 'HorizontalAlignment', 'right');
            end
        end
    end
    
    hold off;
    
    % 设置图形属性，包含所有误差指标信息
    title_str = sprintf('内阻%d - %s对比图\n%s: MAPE=%.2f%% RMSE=%.4f MAE=%.4f\n%s: MAPE=%.2f%% RMSE=%.4f MAE=%.4f', ...
                       channel, type_name, ...
                       dataset1, mape_set1, rmse_set1, mae_set1, ...
                       dataset2, mape_set2, rmse_set2, mae_set2);
    title(title_str, 'FontSize', 12, 'FontWeight', 'bold');
    xlabel('SOC', 'FontSize', 14);
    ylabel(sprintf('%s (Ω)', type_name), 'FontSize', 14);
    legend('Location', 'best', 'FontSize', 12);
    grid on;
    xlim([0 1]);
    xticks(0:0.1:1);
    xtickangle(45);
    set(gca, 'FontSize', 12);
    
    % 设置图形样式
    set(gca, 'Box', 'on');
    set(gca, 'LineWidth', 1);
    
    % 保存图片到指定文件夹
    filename = sprintf('内阻%d_%s_%s与%s对比.png', channel, type_name, dataset1, dataset2);
    filepath = fullfile(output_folder, filename);
    print(fig, filepath, '-dpng', '-r300');
    
    % 输出误差指标信息到命令窗口
    fprintf('已保存: %s\n', filename);
    fprintf('  %s: MAPE=%.2f%%, RMSE=%.4f, MAE=%.4f\n', dataset1, mape_set1, rmse_set1, mae_set1);
    fprintf('  %s: MAPE=%.2f%%, RMSE=%.4f, MAE=%.4f\n', dataset2, mape_set2, rmse_set2, mae_set2);
    
    close(fig);
end

function col_idx = get_pred_column_index(pred_var_names, channel, type_idx)
    % 根据通道和类型获取预测值列索引
    % type_idx: 1-充电, 2-放电, 3-平均
    
    type_keywords = {'充电', '放电', '平均'};
    type_keyword = type_keywords{type_idx};
    
    % 查找匹配的列名
    matching_indices = find(contains(pred_var_names, sprintf('Ch%d', channel)) & ...
                           contains(pred_var_names, type_keyword));
    
    if isempty(matching_indices)
        error('找不到通道%d的%s预测值列', channel, type_keyword);
    end
    
    col_idx = matching_indices(1);
end
