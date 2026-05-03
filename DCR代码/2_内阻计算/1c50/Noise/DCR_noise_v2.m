%% ============================================================================
clc, clear, close all;

%% -------------------- 数据读取：单通道 --------------------
path4 = "../1c_new50_0902.xlsx";
data = readtable(path4, "VariableNamingRule", "preserve");

V_raw = data.("电压1");
I_raw = data.("电流2");

% 清理缺测（避免 NaN 进入回归量/Σ）
Voltage_all = fillmissing(V_raw(:),'linear','EndValues','nearest');
Current_all = fillmissing(I_raw(:),'linear','EndValues','nearest');

t = (0:length(Voltage_all)-1)';    
num_points = length(t);
fprintf('数据读取完成，数据长度: %d\n', num_points);

%% -------------------- RLS 初始化（单通道） --------------------
init_params = [3.333, 0.0006];     % [OCV, R0]
theta  = zeros(6, num_points);     % [V(k-1) V(k-2) 1 I(k) I(k-1) I(k-2)]
P      = eye(6);
lambda = 0.9999;

R0_record = zeros(num_points,1);

%% -------------------- 主循环：纯 RLS --------------------
for k = 1:num_points
    V = Voltage_all; I = Current_all;

    if k > 3
        phi = [V(k-1); V(k-2); 1; I(k); I(k-1); I(k-2)];
        y_k = V(k);

        eps_k = y_k - theta(:,k-1)'*phi;

        Pphi = P*phi;
        L_k  = Pphi / (lambda + phi'*Pphi);
        P    = (P - L_k*phi'*P) / lambda;
        theta(:,k) = theta(:,k-1) + L_k*eps_k;
    else
        theta(:,k) = [0;0;init_params(1);init_params(2);0;0];
    end

    R0_record(k) = -theta(4,k);
end
fprintf('R0 在线参数辨识完成!\n');

%% -------------------- 仅电压测量误差 ⇒ 95%% 误差带（不去偏中心） --------------------
sigmaU_list = [5e-3, 10e-3, 20e-3];             % 5/10/20 mV
Nwin = min(400, num_points-5);                  % 自适应窗长
Nmin = max(60, 6);                               % 最小有效窗长（避免早期 NaN）

PhiBuf = NaN(6, Nwin);                           % 用 NaN 标记未填列
vol_lo = NaN(num_points, numel(sigmaU_list));
vol_hi = NaN(num_points, numel(sigmaU_list));

for k = 1:num_points
    if k > 3
        phi_k = [Voltage_all(k-1); Voltage_all(k-2); 1; Current_all(k); Current_all(k-1); Current_all(k-2)];
        idx   = mod(k-1, Nwin) + 1;
        PhiBuf(:, idx) = phi_k;                  % 写入环形缓冲

        % 只在积累了足够样本后才计算带
        if k >= Nmin
            valid = ~isnan(PhiBuf(1,:));         % 找到已填的列
            PhiV  = PhiBuf(:, valid);
            S     = PhiV * PhiV.';               % Σ_k = sum phi*phi'
            S     = (S + S.')/2;                 % 对称化
            Sinv  = pinv(S + 1e-12*eye(6));      % 稳健逆

            R0_hat_mOhm = R0_record(k)*1000;
            for jj = 1:numel(sigmaU_list)
                sigmaU = sigmaU_list(jj);
                var_R0 = sigmaU^2 * Sinv(4,4);           % 仅电压噪声
                sd_R0  = sqrt(max(var_R0, 0));
                band   = 1.96 * sd_R0 * 1000;            % (mΩ)

                vol_lo(k,jj) = R0_hat_mOhm - band;
                vol_hi(k,jj) = R0_hat_mOhm + band;
            end
        end
    end
end



%% -------------------- （可选）电压加噪验证 --------------------
rng(42,'twister');
noise_std = [0.005, 0.01, 0.02];                 % V
theta_noisy = zeros(6, num_points, numel(noise_std));
R0_noisy    = zeros(num_points, numel(noise_std));

for ii = 1:numel(noise_std)
    Vn = Voltage_all + noise_std(ii)*randn(size(Voltage_all));
    Pn = eye(6); thet = zeros(6,num_points);
    for k = 1:num_points
        if k > 3
            phi = [Vn(k-1); Vn(k-2); 1; Current_all(k); Current_all(k-1); Current_all(k-2)];
            yk  = Vn(k);
            eps_k = yk - thet(:,k-1)'*phi;
            Pphi = Pn*phi; Lk = Pphi / (lambda + phi'*Pphi);
            Pn = (Pn - Lk*phi'*Pn) / lambda;
            thet(:,k) = thet(:,k-1) + Lk*eps_k;
        else
            thet(:,k) = [0;0;init_params(1);init_params(2);0;0];
        end
        R0_noisy(k,ii) = -thet(4,k);
    end
    theta_noisy(:,:,ii) = thet;
end

figure('Position',[100,100,1200,420]); hold on; grid on; box on;
plot(t(max(7,1):end), R0_record(max(7,1):end)*1000, 'k-', 'LineWidth',2, 'DisplayName','原始');
ls = {'--','-.',':'};
for ii = 1:numel(noise_std)
    plot(t(max(7,1):end), R0_noisy(max(7,1):end,ii)*1000, ls{ii}, 'LineWidth',1.8, ...
        'DisplayName', sprintf('带噪 %.0f mV', noise_std(ii)*1e3));
end
ylabel('R_0 (mΩ)'); xlabel('时间 (样本)'); ylim([0 0.8]);
title('R_0 估计：原始 vs 在电压上叠加测量噪声');
legend('Location','best');
%% -------------------- 绘图（只画有效区间，避免 NaN） --------------------
figure('Position',[100,100,1200,420]); hold on; grid on; box on;
plot(t(max(7,1):end), R0_record(max(7,1):end)*1000, 'k-', 'LineWidth',2, 'DisplayName','原始');
ls = {'--','-.',':'};
for ii = 1:numel(noise_std)
    plot(t(max(7,1):end), R0_noisy(max(7,1):end,ii)*1000, ls{ii}, 'LineWidth',1.8, ...
        'DisplayName', sprintf('带噪 %.0f mV', noise_std(ii)*1e3));
end

cols = [0.85 0.92 1.00; 0.75 0.85 1.00; 0.65 0.78 0.98];
for jj = 1:numel(sigmaU_list)
    mask = ~isnan(vol_lo(:,jj)) & ~isnan(vol_hi(:,jj));
    if any(mask)
        tt = t(mask); lo = vol_lo(mask,jj); hi = vol_hi(mask,jj);
        fill([tt; flipud(tt)], [lo; flipud(hi)], cols(jj,:), ...
            'EdgeColor','none','FaceAlpha',0.45, ...
            'DisplayName', sprintf('Voltage-only 95%%带 (%.0f mV)', sigmaU_list(jj)*1e3));
    end
end
xlabel('时间 (样本)'); ylabel('R_0 (mΩ)');
title('仅由“电压测量误差”导致的 95% 误差带（不去偏中心）');
legend('Location','best');
ylim([0 0.8]);