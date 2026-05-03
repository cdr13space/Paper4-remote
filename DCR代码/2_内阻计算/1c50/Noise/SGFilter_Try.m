%% 离线SG滤波器尝试
clc,clear,close all;

rand_len = 100;
signal = randn(rand_len,1);

% SG滤波器参数
sg_order = 1;
framelen = 9;% 帧长度必须为奇数
% 拟合后的值，由中心点按多项式回归的值给出
signal_smooth = sgolayfilt(signal,sg_order,framelen);


%% 单边SG端点滤波
Wc = 20; p = 2; Ts = 1;
g  = sgdiff_causal_coeff(Wc, p, Ts);   % 长度 Wc 的 FIR
sV = filter(g, 1, signal);                  % 因果：自动产生 Wc 延迟（仅过去）

figure
plot(1:length(signal),signal);
hold on
plot(1:length(signal_smooth),signal_smooth)
hold on
plot(1:length(sV),sV)
legend("orignal","offline","online")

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