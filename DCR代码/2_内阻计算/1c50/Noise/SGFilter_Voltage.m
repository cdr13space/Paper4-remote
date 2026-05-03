clc,clear,close all;
%% -------------------- 数据读取：单通道 --------------------
path4 = "../1c_new50_0902.xlsx";
data = readtable(path4, "VariableNamingRule", "preserve");

V_raw = data.("电压2");
I_raw = data.("电流2");

% 防止 NaN/空值传入回归量：线性插值（端点用最近值）
Voltage_all = fillmissing(V_raw(:), 'linear', 'EndValues', 'nearest');
Current_all = fillmissing(I_raw(:), 'linear', 'EndValues', 'nearest');

diff_V = diff(Voltage_all);

sigma_dt = 0.05; % 50ms
noise_dt = sigma_dt * randn(size(Voltage_all));

 %% 单边SG端点滤波
Wc = 20; p = 3; Ts = 1;
g  = sgdiff_causal_coeff(Wc, p, Ts);   % 长度 Wc 的 FIR
sV = filter(g, 1, Voltage_all);                  % 因果：自动产生 Wc 延迟（仅过去）

error_dt = sV .* noise_dt;

figure
plot(1:length(diff_V),diff_V);
hold on
plot(1:length(sV),sV)
legend("orignal","online")

figure
plot(error_dt)

function g = sgdiff_causal_coeff(W,p,Ts)
    t = (0:W-1)'*(-Ts);
    X = zeros(W,p+1);
    % 拟合点：t = 0, -Ts, -2Ts, ..., -(W-1)Ts
    for j = 0:p
        X(:,j+1) = t.^j;
    end
    d = zeros(p+1,1);
    d(2) = 1;
    % a = (X'*X)^{-1}*X'y 最小二乘法计算出拟合系数
    g = ((X' * X) \ X')' * d;% \ 左除，左边做分母
    g = g(:)';
end