%% ============================================================================
clc, clear, close all;
%% 四路数据读取部分
path4 = "1c_new50_0902.xlsx";
if ~isfile(path4)
    fprintf('错误: 输入数据文件 "%s" 不存在。\n', path4);
    return;
end
data = readtable(path4, "VariableNamingRule", "preserve");

% 提取四路电流电压数据（保持你的映射不变）
Current_1 = data.("电流2");
Voltage_1 = data.("电压1");
Current_2 = data.("电流2");
Voltage_2 = data.("电压2");
Current_3 = data.("电流3");
Voltage_3 = data.("电压3");
Current_4 = data.("电流4");
Voltage_4 = data.("电压4");

Current_all = [Current_1, Current_2, Current_3, Current_4];
Voltage_all = [Voltage_1, Voltage_2, Voltage_3, Voltage_4];

t = (0:length(Current_1)-1)';    % 时间索引
num_points   = length(t);
num_channels = 4;
fprintf('数据读取完成，数据长度: %d\n', num_points);

%% ============================================================================
%% 物理参数与噪声设置（容量150Ah；如采样周期非1s，请改 Ts）
%% ============================================================================
Ts      = 1.0;       % 采样周期(秒) —— 按你的数据实际改
Cn_Ah   = 150;       % 你的电池容量 150 Ah
eta     = 1.0;       % 库仑效率（近似 1）
gamma_val = eta * Ts / (3600 * Cn_Ah);   % γ = η Ts / (3600 Cn)

sigma_U = 5e-3;      % 电压噪声 5 mV
sigma_I = 10e-3;     % 电流噪声 10 mA
Sigma_npsi = diag([sigma_U^2, sigma_U^2, 0, sigma_I^2, sigma_I^2, sigma_I^2]); % 回归量噪声协方差

%% ============================================================================
%% === 新增：读取 OCV 回路并构造 s(z)（充/放两条分支） ===
%% ============================================================================
ocv_file = "OCV_Loop.xlsx";
if ~isfile(ocv_file)
    error('未找到 OCV 表: %s（请放到当前工作目录）', ocv_file);
end

% 自动识别 sheet：'0-100' 视为充电，其余第一张视为放电
snames = sheetnames(ocv_file);
idx_charge = find(strcmpi(snames,'0-100'), 1);
if isempty(idx_charge)
    error('OCV 表缺少 "0-100" sheet（充电分支）。');
end
idx_discharge = find(~strcmpi(snames,'0-100'), 1);
if isempty(idx_discharge)
    error('OCV 表未找到放电分支（除 "0-100" 外的另一张 sheet）。');
end

T_chg = readtable(ocv_file, "Sheet", snames{idx_charge}, "VariableNamingRule","preserve");
T_dis = readtable(ocv_file, "Sheet", snames{idx_discharge}, "VariableNamingRule","preserve");
% 识别 SOC/OCV 两列（优先常见名；否则自动）
[z_ch,  U_ch]  = pick_soc_ocv(T_chg);
[z_dis, U_dis] = pick_soc_ocv(T_dis);

% 排序去重
[z_ch,  iu] = unique(z_ch);   U_ch  = U_ch(iu);
[z_dis, iu] = unique(z_dis);  U_dis = U_dis(iu);

% 构造致密栅格与斜率函数（pchip + 数值微分）
z_grid = linspace(0,1,1001);
Uch_grid  = interp1(z_ch,  U_ch,  z_grid, 'linear','extrap');
Udis_grid = interp1(z_dis, U_dis, z_grid, 'linear','extrap');

dz = z_grid(2)-z_grid(1);
s_chg_grid  = gradient(Uch_grid,  dz);
s_dis_grid  = gradient(Udis_grid, dz);

% 函数句柄：给任意 z 返回对应分支的 s(z)
s_charge_fun    = @(z) interp1(z_grid, s_chg_grid,  min(max(z,0),1), 'linear','extrap');
s_discharge_fun = @(z) interp1(z_grid, s_dis_grid, min(max(z,0),1), 'linear','extrap');

%% ============================================================================
%% RLS 初始化（保持原结构）
%% ============================================================================
init_params = [
    3.333, 0.0006;
    3.334, 0.00062;
    3.333, 0.00062;
    3.333, 0.00062
];
fprintf('四路初始化参数设置完成:\n');
for ch = 1:num_channels
    fprintf('通道%d: 电压=%.3f V, 内阻=%.6f Ω\n', ch, init_params(ch,1), init_params(ch,2));
end

theta  = zeros(6, num_points, num_channels);
P      = repmat(eye(6), [1, 1, num_channels]);
lambda = 0.9999;

R0_record   = zeros(num_points, num_channels);
a1_record = zeros(num_points, num_channels);
a2_record = zeros(num_points, num_channels);
a3_record = zeros(num_points, num_channels);
a4_record = zeros(num_points, num_channels);
a5_record = zeros(num_points, num_channels);
a6_record = zeros(num_points, num_channels);

% 残差方差 EWMA 与 SE
beta_EWMA   = 0.02;
sigma2_EWMA = 1e-6 * ones(num_channels,1);
SE_record   = nan(num_points, num_channels);
P44_record  = nan(num_points, num_channels);
res_record  = nan(num_points, num_channels);

% === 新增：校正后的中心/误差带，s估计，δ_noise 记录 ===
R0_corr_record   = nan(num_points, num_channels);
R0_corr_CI_low   = nan(num_points, num_channels);
R0_corr_CI_high  = nan(num_points, num_channels);
s_hat_record     = nan(num_points, num_channels);
delta_noise_rec  = nan(num_points, num_channels);

%% === 新增：库仑计 SOC（供选分支与取 s(z)） ===
SOC_cc = nan(num_points, num_channels);
z0_default = 0.80;                       % 若无已知初值，给个中高 SOC 起点
SOC_cc(1,:) = z0_default;
for ch = 1:num_channels
    for k = 2:num_points
        SOC_cc(k,ch) = min(max(SOC_cc(k-1,ch) - gamma_val * Current_all(k,ch), 0), 1);
    end
end

%% ============================================================================
%% 主循环：四路 RLS（改用 OCV 表得到的 s(z)）
%% ============================================================================
fprintf('开始四路R0在线参数辨识（用OCV表实时 s(z) + 噪声一阶校正）...\n');
e4 = [0;0;0;1;0;0];

for k = 1:num_points
    for ch = 1:num_channels
        Current = Current_all(:, ch);
        Voltage = Voltage_all(:, ch);

        if k > 3
            phi = [Voltage(k-1); Voltage(k-2); 1; Current(k); Current(k-1); Current(k-2)];
            y_k = Voltage(k);

            % RLS
            eps_k = y_k - theta(:, k-1, ch)' * phi;
            L_k   = P(:, :, ch) * phi / (lambda + phi' * P(:, :, ch) * phi);
            P(:, :, ch) = (P(:, :, ch) - L_k * phi' * P(:, :, ch)) / lambda;
            theta(:, k, ch) = theta(:, k-1, ch) + L_k * eps_k;

            % 残差方差 EWMA 与 SE
            sigma2_EWMA(ch) = (1 - beta_EWMA) * sigma2_EWMA(ch) + beta_EWMA * (eps_k^2);
            P44_record(k, ch) = P(4,4,ch);
            SE_record(k, ch)  = sqrt(max(sigma2_EWMA(ch), eps) * max(P44_record(k, ch), eps));
            res_record(k, ch) = eps_k;

            % === 新增：从 OCV 表取 s(z)（按电流方向选分支；放电为正）===
            z_now = SOC_cc(k,ch);
            if Current_all(k,ch) >= 0       % 放电 => 用放电主曲线
                s_k = s_discharge_fun(z_now);
            else                              % 充电 => 用充电主曲线
                s_k = s_charge_fun(z_now);
            end
            s_hat_record(k,ch) = s_k;

            % === 新增：EIV 一阶偏差校正（电压/电流噪声）===
            delta_noise = e4' * (P(:,:,ch) * Sigma_npsi * theta(:,k,ch));
            delta_noise_rec(k,ch) = delta_noise;

            % === 新增：校正后的欧姆内阻中心 ===
            R0_corr_record(k,ch) = -theta(4,k,ch) - gamma_val * s_k - delta_noise;

            % 校正后的 95% 误差带（用相同 SE；中心换为校正值）
            SE_cal = SE_record(k,ch);
            R0_corr_CI_low(k,ch)  = (R0_corr_record(k,ch) - 1.96*SE_cal) * 1000;
            R0_corr_CI_high(k,ch) = (R0_corr_record(k,ch) + 1.96*SE_cal) * 1000;

        else
            theta(:, k, ch) = [0; 0; init_params(ch,1); init_params(ch,2); 0; 0];
            P44_record(k, ch) = P(4,4,ch);
            SE_record(k, ch)  = sqrt(max(sigma2_EWMA(ch), eps) * max(P44_record(k, ch), eps));
            res_record(k, ch) = NaN;
        end

        % 记录朴素 R0 与参数
        R0_record(k, ch) = -theta(4, k, ch);
        a1_record(k, ch) = theta(1, k, ch);
        a2_record(k, ch) = theta(2, k, ch);
        a3_record(k, ch) = theta(3, k, ch);
        a4_record(k, ch) = theta(4, k, ch);
        a5_record(k, ch) = theta(5, k, ch);
        a6_record(k, ch) = theta(6, k, ch);
    end

    if mod(k, 10000) == 0
        fprintf('处理进度: %d/%d (%.1f%%)\n', k, num_points, k/num_points*100);
    end
end
fprintf('四路R0在线参数辨识完成!\n');

%% ============================================================================
%% SOC 计算（原有 SOC 段落留用；另导出 SOC_cc 供参考）
%% ============================================================================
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
    end_idx   = charge_segments(i, 2);
    if start_idx <= num_points && end_idx <= num_points
        SOC(start_idx:end_idx) = soc_values(i);
    end
end
for i = 1:min(size(discharge_segments, 1), num_segments)
    start_idx = discharge_segments(i, 1);
    end_idx   = discharge_segments(i, 2);
    if start_idx <= num_points && end_idx <= num_points
        SOC(start_idx:end_idx) = soc_values(i);
    end
end

%% ============================================================================
%% 结果显示（增加校正后的曲线）
%% ============================================================================
fprintf('\n=== 四路最终欧姆内阻（末样本） ===\n');
for ch = 1:num_channels
    fprintf(['通道%d: 朴素 %.6f Ω (%.2f mΩ) ; ',...
             '校正中心 %.6f Ω (%.2f mΩ)\n'], ...
        ch, R0_record(end, ch), R0_record(end, ch)*1000, ...
        R0_corr_record(end, ch), R0_corr_record(end, ch)*1000);
end

figure('Position', [100, 100, 1200, 800]);
subplot(2,2,1); plot(t, Current_all, 'LineWidth', 1.2);
ylabel('电流 (A)'); title('四路电流数据'); legend('通道1','通道2','通道3','通道4'); grid on;
subplot(2,2,2); plot(t, Voltage_all, 'LineWidth', 1.2);
ylabel('电压 (V)'); title('四路电压数据'); legend('通道1','通道2','通道3','通道4'); grid on;
subplot(2,2,3:4); hold on; grid on;
plot(t(max(7,1):end), R0_record(max(7,1):end,:)*1000, 'LineWidth', 1.8);
plot(t(max(7,1):end), R0_corr_record(max(7,1):end,:)*1000, '--', 'LineWidth', 2.0);
ylabel('R_0 (m\Omega)'); xlabel('时间 (samples)');
title('朴素 vs 校正 欧姆内阻'); legend('朴素Ch1','朴素Ch2','朴素Ch3','朴素Ch4', ...
    '校正Ch1','校正Ch2','校正Ch3','校正Ch4','Location','best');

%% ============================================================================
%% 导出结果（包含校正中心 / 误差带 / s(z) / SOC_cc）
%% ============================================================================
results_table = table( ...
    t, ...
    R0_record(:,1)*1000, R0_record(:,2)*1000, R0_record(:,3)*1000, R0_record(:,4)*1000, ...
    R0_corr_record(:,1)*1000, R0_corr_record(:,2)*1000, R0_corr_record(:,3)*1000, R0_corr_record(:,4)*1000, ...
    R0_corr_CI_low(:,1), R0_corr_CI_high(:,1), ...
    R0_corr_CI_low(:,2), R0_corr_CI_high(:,2), ...
    R0_corr_CI_low(:,3), R0_corr_CI_high(:,3), ...
    R0_corr_CI_low(:,4), R0_corr_CI_high(:,4), ...
    s_hat_record(:,1), s_hat_record(:,2), s_hat_record(:,3), s_hat_record(:,4), ...
    SOC, SOC_cc(:,1), SOC_cc(:,2), SOC_cc(:,3), SOC_cc(:,4), ...
    'VariableNames', {'Time_s', ...
        'R0_naive_Ch1_mOhm','R0_naive_Ch2_mOhm','R0_naive_Ch3_mOhm','R0_naive_Ch4_mOhm', ...
        'R0_corr_Ch1_mOhm','R0_corr_Ch2_mOhm','R0_corr_Ch3_mOhm','R0_corr_Ch4_mOhm', ...
        'R0corr_CI_L_Ch1_mOhm','R0corr_CI_U_Ch1_mOhm', ...
        'R0corr_CI_L_Ch2_mOhm','R0corr_CI_U_Ch2_mOhm', ...
        'R0corr_CI_L_Ch3_mOhm','R0corr_CI_U_Ch3_mOhm', ...
        'R0corr_CI_L_Ch4_mOhm','R0corr_CI_U_Ch4_mOhm', ...
        's_hat_Ch1','s_hat_Ch2','s_hat_Ch3','s_hat_Ch4', ...
        'SOC_label','SOCcc_Ch1','SOCcc_Ch2','SOCcc_Ch3','SOCcc_Ch4'} );

output_path = "四路内阻辨识结果_new.xlsx";
try
    writetable(results_table, output_path);
    fprintf('\n结果已保存到: %s\n', output_path);
catch ME
    fprintf('\n警告: 无法保存结果文件 "%s"。\n错误信息: %s\n', output_path, ME.message);
end

%% ============================================================================
%% -------------------- 局部辅助函数：从表识别SOC/OCV列 -----------------------
function [z_vec, U_vec] = local_pick_soc_ocv(T)
    % 选出最可能的 SOC 列（数值、范围在 [0,1]、近似单调）
    vn = T.Properties.VariableNames;
    candidates = [];
    for i = 1:numel(vn)
        col = T.(vn{i});
        if isnumeric(col)
            x = col(:);
            finite_mask = isfinite(x);
            if nnz(finite_mask) >= 5
                xs = x(finite_mask);
                if all(xs >= -1e-6 & xs <= 1+1e-6)  % 近似在 [0,1]
                    % 粗略单调性检验：相关系数接近 ±1
                    if abs(corr((1:numel(xs))', xs, 'rows','complete')) > 0.7
                        candidates(end+1) = i; %#ok<AGROW>
                    end
                end
            end
        end
    end
    if isempty(candidates)
        error('无法在该 sheet 中识别 SOC 列，请检查表格格式。');
    end
    soc_col = candidates(1);

    % 选一个不同于 SOC 的数值列作为 OCV
    ocv_col = [];
    for i = 1:numel(vn)
        if i==soc_col, continue; end
        col = T.(vn{i});
        if isnumeric(col)
            ocv_col = i; break;
        end
    end
    if isempty(ocv_col)
        error('无法在该 sheet 中识别 OCV 列，请检查表格格式。');
    end

    z_vec = T.(vn{socc_ol});
    U_vec = T.(vn{ocv_col});
    z_vec = z_vec(:); U_vec = U_vec(:);
end
function [z, U] = pick_soc_ocv(T)
% 从表 T 中找出 SOC 列和 OCV 列：
% 1) 先按常见列名匹配；2) 匹配不到则自动识别

    vn = T.Properties.VariableNames;

    % ----- (1) 优先：常见列名 -----
    soc_names = lower({'SOC','SoC','soc','StateOfCharge','state_of_charge','z','Z'});
    ocv_names = lower({'OCV','ocv','Uoc','UOCV','OpenCircuitVoltage','open_circuit_voltage','U','Voltage','电压','开路电压'});

    lowvn = lower(vn);
    sIdx = find(ismember(lowvn, soc_names), 1);
    oIdx = find(ismember(lowvn, ocv_names), 1);

    % 若命名抓到了，直接用
    if ~isempty(sIdx) && ~isempty(oIdx) && isnumeric(T.(vn{sIdx})) && isnumeric(T.(vn{oIdx}))
        z = T.(vn{sIdx}); U = T.(vn{oIdx});
        [z,U] = sanitize_soc_ocv(z,U);
        return;
    end

    % ----- (2) 自动识别 -----
    % 找出数值列
    numCols = [];
    for i = 1:numel(vn)
        if isnumeric(T.(vn{i})), numCols(end+1) = i; end %#ok<AGROW>
    end
    if numel(numCols) < 2
        error('OCV sheet 至少需要两列数值（SOC 与 OCV）。');
    end

    % 选择 SOC 列：在 [0,1] 或 [0,100]、近似单调 的列
    bestScore = -Inf; sIdx = NaN;
    for i = numCols
        x = T.(vn{i}); x = x(:); x = x(isfinite(x));
        if isempty(x), continue; end
        frac01   = mean(x>=0 & x<=1);
        frac0100 = mean(x>=0 & x<=100);
        mono     = abs(corr((1:numel(x))', x, 'rows','pairwise')); % 趋势单调性
        score    = frac01 + 0.5*frac0100 + 0.3*mono;                % 简单打分
        if score > bestScore
            bestScore = score; sIdx = i;
        end
    end
    if isnan(sIdx)
        error('自动识别失败：未找到满足范围/单调性的 SOC 列。');
    end

    % 选择 OCV 列：除 SOC 列外，数值范围最大的列
    cand = setdiff(numCols, sIdx);
    rngVals = zeros(numel(cand),1);
    for k = 1:numel(cand)
        x = T.(vn{cand(k)}); x = x(:); x = x(isfinite(x));
        if isempty(x), rngVals(k)=0; else rngVals(k) = max(x)-min(x); end
    end
    [~,kmax] = max(rngVals);
    oIdx = cand(kmax);

    z = T.(vn{sIdx}); U = T.(vn{oIdx});
    [z,U] = sanitize_soc_ocv(z,U);
end

function [z,U] = sanitize_soc_ocv(z,U)
% 清洗：去 NaN、转列向量、SOC 归一化（0..100 -> 0..1）
    z = z(:); U = U(:);
    m = isfinite(z) & isfinite(U);
    z = z(m); U = U(m);

    if isempty(z) || isempty(U)
        error('OCV 表数据为空或全是 NaN。');
    end
    if max(z) > 1.5 && max(z) <= 100.5
        z = z / 100;  % 0..100 -> 0..1
    end
end