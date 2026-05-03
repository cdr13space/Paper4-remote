%% ============================================================================
% Four-channel battery ohmic resistance R0 online ID (RLS)
% - Keep your 6-D regressor: [V(k-1) V(k-2) 1 I(k) I(k-1) I(k-2)]
% - Center line (naive): R0 = -b0
% - s = dOCV/dSOC via OCVhat = c/d (d = 1 - a1 - a2), EWMA smoothing,
%   then segment-wise weighted LS vs SOC.
% - Uncertainty bands drawn on three separate figures:
%     A) Stat: sqrt(sigma_eps2 * P44)
%     B) Stat + ys: sqrt(sigma_eps2 * P44 + gamma^2 * Var(s))   (cov(b0,s)=0 conservative)
%     C) Stat + ys + EIV: CI halfwidth = 1.96 * SE_stat_ys + |delta_EIV|
% - Debiased centers (extra two figures):
%     D) debias(ys):   center = -b0 - gamma*s, halfwidth = 1.96 * SE_stat_ys
%     E) debias(full): center = -b0 - gamma*s - delta_EIV, halfwidth = 1.96 * SE_stat_ys + |delta_EIV|
%% ============================================================================

clc; clear; close all;

%% ========================= Data load (unchanged) ============================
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
fprintf('Loaded. N = %d\n', num_points);

%% ========================= RLS init (unchanged) =============================
init_params = [
    3.333, 0.0006;   % ch1
    3.334, 0.00062;  % ch2
    3.333, 0.00062;  % ch3
    3.333, 0.00062   % ch4
];

theta   = zeros(6, num_points, num_channels);       % [a1;a2;c;b0;b1;b2]
P       = repmat(1.0 * eye(6), [1, 1, num_channels]);
lambda  = 0.9999;

% Records
R0_record = nan(num_points, num_channels);          % naive center, R0 = -b0
a1_record = nan(num_points, num_channels);
a2_record = nan(num_points, num_channels);
c_record  = nan(num_points, num_channels);
b0_record = nan(num_points, num_channels);
b1_record = nan(num_points, num_channels);
b2_record = nan(num_points, num_channels);

%% ========================= Noise settings ===================================
sigma_U = 5e-3;   % 5 mV
sigma_I = 10e-3;  % 10 mA
Sigma_npsi = diag([sigma_U^2, sigma_U^2, 0, sigma_I^2, sigma_I^2, sigma_I^2]);

gamma_val  = 1/3600/150;
z95 = 1.96;
e4 = [0;0;0;1;0;0];

% Innovation variance EWMA
sigma_eps2_EW   = zeros(1, num_channels);
sigma_eps2_hist = nan(num_points, num_channels);

% Bands
SE_stat        = nan(num_points, num_channels);   % sqrt(sig2 * P44)
SE_stat_ys     = nan(num_points, num_channels);   % + Var(s)
delta_EIV      = nan(num_points, num_channels);   % |e4'*(P*Sigma_npsi)*theta|
HW_stat_ys_EIV = nan(num_points, num_channels);   % 1.96*SE_stat_ys + |delta_EIV|

% OCVhat = c/d EWMA smoothing and var propagation
OCVhat_raw   = nan(num_points, num_channels);
OCVhat_ewma  = nan(num_points, num_channels);
OCVvar_raw   = nan(num_points, num_channels);
OCVvar_ewma  = nan(num_points, num_channels);

alpha_ocv    = 0.05;      % EWMA smoothing for OCVhat
d_eps        = 1e-4;      % guard for small d

%% ========================= RLS main loop ====================================
fprintf('RLS running...\n');

for k = 1:num_points
    for ch = 1:num_channels
        I = Current_all(:, ch);
        V = Voltage_all(:, ch);

        if k > 3
            phi = [V(k-1), V(k-2), 1, I(k), I(k-1), I(k-2)]';
            yk  = V(k);

            err = yk - theta(:, k-1, ch).' * phi;

            Lk = P(:, :, ch) * phi / (lambda + phi.' * P(:, :, ch) * phi);
            P(:, :, ch) = (P(:, :, ch) - Lk * (phi.' * P(:, :, ch))) / lambda;
            theta(:, k, ch) = theta(:, k-1, ch) + Lk * err;

            sigma_eps2_EW(ch)     = lambda * sigma_eps2_EW(ch) + (1 - lambda) * (err)^2;
            sigma_eps2_hist(k,ch) = sigma_eps2_EW(ch);
        else
            theta(:, k, ch) = [0; 0; init_params(ch,1); init_params(ch,2); 0; 0];
        end

        % params
        a1 = theta(1, k, ch); a2 = theta(2, k, ch); c = theta(3, k, ch);
        b0 = theta(4, k, ch); b1 = theta(5, k, ch); b2 = theta(6, k, ch);

        a1_record(k, ch) = a1; a2_record(k, ch) = a2; c_record(k, ch) = c;
        b0_record(k, ch) = b0; b1_record(k, ch) = b1; b2_record(k, ch) = b2;
        R0_record(k, ch) = -b0;

        if k > 3
            % 1) Stat SE
            sig2 = max(sigma_eps2_hist(k, ch), 0);
            P44  = max(P(4,4,ch), 0);
            SE_stat(k, ch) = sqrt(max(sig2 * P44, 0));

            % 2) EIV magnitude (for outer band; center not adjusted here)
            M_ch = P(:, :, ch) * Sigma_npsi;
            delta_EIV(k, ch) = abs( e4' * (M_ch * theta(:, k, ch)) );

            % 3) OCVhat raw and var via first-order propagation
            d = 1 - a1 - a2;
            if abs(d) > d_eps
                OCVhat_raw(k, ch) = c / d;

                % Var(OCVhat) = (1/d^2)Var(c) + (c^2/d^4)Var(d) - 2c/d^3 Cov(c,d)
                alpha_scale = (1 - lambda) * sig2;
                Var_c  = alpha_scale * P(3,3,ch);
                Var_d  = alpha_scale * ( P(1,1,ch) + P(2,2,ch) + 2*P(1,2,ch) );
                Cov_cd = alpha_scale * ( -P(1,3,ch) - P(2,3,ch) );
                var_ocv = (Var_c)/(d^2) + (c^2)*Var_d/(d^4) - 2*c*Cov_cd/(d^3);
                OCVvar_raw(k, ch) = max(var_ocv, 0);
            else
                OCVhat_raw(k, ch) = NaN;
                OCVvar_raw(k, ch) = NaN;
            end

            % 4) EWMA smoothing (robust to NaN)
            if k == 4
                if isfinite(OCVhat_raw(k, ch))
                    OCVhat_ewma(k, ch) = OCVhat_raw(k, ch);
                    OCVvar_ewma(k, ch) = max(OCVvar_raw(k, ch), 1e-10);
                else
                    OCVhat_ewma(k, ch) = c;
                    OCVvar_ewma(k, ch) = 1e-6;
                end
            else
                if isfinite(OCVhat_raw(k, ch))
                    OCVhat_ewma(k, ch) = (1 - alpha_ocv) * OCVhat_ewma(k-1, ch) + alpha_ocv * OCVhat_raw(k, ch);
                    prev_var = OCVvar_ewma(k-1, ch); if ~isfinite(prev_var), prev_var = 1e-6; end
                    raw_var  = OCVvar_raw(k, ch);   if ~isfinite(raw_var),  raw_var  = prev_var; end
                    OCVvar_ewma(k, ch) = (1 - alpha_ocv)^2 * prev_var + (alpha_ocv^2) * raw_var;
                else
                    OCVhat_ewma(k, ch) = OCVhat_ewma(k-1, ch);
                    OCVvar_ewma(k, ch) = OCVvar_ewma(k-1, ch);
                end
            end
        end
    end

    if mod(k, 10000) == 0
        fprintf('Progress: %d / %d (%.1f%%)\n', k, num_points, k/num_points*100);
    end
end

fprintf('RLS done. Start SOC segmentation and s estimation...\n');

%% ========================= SOC segments (same as yours) =====================
charge_segments = [64,73; 2739,2749; 5415,5423; 8090,8099; 10765,10774; 
    13441,13450; 16116,16125; 18791,18800; 21466,21475; 24142,24151; 
    26817,26826; 29492,29501; 32168,32177; 34843,34852; 37519,37527; 
    40194,40203] + 1;

discharge_segments = [13,22; 2688,2698; 5364,5373; 8039,8048; 10715,10724; 
    13390,13399; 16065,16074; 18740,18750; 21416,21425; 24091,24100; 
    26766,26775; 29442,29451; 32117,32127; 34792,34801; 37468,37477; 
    40143,40152] + 1;

soc_values = 0.95:-0.05:0.20;
num_seg_c = size(charge_segments,1);
num_seg_d = size(discharge_segments,1);
num_seg   = min(num_seg_c, length(soc_values));
segments = [charge_segments(1:num_seg,:); discharge_segments(1:num_seg,:)];
seg_soc  = [soc_values(1:num_seg)'; soc_values(1:num_seg)'];
num_all_segments = size(segments,1);

%% ========================= Segment means and WLS to get s ===================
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
        v_mean = mean(v(valid)) / max(nnz(valid),1);  % approx var of segment mean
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
            s_hat = sum( W .* (x_seg - xbar) .* y_seg ) / Sxx; % WLS slope
            s_var = 1 / Sxx;                                   % slope variance
            s_global(ch)  = s_hat;
            s_var_glb(ch) = s_var;
        end
    end

    % fallback: robust median from b1,b2 formulas if needed
    if ~isfinite(s_global(ch))
        den1 = 1 - a1_record(:,ch);
        den2 = 1 - a1_record(:,ch) - a2_record(:,ch);
        s1 = -b1_record(:,ch) ./ (gamma_val * den1);
        s2 = -b2_record(:,ch) ./ (gamma_val * den2);
        good1 = isfinite(s1) & abs(den1) > 1e-4;
        good2 = isfinite(s2) & abs(den2) > 1e-4;
        s_pool = [s1(good1); s2(good2)];
        if ~isempty(s_pool)
            s_global(ch) = median(s_pool);
            s_var_glb(ch) = var(s_pool,1) / max(numel(s_pool),1);
        else
            s_global(ch) = 0; 
            s_var_glb(ch) = 0.0;
        end
    end
end

% expand to time series
s_record  = repmat(s_global, num_points, 1);
s_var_rec = repmat(s_var_glb,  num_points, 1);

%% ========================= Bands (three kinds) ==============================
SE_stat_ys = sqrt( max( SE_stat.^2 + (gamma_val^2) * s_var_rec , 0 ) );
HW_stat_ys_EIV = z95 * SE_stat_ys + delta_EIV;

idx = (7:num_points)'; 
tplot = t(idx);
R0c = 1000 * R0_record(idx,:);      % mOhm

%% ========================= Figure A: Stat ===================================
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
    ylabel('R0 (mOhm)'); xlabel('time (s)');
    title(sprintf('Ch %d: R0 CI (Stat)', ch));
    legend('95CI Stat','R0 center','Location','best');
end

%% ========================= Figure B: Stat + ys ==============================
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
    ylabel('R0 (mOhm)'); xlabel('time (s)');
    title(sprintf('Ch %d: R0 CI (Stat + ys)', ch));
    legend('95CI Stat+ys','R0 center','Location','best');
end

%% ========================= Figure C: Stat + ys + EIV ========================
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
    ylabel('R0 (mOhm)'); xlabel('time (s)');
    title(sprintf('Ch %d: R0 CI (Stat + ys + EIV)', ch));
    legend('95CI Stat+ys+EIV','R0 center','Location','best');
end

%% ========================= Debiased centers (two extra figs) ================
% debias(ys): center = -b0 - gamma*s
R0_center_debias_ys   = -b0_record - gamma_val * s_record;
HW_debias_ys          = z95 * SE_stat_ys;

% debias(full): center = -b0 - gamma*s - delta_EIV
R0_center_debias_full = -b0_record - gamma_val * s_record - delta_EIV;
HW_debias_full        = z95 * SE_stat_ys + delta_EIV;

% Figure D: debias(ys)
figure('Position',[180,180,1250,900]);
for ch = 1:num_channels
    subplot(2,2,ch); hold on; grid on;
    C  = 1000 * R0_center_debias_ys(idx,ch);
    L  = 1000 * (R0_center_debias_ys(idx,ch) - HW_debias_ys(idx,ch));
    U  = 1000 * (R0_center_debias_ys(idx,ch) + HW_debias_ys(idx,ch));
    v = isfinite(L) & isfinite(U) & isfinite(C);
    tv = tplot(v);
    if ~isempty(tv)
        xfill = [tv; flipud(tv)];
        yfill = [L(v); flipud(U(v))];
        p4 = fill(xfill, yfill, [0.85 0.9 1.0], 'LineStyle','none'); set(p4,'FaceAlpha',0.45);
        plot(tv, C(v), 'k-', 'LineWidth', 1.8);
    end
    ylabel('R0 debias ys (mOhm)'); xlabel('time (s)');
    title(sprintf('Ch %d: Debiased center (ys)', ch));
    legend('95CI','debias center','Location','best');
end

% Figure E: debias(full)
figure('Position',[200,200,1250,900]);
for ch = 1:num_channels
    subplot(2,2,ch); hold on; grid on;
    C  = 1000 * R0_center_debias_full(idx,ch);
    HW = HW_debias_full(idx,ch);
    L  = 1000 * R0_center_debias_full(idx,ch) - 1000*HW;
    U  = 1000 * R0_center_debias_full(idx,ch) + 1000*HW;
    v = isfinite(L) & isfinite(U) & isfinite(C);
    tv = tplot(v);
    if ~isempty(tv)
        xfill = [tv; flipud(tv)];
        yfill = [L(v); flipud(U(v))];
        p5 = fill(xfill, yfill, [0.95 0.85 0.95], 'LineStyle','none'); set(p5,'FaceAlpha',0.35);
        plot(tv, C(v), 'k-', 'LineWidth', 1.8);
    end
    ylabel('R0 debias full (mOhm)'); xlabel('time (s)');
    title(sprintf('Ch %d: Debiased center (ys + EIV)', ch));
    legend('95CI','debias center','Location','best');
end

%% ========================= Export results ==================================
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
    (R0_record(:,1))*1000 - HW_stat_ys_EIV(:,1)*1000, (R0_record(:,1))*1000 + HW_stat_ys_EIV(:,1)*1000, ...
    (R0_record(:,2))*1000 - HW_stat_ys_EIV(:,2)*1000, (R0_record(:,2))*1000 + HW_stat_ys_EIV(:,2)*1000, ...
    (R0_record(:,3))*1000 - HW_stat_ys_EIV(:,3)*1000, (R0_record(:,3))*1000 + HW_stat_ys_EIV(:,3)*1000, ...
    (R0_record(:,4))*1000 - HW_stat_ys_EIV(:,4)*1000, (R0_record(:,4))*1000 + HW_stat_ys_EIV(:,4)*1000, ...
    (-b0_record(:,1)-gamma_val*s_record(:,1))*1000, ...
    (-b0_record(:,2)-gamma_val*s_record(:,2))*1000, ...
    (-b0_record(:,3)-gamma_val*s_record(:,3))*1000, ...
    (-b0_record(:,4)-gamma_val*s_record(:,4))*1000, ...
    ( -b0_record(:,1)-gamma_val*s_record(:,1) - z95*SE_stat_ys(:,1) )*1000, ...
    ( -b0_record(:,1)-gamma_val*s_record(:,1) + z95*SE_stat_ys(:,1) )*1000, ...
    ( -b0_record(:,2)-gamma_val*s_record(:,2) - z95*SE_stat_ys(:,2) )*1000, ...
    ( -b0_record(:,2)-gamma_val*s_record(:,2) + z95*SE_stat_ys(:,2) )*1000, ...
    ( -b0_record(:,3)-gamma_val*s_record(:,3) - z95*SE_stat_ys(:,3) )*1000, ...
    ( -b0_record(:,3)-gamma_val*s_record(:,3) + z95*SE_stat_ys(:,3) )*1000, ...
    ( -b0_record(:,4)-gamma_val*s_record(:,4) - z95*SE_stat_ys(:,4) )*1000, ...
    ( -b0_record(:,4)-gamma_val*s_record(:,4) + z95*SE_stat_ys(:,4) )*1000, ...
    (-b0_record(:,1)-gamma_val*s_record(:,1)-delta_EIV(:,1))*1000, ...
    (-b0_record(:,2)-gamma_val*s_record(:,2)-delta_EIV(:,2))*1000, ...
    (-b0_record(:,3)-gamma_val*s_record(:,3)-delta_EIV(:,3))*1000, ...
    (-b0_record(:,4)-gamma_val*s_record(:,4)-delta_EIV(:,4))*1000, ...
    ( -b0_record(:,1)-gamma_val*s_record(:,1)-delta_EIV(:,1) - (z95*SE_stat_ys(:,1)+delta_EIV(:,1)) )*1000, ...
    ( -b0_record(:,1)-gamma_val*s_record(:,1)-delta_EIV(:,1) + (z95*SE_stat_ys(:,1)+delta_EIV(:,1)) )*1000, ...
    ( -b0_record(:,2)-gamma_val*s_record(:,2)-delta_EIV(:,2) - (z95*SE_stat_ys(:,2)+delta_EIV(:,2)) )*1000, ...
    ( -b0_record(:,2)-gamma_val*s_record(:,2)-delta_EIV(:,2) + (z95*SE_stat_ys(:,2)+delta_EIV(:,2)) )*1000, ...
    ( -b0_record(:,3)-gamma_val*s_record(:,3)-delta_EIV(:,3) - (z95*SE_stat_ys(:,3)+delta_EIV(:,3)) )*1000, ...
    ( -b0_record(:,3)-gamma_val*s_record(:,3)-delta_EIV(:,3) + (z95*SE_stat_ys(:,3)+delta_EIV(:,3)) )*1000, ...
    ( -b0_record(:,4)-gamma_val*s_record(:,4)-delta_EIV(:,4) - (z95*SE_stat_ys(:,4)+delta_EIV(:,4)) )*1000, ...
    ( -b0_record(:,4)-gamma_val*s_record(:,4)-delta_EIV(:,4) + (z95*SE_stat_ys(:,4)+delta_EIV(:,4)) )*1000, ...
    'VariableNames', { ...
        'Time_s', ...
        'R0_Ch1_mOhm','R0_Ch2_mOhm','R0_Ch3_mOhm','R0_Ch4_mOhm', ...
        'CI_Stat_L_Ch1','CI_Stat_U_Ch1','CI_Stat_L_Ch2','CI_Stat_U_Ch2', ...
        'CI_Stat_L_Ch3','CI_Stat_U_Ch3','CI_Stat_L_Ch4','CI_Stat_U_Ch4', ...
        'CI_StatYs_L_Ch1','CI_StatYs_U_Ch1','CI_StatYs_L_Ch2','CI_StatYs_U_Ch2', ...
        'CI_StatYs_L_Ch3','CI_StatYs_U_Ch3','CI_StatYs_L_Ch4','CI_StatYs_U_Ch4', ...
        'CI_StatYsEIV_L_Ch1','CI_StatYsEIV_U_Ch1','CI_StatYsEIV_L_Ch2','CI_StatYsEIV_U_Ch2', ...
        'CI_StatYsEIV_L_Ch3','CI_StatYsEIV_U_Ch3','CI_StatYsEIV_L_Ch4','CI_StatYsEIV_U_Ch4', ...
        'R0_debiasYs_Ch1_mOhm','R0_debiasYs_Ch2_mOhm','R0_debiasYs_Ch3_mOhm','R0_debiasYs_Ch4_mOhm', ...
        'CI_debiasYs_L_Ch1','CI_debiasYs_U_Ch1','CI_debiasYs_L_Ch2','CI_debiasYs_U_Ch2', ...
        'CI_debiasYs_L_Ch3','CI_debiasYs_U_Ch3','CI_debiasYs_L_Ch4','CI_debiasYs_U_Ch4', ...
        'R0_debiasFull_Ch1_mOhm','R0_debiasFull_Ch2_mOhm','R0_debiasFull_Ch3_mOhm','R0_debiasFull_Ch4_mOhm', ...
        'CI_debiasFull_L_Ch1','CI_debiasFull_U_Ch1','CI_debiasFull_L_Ch2','CI_debiasFull_U_Ch2', ...
        'CI_debiasFull_L_Ch3','CI_debiasFull_U_Ch3','CI_debiasFull_L_Ch4','CI_debiasFull_U_Ch4' ...
    } ...
);

out_xlsx = "四路内阻辨识结果_OCV段均值s_误差带_含去偏_ASCII.xlsx";
writetable(results_table, out_xlsx);
fprintf('\nSaved: %s\n', out_xlsx);
