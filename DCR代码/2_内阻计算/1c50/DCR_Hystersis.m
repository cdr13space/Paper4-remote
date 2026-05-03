%% =========================================================================
% 你的原始读数部分保持不变
% clc, clear, close all;

%% -------------------- 数据读取 --------------------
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

%% -------------------- RLS 初始化 --------------------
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

theta  = zeros(6, num_points, num_channels);    % [V(k-1) V(k-2) 1 I(k) I(k-1) I(k-2)]
P      = repmat(1e0*eye(6), [1,1,num_channels]);
lambda = 0.9999;

R0_record = zeros(num_points, num_channels);
a1_record = zeros(num_points, num_channels);
a2_record = zeros(num_points, num_channels);
a3_record = zeros(num_points, num_channels);
a4_record = zeros(num_points, num_channels);
a5_record = zeros(num_points, num_channels);
a6_record = zeros(num_points, num_channels);

%% -------------------- 误差带：Young-ISS + CRLB --------------------
Nwin = 400;                   % 滑窗长度（可按采样频率调整）
beta_EWMA = 0.02;             % 残差方差 EWMA 系数
sigma2_EWMA = 1e-6*ones(num_channels,1);

% 若提供传感器噪声（可按需改/关闭）
use_sensor_noise = true;
sigmaU = 5e-3;                % 5 mV
sigmaI = 10e-3;               % 10 mA

% 为效率：保存窗口内 phi、以及 Σ_k、q_k 的滑动量
phi_hist  = cell(1,num_channels);
Sigma_win = cell(1,num_channels);
q_hist    = cell(1,num_channels);
for ch=1:num_channels
    phi_hist{ch}  = zeros(6, Nwin);
    Sigma_win{ch} = zeros(6,6);
    q_hist{ch}    = zeros(Nwin,1);
end

rhoY_lo = nan(num_points, num_channels);   % Young-ISS 下界（下带）
rhoY_hi = nan(num_points, num_channels);   % Young-ISS 上界（上带）
rhoC_lo = nan(num_points, num_channels);   % CRLB 下界
rhoC_hi = nan(num_points, num_channels);   % CRLB 上界

%% -------------------- 主循环：RLS + 误差带 --------------------
fprintf('开始四路R0在线参数辨识（RLS+误差带）...\n');
for k = 1:num_points
    for ch = 1:num_channels
        Current = Current_all(:, ch);
        Voltage = Voltage_all(:, ch);

        if k > 3
            % 回归向量与观测
            phi = [Voltage(k-1); Voltage(k-2); 1; Current(k); Current(k-1); Current(k-2)];
            yk  = Voltage(k);

            % 预测误差
            eps_k = yk - (theta(:,k-1,ch)' * phi);

            % RLS 增益与更新
            Pphi = P(:,:,ch) * phi;
            qk   = phi' * Pphi;                              % q_k = phi' P_{k-1} phi
            Lk   = Pphi / (lambda + qk);
            P(:,:,ch)     = (P(:,:,ch) - Lk * phi' * P(:,:,ch)) / lambda;
            theta(:,k,ch) = theta(:,k-1,ch) + Lk * eps_k;

            % --------- 残差方差（EWMA）+ 物理噪声合并 ----------
            sigma2_EWMA(ch) = (1-beta_EWMA)*sigma2_EWMA(ch) + beta_EWMA*(eps_k^2);

            if use_sensor_noise
                R0_now = max(1e-9, -theta(4,k,ch));          % 当前 R0 估计（>=0）
                sigma2_phy = sigmaU^2 + (R0_now^2) * sigmaI^2;  % 简化物理模型
                sigma2_use = max(sigma2_EWMA(ch), sigma2_phy);  % 保守
            else
                sigma2_use = sigma2_EWMA(ch);
            end

            % --------- 维护滑窗的 Σ_k 与 q_k 最大值 ----------
            idx = mod(k-1, Nwin) + 1;
            old_phi = phi_hist{ch}(:, idx);
            % 滑窗更新 Σ_k
            Sigma_win{ch} = Sigma_win{ch} - (old_phi*old_phi.') + (phi*phi.');
            phi_hist{ch}(:, idx) = phi;
            q_hist{ch}(idx) = qk;

            % 只有当窗口满了才开始画带
            if k >= Nwin
                % α_k = λ_min(Σ_k)
                S = Sigma_win{ch};
                % 数值保护：对称化
                S = (S+S')/2;
                eigvals = eig(S);
                alpha_k = max(min(eigvals), 1e-12);

                % \bar{q}_k = max q_i in window
                qbar = max(q_hist{ch});

                % \bar{σ}_v^2: 用 EWMA 近似窗口均值
                sig2_bar = sigma2_use;   % 若要更“严格”，可改为 mean(residual^2 over window)

                % --------- Young-ISS 半径（最优 η*） ----------
                factor = 1 + sqrt(1 + qbar / lambda);          % 1 + sqrt(1 + qbar/λ)
                rhoY   = factor * sqrt( sig2_bar / alpha_k );  % 参数范数上界
                % 投影到 R0 分量（|e4' x| <= ||x||）
                rhoY_R0 = rhoY;

                % --------- CRLB 风格半径 ----------
                % 逆阵数值保护：若病态，添加极小 Tikhonov 正则
                Sinv = pinv(S + 1e-12*eye(6));
                var_R0 = sig2_bar * Sinv(4,4);
                rhoC_R0 = 1.96 * sqrt(max(var_R0, 0));

                % 保存上下带（mΩ）
                R0_hat_mOhm = (-theta(4,k,ch))*1000;
                rhoY_lo(k,ch) = (R0_hat_mOhm - rhoY_R0*1000);
                rhoY_hi(k,ch) = (R0_hat_mOhm + rhoY_R0*1000);
                rhoC_lo(k,ch) = (R0_hat_mOhm - rhoC_R0*1000);
                rhoC_hi(k,ch) = (R0_hat_mOhm + rhoC_R0*1000);
            end

        else
            theta(:,k,ch) = [0; 0; init_params(ch,1); init_params(ch,2); 0; 0];
        end

        % 记录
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

%% -------------------- SOC（保持你的原逻辑） --------------------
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
    start_idx = charge_segments(i, 1); end_idx = charge_segments(i, 2);
    if start_idx <= num_points && end_idx <= num_points
        SOC(start_idx:end_idx) = soc_values(i);
    end
end
for i = 1:min(size(discharge_segments, 1), num_segments)
    start_idx = discharge_segments(i, 1); end_idx = discharge_segments(i, 2);
    if start_idx <= num_points && end_idx <= num_points
        SOC(start_idx:end_idx) = soc_values(i);
    end
end

%% -------------------- 结果打印与可视化 --------------------
fprintf('\n=== 四路最终内阻值 ===\n');
for ch = 1:num_channels
    fprintf('通道%d: %.6f Ω (%.3f mΩ)\n', ch, R0_record(end, ch), R0_record(end, ch)*1000);
end

figure('Position', [100, 100, 1200, 800]);
subplot(2,2,1); plot(t, Current_all, 'LineWidth', 1.2);
ylabel('电流 (A)'); title('四路电流数据');
legend('通道1', '通道2', '通道3', '通道4', 'Location', 'best'); grid on;

subplot(2,2,2); plot(t, Voltage_all, 'LineWidth', 1.2);
ylabel('电压 (V)'); title('四路电压数据');
legend('通道1', '通道2', '通道3', '通道4', 'Location', 'best'); grid on;

subplot(2,2,3:4);
plot(t(max(7,1):end), R0_record(max(7,1):end,:)*1000, 'LineWidth', 2);
ylabel('内阻 R_0 (mΩ)'); xlabel('时间 (样本)');
title('四路在线辨识内阻'); legend('通道1','通道2','通道3','通道4','Location','best'); grid on;

% —— 每个通道：R0 + 两条误差带（Young-ISS 与 CRLB）
for ch = 1:num_channels
    figure('Name', sprintf('Channel %d: R0 & Error Bands', ch), 'Position', [120+250*(ch-1), 120, 720, 420]);
    hold on; grid on; box on;
    R0_mOhm = R0_record(:,ch)*1000;
    plot(t, R0_mOhm, 'k-', 'LineWidth', 1.4, 'DisplayName','R_0估计');

    if any(~isnan(rhoY_lo(:,ch)))
        fill([t; flipud(t)], [rhoY_lo(:,ch); flipud(rhoY_hi(:,ch))], ...
             [0.85 0.90 1.00], 'EdgeColor','none', 'FaceAlpha',0.45, 'DisplayName','Young-ISS带');
    end
    if any(~isnan(rhoC_lo(:,ch)))
        fill([t; flipud(t)], [rhoC_lo(:,ch); flipud(rhoC_hi(:,ch))], ...
             [0.95 0.85 0.85], 'EdgeColor','none', 'FaceAlpha',0.35, 'DisplayName','CRLB带');
    end
    xlabel('时间 (样本)'); ylabel('R_0 (mΩ)');
    title(sprintf('通道 %d：R_0 估计与误差带', ch));
    legend('Location','best');
end

figure; hold on
plot(t(7:end), a1_record(7:end,:), 'LineWidth', 2);
plot(t(7:end), a2_record(7:end,:), 'LineWidth', 2);
plot(t(7:end), a3_record(7:end,:), 'LineWidth', 2);
plot(t(7:end), a4_record(7:end,:), 'LineWidth', 2);
plot(t(7:end), a5_record(7:end,:), 'LineWidth', 2);
plot(t(7:end), a6_record(7:end,:), 'LineWidth', 2);
legend('1','2','3','4','5','6','Location','best'); title('参数轨迹'); grid on;

% 保存结果（包含SOC与两种误差带）
results_table = table(t, ...
    R0_record(:,1)*1000, R0_record(:,2)*1000, R0_record(:,3)*1000, R0_record(:,4)*1000, SOC, ...
    rhoY_lo(:,1), rhoY_hi(:,1), rhoY_lo(:,2), rhoY_hi(:,2), rhoY_lo(:,3), rhoY_hi(:,3), rhoY_lo(:,4), rhoY_hi(:,4), ...
    rhoC_lo(:,1), rhoC_hi(:,1), rhoC_lo(:,2), rhoC_hi(:,2), rhoC_lo(:,3), rhoC_hi(:,3), rhoC_lo(:,4), rhoC_hi(:,4), ...
    'VariableNames', {'Time_s','R0_Ch1_mOhm','R0_Ch2_mOhm','R0_Ch3_mOhm','R0_Ch4_mOhm','SOC', ...
                      'Young_lo_Ch1','Young_hi_Ch1','Young_lo_Ch2','Young_hi_Ch2', ...
                      'Young_lo_Ch3','Young_hi_Ch3','Young_lo_Ch4','Young_hi_Ch4', ...
                      'CRLB_lo_Ch1','CRLB_hi_Ch1','CRLB_lo_Ch2','CRLB_hi_Ch2', ...
                      'CRLB_lo_Ch3','CRLB_hi_Ch3','CRLB_lo_Ch4','CRLB_hi_Ch4'});

output_path = "四路内阻辨识结果_new.xlsx";
writetable(results_table, output_path);
fprintf('\n结果已保存到: %s\n', output_path);
