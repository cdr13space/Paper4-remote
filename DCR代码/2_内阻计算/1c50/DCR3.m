%% ============================================================================
%  四路电池欧姆内阻 R0 在线辨识（RLS，不去偏）
%  s 估计：OCVhat = c/d，经 EWMA 平滑；对每个 SOC 段取 OCVhat 段均值，做 WLS 得到稳定 s
%  三张图分别绘制：
%   A) Stat:           sqrt(sig2*P44)
%   B) Stat + ys:      sqrt(sig2*P44 + gamma^2*Var(s))   % 保守：忽略 Cov(b0,s)
%   C) Stat + ys + EIV: 在(B)半宽度外再加 |delta_EIV|, delta_EIV = e4'*(P*Sigma_npsi)*theta
%% ============================================================================

clc; clear; close all;

%% ========================= 数据读取（保持不变） =============================
path4 = "1c_new50_0902.xlsx";
data = readtable(path4, "VariableNamingRule", "preserve");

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

t = (0:length(Current_1)-1)';    
num_points   = length(t);
num_channels = 4;
fprintf('数据读取完成，数据长度: %d\n', num_points);

%% ========================= RLS 初始化（不变） ===============================
init_params = [
    3.333, 0.0006;   % ch1
    3.334, 0.00062;  % ch2
    3.333, 0.00062;  % ch3
    3.333, 0.00062   % ch4
];

theta   = zeros(6, num_points, num_channels);        % [a1;a2;c;b0;b1;b2]
P       = repmat(1E0 * eye(6), [1, 1, num_channels]);% 协方差矩阵
lambda  = 0.9999;                                    % 遗忘因子

% 记录
R0_record = nan(num_points, num_channels);           % 朴素中心 R0=-b0
a1_record = nan(num_points, num_channels);
a2_record = nan(num_points, num_channels);
c_record  = nan(num_points, num_channels);
b0_record = nan(num_points, num_channels);
b1_record = nan(num_points, num_channels);
b2_record = nan(num_points, num_channels);

%% ========================= 噪声/常数设定 ================================
sigma_U = 5e-3;  sigma_I = 10e-3;                 % 5 mV, 10 mA
Sigma_npsi = diag([sigma_U^2, sigma_U^2, 0, sigma_I^2, sigma_I^2, sigma_I^2]);
gamma_val  = 1.0;                                  % γ
z95 = 1.96;
e4 = [0;0;0;1;0;0];

% 创新方差 EWMA（估计 sig2）
sigma_eps2_EW   = zeros(1, num_channels);
sigma_eps2_hist = nan(num_points, num_channels);

% —— 误差带元素 —— 
SE_stat        = nan(num_points, num_channels);     % sqrt(sig2*P44)
SE_stat_ys     = nan(num_points, num_channels);     % + Var(s)
delta_EIV      = nan(num_points, num_channels);     % |e4'*(P*Sigma_npsi)*theta|
HW_stat_ys_EIV = nan(num_points, num_channels);     % 1.96*SE_stat_ys + |delta_EIV|

% —— OCVhat（c/d）的 EWMA 平滑及其方差的 EWMA 传播 —— 
OCVhat_raw   = nan(num_points, num_channels);
OCVhat_ewma  = nan(num_points, num_channels);
OCVvar_raw   = nan(num_points, num_channels);
OCVvar_ewma  = nan(num_points, num_channels);
alpha_ocv    = 0.05;               % OCVhat 平滑系数（可调：更小更稳）
d_eps        = 1e-4;               % d=1-a1-a2 的数值保护

%% ========================= 主循环：RLS + 基础统计量 =========================
fprintf('开始四路 R0 在线辨识（s 用 OCVhat 段均值回归）...\n');

for k = 1:num_points
    for ch = 1:num_channels
        I = Current_all(:, ch);
        V = Voltage_all(:, ch);

        if k > 3
            phi = [V(k-1), V(k-2), 1, I(k), I(k-1), I(k-2)]';
            yk  = V(k);

            % 创新
            err = yk - theta(:, k-1, ch).' * phi;

            % RLS 更新
            Lk = P(:, :, ch) * phi / (lambda + phi.' * P(:, :, ch) * phi);
            P(:, :, ch) = (P(:, :, ch) - Lk * (phi.' * P(:, :, ch))) / lambda;
            theta(:, k, ch) = theta(:, k-1, ch) + Lk * err;

            % 创新方差 EWMA
            sigma_eps2_EW(ch)     = lambda * sigma_eps2_EW(ch) + (1 - lambda) * (err)^2;
            sigma_eps2_hist(k,ch) = sigma_eps2_EW(ch);
        else
            theta(:, k, ch) = [0; 0; init_params(ch,1); init_params(ch,2); 0; 0];
        end

        % 参数提取
        a1 = theta(1, k, ch); a2 = theta(2, k, ch); c = theta(3, k, ch);
        b0 = theta(4, k, ch); b1 = theta(5, k, ch); b2 = theta(6, k, ch);
        R0_record(k, ch) = -b0;

        a1_record(k, ch) = a1; a2_record(k, ch) = a2; c_record(k, ch) = c;
        b0_record(k, ch) = b0; b1_record(k, ch) = b1; b2_record(k, ch) = b2;

        if k > 3
            % 1) 仅统计 SE（Stat）
            sig2 = max(sigma_eps2_hist(k, ch), 0);
            P44  = max(P(4,4,ch), 0);
            SE_stat(k, ch) = sqrt(sig2 * P44);

            % 2) EIV 一阶幅度（外层带用，不改变中心）
            M_ch = P(:, :, ch) * Sigma_npsi;
            delta_EIV(k, ch) = abs( e4' * (M_ch * theta(:, k, ch)) );

            % 3) OCVhat 原始值与一阶方差传播
            d = 1 - a1 - a2;
            if abs(d) > d_eps
                OCVhat_raw(k, ch) = c / d;

                % Var(OCVhat_raw) = (1/d^2)Var(c) + (c^2/d^4)Var(d) - 2c/d^3 Cov(c,d)
                alpha_scale = (1 - lambda) * sig2;   % 参数协方差缩放
                Var_c  = alpha_scale * P(3,3,ch);
                Var_d  = alpha_scale * ( P(1,1,ch) + P(2,2,ch) + 2*P(1,2,ch) );
                Cov_cd = alpha_scale * ( -P(1,3,ch) - P(2,3,ch) );
                var_ocv = (Var_c)/(d^2) + (c^2)*Var_d/(d^4) - 2*c*Cov_cd/(d^3);
                OCVvar_raw(k, ch) = max(var_ocv, 0);
            else
                OCVhat_raw(k, ch) = NaN;
                OCVvar_raw(k, ch) = NaN;
            end

            % 4) EWMA 平滑（避免 NaN 蔓延：若原始无效则保持上一次）
            if k == 4
                % 初始化 EWMA
                if isfinite(OCVhat_raw(k, ch))
                    OCVhat_ewma(k, ch) = OCVhat_raw(k, ch);
                    OCVvar_ewma(k, ch) = max(OCVvar_raw(k, ch), 1e-10);
                else
                    OCVhat_ewma(k, ch) = c;                    % 兜底
                    OCVvar_ewma(k, ch) = 1e-6;                 % 小方差兜底
                end
            else
                if isfinite(OCVhat_raw(k, ch))
                    OCVhat_ewma(k, ch) = (1 - alpha_ocv) * OCVhat_ewma(k-1, ch) + alpha_ocv * OCVhat_raw(k, ch);
                    % EWMA 方差传播：Var(ewma) = (1-a)^2 Var(prev) + a^2 Var(raw)
                    prev_var = OCVvar_ewma(k-1, ch); if ~isfinite(prev_var), prev_var = 1e-6; end
                    raw_var  = OCVvar_raw(k, ch);   if ~isfinite(raw_var),  raw_var  = prev_var; end
                    OCVvar_ewma(k, ch) = (1 - alpha_ocv)^2 * prev_var + (alpha_ocv^2) * raw_var;
                else
                    % 没有新观测，保持
                    OCVhat_ewma(k, ch) = OCVhat_ewma(k-1, ch);
                    OCVvar_ewma(k, ch) = OCVvar_ewma(k-1, ch);
                end
            end
        end
    end

    if mod(k, 10000) == 0
        fprintf('处理进度: %d/%d (%.1f%%)\n', k, num_points, k/num_points*100);
    end
end

fprintf('R0 在线辨识基础统计完成。开始构建 SOC 段并做段均值回归 s ...\n');

%% ========================= SOC 段定义（与你原逻辑一致） =====================
charge_segments = [64,73; 2739,2749; 5415,5423; 8090,8099; 10765,10774; 
    13441,13450; 16116,16125; 18791,18800; 21466,21475; 24142,24151; 
    26817,26826; 29492,29501; 32168,32177; 34843,34852; 37519,37527; 
    40194,40203] + 1;

discharge_segments = [13,22; 2688,2698; 5364,5373; 8039,8048; 10715,10724; 
    13390,13399; 16065,16074; 18740,18750; 21416,21425; 24091,24100; 
    26766,26775; 29442,29451; 32117,32127; 34792,34801; 37468,37477; 
    40143,40152] + 1;

soc_values = 0.95:-0.05:0.20;                  % 段的 SOC 标签
num_seg_c = size(charge_segments,1);
num_seg_d = size(discharge_segments,1);
num_seg   = min(num_seg_c, length(soc_values)); % 与原一致

% 把段合并（充/放各取前 num_seg 个）
segments = [charge_segments(1:num_seg,:); discharge_segments(1:num_seg,:)];
seg_soc  = [soc_values(1:num_seg)';         soc_values(1:num_seg)'];
num_all_segments = size(segments,1);

%% ========================= 段均值 OCV 与加权直线回归求 s =====================
s_global   = nan(1, num_channels);
s_var_glb  = nan(1, num_channels);

for ch = 1:num_channels
    y_seg = []; x_seg = []; w_seg = [];
    for i = 1:num_all_segments
        sidx = segments(i,1); eidx = segments(i,2);
        sidx = max(1, min(sidx, num_points));
        eidx = max(1, min(eidx, num_points));
        if eidx < sidx, continue; end

        y = OCVhat_ewma(sidx:eidx, ch);
        v = OCVvar_ewma(sidx:eidx, ch);

        valid = isfinite(y) & isfinite(v) & (v > 0);
        if nnz(valid) < 2, continue; end

        y_mean = mean(y(valid));
        % 段均值的方差近似：mean(var)/n
        v_mean = mean(v(valid)) / max(nnz(valid),1);
        w = 1 / max(v_mean, 1e-10);

        y_seg(end+1,1) = y_mean; %#ok<AGROW>
        x_seg(end+1,1) = seg_soc(i); %#ok<AGROW>
        w_seg(end+1,1) = w; %#ok<AGROW>
    end

    if numel(y_seg) >= 2
        W  = w_seg;
        Wsum = sum(W);
        xbar = sum(W .* x_seg) / Wsum;
        Sxx  = sum( W .* (x_seg - xbar).^2 );
        if Sxx > 1e-12
            s_hat = sum( W .* (x_seg - xbar) .* y_seg ) / Sxx; % WLS 斜率
            s_var = 1 / Sxx;                                   % 斜率方差
            s_global(ch)  = s_hat;
            s_var_glb(ch) = s_var;
        end
    end

    % —— 兜底：若段法不可用，用 b1/b2 比值法的鲁棒中位数 —— 
    if ~isfinite(s_global(ch))
        den1 = 1 - a1_record(:,ch);
        den2 = 1 - a1_record(:,ch) - a2_record(:,ch);
        s1 = -b1_record(:,ch) ./ (gamma_val * den1);
        s2 = -b2_record(:,ch) ./ (gamma_val * den2);
        good1 = isfinite(s1) & abs(den1) > d_eps;
        good2 = isfinite(s2) & abs(den2) > d_eps;
        s_pool = [s1(good1); s2(good2)];
        if ~isempty(s_pool)
            s_global(ch) = median(s_pool);   % 抗异常
            % 方差粗略估：样本方差/有效点数
            s_var_glb(ch) = var(s_pool,1) / max(numel(s_pool),1);
        else
            s_global(ch) = 0; 
            s_var_glb(ch) = 0.0;
        end
    end
end

% 把全局 s（与方差）展成时间序列用于误差带
s_record  = repmat(s_global, num_points, 1);
s_var_rec = repmat(s_var_glb, num_points, 1);

%% ========================= 误差带：三种 =============================
% A) Stat：仅统计
% SE_stat 已在主循环算好

% B) Stat + ys：把 s 的方差传播到 R0 带宽（保守忽略 Cov(b0,s)）
SE_stat_ys = sqrt( max( SE_stat.^2 + (gamma_val^2) * s_var_rec , 0 ) );

% C) Stat + ys + EIV：半宽度 = 1.96*SE_stat_ys + |delta_EIV|
HW_stat_ys_EIV = z95 * SE_stat_ys + delta_EIV;

%% ========================= 三张图分别绘制三种误差带 =========================
idx = (7:num_points)'; tplot = t(idx);
R0c = 1000 * R0_record(idx,:);      % 中心（mΩ）

% A) 仅统计 Stat
figure('Position',[120,120,1250,900]);
for ch = 1:num_channels
    subplot(2,2,ch); hold on; grid on;
    SEs = SE_stat(idx,ch);
    L   = 1000*(R0_record(idx,ch) - z95*SEs);
    U   = 1000*(R0_record(idx,ch) + z95*SEs);
    v = isfinite(L) & isfinite(U) & isfinite(R0c(:,ch));
    tv = tplot(v);
    if ~isempty(tv)
        xfill = [tv; flipud(tv)];
        yfill = [L(v); flipud(U(v))];
        p1 = fill(xfill, yfill, [0.85 0.95 0.85], 'LineStyle','none'); set(p1,'FaceAlpha',0.55);
        plot(tv, R0c(v,ch), 'k-', 'LineWidth', 1.8);
    end
    ylabel('R_0 (m\Omega)'); xlabel('时间 (s)');
    title(sprintf('通道 %d：R_0 误差带（Stat）', ch));
    legend('95% CI(Stat)','R_0中心','Location','best');
end

% B) Stat + ys
figure('Position',[140,140,1250,900]);
for ch = 1:num_channels
    subplot(2,2,ch); hold on; grid on;
    SEy = SE_stat_ys(idx,ch);
    L   = 1000*(R0_record(idx,ch) - z95*SEy);
    U   = 1000*(R0_record(idx,ch) + z95*SEy);
    v = isfinite(L) & isfinite(U) & isfinite(R0c(:,ch));
    tv = tplot(v);
    if ~isempty(tv)
        xfill = [tv; flipud(tv)];
        yfill = [L(v); flipud(U(v))];
        p2 = fill(xfill, yfill, [0.8 0.85 1.0], 'LineStyle','none'); set(p2,'FaceAlpha',0.45);
        plot(tv, R0c(v,ch), 'k-', 'LineWidth', 1.8);
    end
    ylabel('R_0 (m\Omega)'); xlabel('时间 (s)');
    title(sprintf('通道 %d：R_0 误差带（Stat + ys）', ch));
    legend('95% CI(Stat+ys)','R_0中心','Location','best');
end

% C) Stat + ys + EIV
figure('Position',[160,160,1250,900]);
for ch = 1:num_channels
    subplot(2,2,ch); hold on; grid on;
    HW = HW_stat_ys_EIV(idx,ch);
    L  = 1000*(R0_record(idx,ch)) - 1000*HW;
    U  = 1000*(R0_record(idx,ch)) + 1000*HW;
    v = isfinite(L) & isfinite(U) & isfinite(R0c(:,ch));
    tv = tplot(v);
    if ~isempty(tv)
        xfill = [tv; flipud(tv)];
        yfill = [L(v); flipud(U(v))];
        p3 = fill(xfill, yfill, [0.9 0.85 0.85], 'LineStyle','none'); set(p3,'FaceAlpha',0.35);
        plot(tv, R0c(v,ch), 'k-', 'LineWidth', 1.8);
    end
    ylabel('R_0 (m\Omega)'); xlabel('时间 (s)');
    title(sprintf('通道 %d：R_0 误差带（Stat + ys + EIV）', ch));
    legend('95% CI(Stat+ys+EIV)','R_0中心','Location','best');
end

% s 全局估计展示
figure('Position',[200,200,900,300]);
bar(1:num_channels, s_global); grid on;
xlabel('通道'); ylabel('s = dOCV/dSOC (V/pu)');
title('基于 OCV 段均值的全局 s 估计');

%% ========================= 导出结果（含三种CI与 s） ==========================
results_table = table( ...
    t, ...
    R0_record(:,1)*1000, R0_record(:,2)*1000, R0_record(:,3)*1000, R0_record(:,4)*1000, ...
    (R0_record(:,1)-z95*SE_stat(:,1))*1000, (R0_record(:,1)+z95*SE_stat(:,1))*1000, ...
    (R0_record(:,2)-z95*SE_stat(:,2))*1000, (R0_record(:,2)+z95*SE_stat(:,2))*1000, ...
    (R0_record(:,3)-z95*SE_stat(:,3))*1000, (R0_record(:,3)+z95*SE_stat(:,3))*1000, ...
    (R0_record(:,4)-z95*SE_stat(:,4))*1000, (R0_record(:,4)+z95*SE_stat(:,4))*1000, ...
    (R0_record(:,1)-z95*SE_stat_ys(:,1))*1000, (R0_record(:,1)+z95*SE_stat_ys(:,1))*1000, ...
    (R0_record(:,2)-z95*SE_stat_ys(:,2))*1000, (R0_record(:,2)+z95*SE_stat_ys(:,2))*1000, ...
    (R0_record(:,3)-z95*SE_stat_ys(:,3))*1000, (R0_record(:,3)+z95*SE_stat_ys(:,3))*1000, ...
    (R0_record(:,4)-z95*SE_stat_ys(:,4))*1000, (R0_record(:,4)+z95*SE_stat_ys(:,4))*1000, ...
    (R0_record(:,1))*1000 - (HW_stat_ys_EIV(:,1))*1000, (R0_record(:,1))*1000 + (HW_stat_ys_EIV(:,1))*1000, ...
    (R0_record(:,2))*1000 - (HW_stat_ys_EIV(:,2))*1000, (R0_record(:,2))*1000 + (HW_stat_ys_EIV(:,2))*1000, ...
    (R0_record(:,3))*1000 - (HW_stat_ys_EIV(:,3))*1000, (R0_record(:,3))*1000 + (HW_stat_ys_EIV(:,3))*1000, ...
    (R0_record(:,4))*1000 - (HW_stat_ys_EIV(:,4))*1000, (R0_record(:,4))*1000 + (HW_stat_ys_EIV(:,4))*1000, ...
    repmat(s_global(1),num_points,1), repmat(s_global(2),num_points,1), ...
    repmat(s_global(3),num_points,1), repmat(s_global(4),num_points,1), ...
    repmat(s_var_glb(1),num_points,1), repmat(s_var_glb(2),num_points,1), ...
    repmat(s_var_glb(3),num_points,1), repmat(s_var_glb(4),num_points,1), ...
    'VariableNames', {'Time_s', ...
        'R0_Ch1_mOhm','R0_Ch2_mOhm','R0_Ch3_mOhm','R0_Ch4_mOhm', ...
        'CI_Stat_L_Ch1','CI_Stat_U_Ch1','CI_Stat_L_Ch2','CI_Stat_U_Ch2', ...
        'CI_Stat_L_Ch3','CI_Stat_U_Ch3','CI_Stat_L_Ch4','CI_Stat_U_Ch4', ...
        'CI_StatYs_L_Ch1','CI_StatYs_U_Ch1','CI_StatYs_L_Ch2','CI_StatYs_U_Ch2', ...
        'CI_StatYs_L_Ch3','CI_StatYs_U_Ch3','CI_StatYs_L_Ch4','CI_StatYs_U_Ch4', ...
        'CI_StatYsEIV_L_Ch1','CI_StatYsEIV_U_Ch1','CI_StatYsEIV_L_Ch2','CI_StatYsEIV_U_Ch2', ...
        'CI_StatYsEIV_L_Ch3','CI_StatYsEIV_U_Ch3','CI_StatYsEIV_L_Ch4','CI_StatYsEIV_U_Ch4', ...
        's_Ch1','s_Ch2','s_Ch3','s_Ch4', ...
        'sVar_Ch1','sVar_Ch2','sVar_Ch3','sVar_Ch4' } );

output_path = "四路内阻辨识结果_OCV段均值s_误差带_分图.xlsx";
writetable(results_table, output_path);
fprintf('\n结果已保存到: %s\n', output_path);
