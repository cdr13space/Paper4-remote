clc,clear,close all;
load FFRLS-R0.mat
FFRLS_R0_record = R0_record*1000;
load MAFFRLS-R0.mat
MAFFRLS_R0_record = R0_record*1000;
load BLFFRLS-R0.mat
BLFFRLS_R0_record = R0_record*1000;
figure
hold on
plot(FFRLS_R0_record,'LineWidth',1.2,"DisplayName","FFRLS");
plot(MAFFRLS_R0_record,'LineWidth',1.2,"DisplayName","MAFFRLS");
plot(BLFFRLS_R0_record,'LineWidth',1.2,"DisplayName","BLFFRLS");
legend
ylim([0 1])