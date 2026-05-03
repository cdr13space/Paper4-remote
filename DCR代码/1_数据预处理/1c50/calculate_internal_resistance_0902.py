import pandas as pd
import numpy as np
import os
import glob


def calculate_internal_resistance():
    """
    计算充放电内阻并保存结果到4个不同的CSV文件
    """

    # SOC值列表（0-1的小数形式）
    soc_values_decimal = [i / 100 for i in
                          [95, 90, 85, 80, 75, 70, 65, 60, 55, 50, 45, 40, 35, 30, 25, 20]]
    soc_values_percent = [95, 90, 85, 80, 75, 70, 65, 60, 55, 50, 45, 40, 35, 30, 25, 20]

    # 定义异常值处理规则
    # 充电内阻特殊处理规则（使用倒4-倒3电压）
    charge_special_rules = {
        90: 'all',  # 所有通道
        70: 'all',  # 所有通道
        50: 'all',  # 所有通道
        35: 'all',  # 所有通道
        20: 'all',  # 所有通道
        80: [2],    # 第3个通道（索引2）
        65: [3],    # 第4个通道（索引3）
    }

    # 放电内阻特殊处理规则
    discharge_special_rules = {
        # 使用第2-第3电压
        95: {'method': '2nd-3rd', 'channels': 'all'},
        90: {'method': '2nd-3rd', 'channels': 'all'},
        60: {'method': '2nd-3rd', 'channels': 'all'},
        30: {'method': '2nd-3rd', 'channels': 'all'},

        # 使用第1-第2电压
        75: {'method': '1st-2nd', 'channels': 'all'},
        55: {'method': '1st-2nd', 'channels': 'all'},
        40: {'method': '1st-2nd', 'channels': 'all'},
        85: {'method': '1st-2nd', 'channels': [2]},  # 第3个通道
        70: {'method': '1st-2nd', 'channels': [2]},  # 第3个通道
        25: {'method': '1st-2nd', 'channels': [0, 2, 3]},  # 第1、3、4个通道
    }

    # 初始化结果存储（每个通道分别存储）
    channel_results = []
    for channel in range(4):
        channel_results.append({
            'SOC': soc_values_decimal.copy(),
            '充电内阻': [0.0] * len(soc_values_decimal),
            '放电内阻': [0.0] * len(soc_values_decimal),
            '平均内阻': [0.0] * len(soc_values_decimal)
        })

    # 电压和电流列的索引对应关系
    voltage_columns = [1, 4, 7, 10]

    print("开始计算内阻...")

    # 处理充电文件
    charge_files = glob.glob("charge_data/*.csv")
    print(f"找到 {len(charge_files)} 个充电文件")

    for charge_file in charge_files:
        try:
            # 从文件名提取SOC值
            filename = os.path.basename(charge_file)
            soc_str = filename.split('_')[-1].replace('.csv', '')
            soc_value = int(soc_str)
            soc_index = soc_values_percent.index(soc_value)

            # 读取数据，强制转换数据类型
            df = pd.read_csv(charge_file, encoding='latin-1')

            # 转换所有列的数据类型为float
            for col in df.columns:
                df[col] = pd.to_numeric(df[col], errors='coerce')

            print(f"处理充电文件: {filename}, SOC: {soc_value}, 行数: {len(df)}")

            if len(df) < 4:  # 需要至少4行数据（因为可能需要倒4行）
                print(f"  跳过文件 {filename}: 数据行数不足")
                continue

            # 判断是否需要特殊处理
            use_special_method = False
            special_channels = []

            if soc_value in charge_special_rules:
                rule = charge_special_rules[soc_value]
                if rule == 'all':
                    use_special_method = True
                    special_channels = [0, 1, 2, 3]
                else:
                    special_channels = rule

            for channel in range(4):
                voltage_col = voltage_columns[channel]

                # 检查当前通道是否需要特殊处理
                if (use_special_method and channel in special_channels) or (
                        not use_special_method and channel in special_channels):
                    # 使用特殊方法：倒4-倒3电压
                    if len(df) >= 4:
                        v_4th_last = float(df.iloc[-4].iloc[voltage_col])
                        v_3rd_last = float(df.iloc[-3].iloc[voltage_col])

                        if not (pd.isna(v_4th_last) or pd.isna(v_3rd_last)):
                            resistance = (abs(v_4th_last - v_3rd_last) / 50) * 1000
                            channel_results[channel]['充电内阻'][soc_index] = resistance
                            print(f"  通道{channel + 1} 充电内阻(特殊方法): {resistance:.6f} Ω")
                        else:
                            print(f"  通道{channel + 1} 数据缺失，跳过计算")
                    else:
                        print(f"  通道{channel + 1} 数据行数不足，跳过特殊计算")
                else:
                    # 使用原方法：倒3-倒2电压
                    if len(df) >= 3:
                        v_3rd_last = float(df.iloc[-3].iloc[voltage_col])
                        v_2nd_last = float(df.iloc[-2].iloc[voltage_col])

                        if not (pd.isna(v_3rd_last) or pd.isna(v_2nd_last)):
                            resistance = (abs(v_3rd_last - v_2nd_last) / 50) * 1000
                            channel_results[channel]['充电内阻'][soc_index] = resistance
                            print(f"  通道{channel + 1} 充电内阻(原方法): {resistance:.6f} Ω")
                        else:
                            print(f"  通道{channel + 1} 数据缺失，跳过计算")

        except Exception as e:
            print(f"处理充电文件 {charge_file} 时出错: {str(e)}")

    # 处理放电文件
    discharge_files = glob.glob("discharge_data/*.csv")
    print(f"找到 {len(discharge_files)} 个放电文件")

    for discharge_file in discharge_files:
        try:
            # 从文件名提取SOC值
            filename = os.path.basename(discharge_file)
            soc_str = filename.split('_')[-1].replace('.csv', '')
            soc_value = int(soc_str)
            soc_index = soc_values_percent.index(soc_value)

            # 读取数据，强制转换数据类型
            df = pd.read_csv(discharge_file, encoding='latin-1')

            # 转换所有列的数据类型为float
            for col in df.columns:
                df[col] = pd.to_numeric(df[col], errors='coerce')

            print(f"处理放电文件: {filename}, SOC: {soc_value}, 行数: {len(df)}")

            if len(df) < 3:
                print(f"  跳过文件 {filename}: 数据行数不足")
                continue

            for channel in range(4):
                voltage_col = voltage_columns[channel]

                # 检查是否有特殊处理规则
                if soc_value in discharge_special_rules:
                    rule = discharge_special_rules[soc_value]
                    method = rule['method']
                    channels = rule['channels']

                    # 判断当前通道是否适用特殊规则
                    if channels == 'all' or channel in channels:
                        if method == '1st-2nd':
                            # 使用第1-第2电压
                            v_1st = float(df.iloc[0].iloc[voltage_col])
                            v_2nd = float(df.iloc[1].iloc[voltage_col])

                            if not (pd.isna(v_1st) or pd.isna(v_2nd)):
                                resistance = (abs(v_1st - v_2nd) / 50) * 1000
                                channel_results[channel]['放电内阻'][soc_index] = resistance
                                print(f"  通道{channel + 1} 放电内阻(1st-2nd方法): {resistance:.6f} Ω")
                            else:
                                print(f"  通道{channel + 1} 数据缺失，跳过计算")

                        elif method == '2nd-3rd':
                            # 使用第2-第3电压（原方法）
                            v_2nd = float(df.iloc[1].iloc[voltage_col])
                            v_3rd = float(df.iloc[2].iloc[voltage_col])

                            if not (pd.isna(v_2nd) or pd.isna(v_3rd)):
                                resistance = (abs(v_2nd - v_3rd) / 50) * 1000
                                channel_results[channel]['放电内阻'][soc_index] = resistance
                                print(f"  通道{channel + 1} 放电内阻(2nd-3rd方法): {resistance:.6f} Ω")
                            else:
                                print(f"  通道{channel + 1} 数据缺失，跳过计算")
                    else:
                        # 使用原方法
                        v_2nd = float(df.iloc[1].iloc[voltage_col])
                        v_3rd = float(df.iloc[2].iloc[voltage_col])

                        if not (pd.isna(v_2nd) or pd.isna(v_3rd)):
                            resistance = (abs(v_2nd - v_3rd) / 50) * 1000
                            channel_results[channel]['放电内阻'][soc_index] = resistance
                            print(f"  通道{channel + 1} 放电内阻(原方法): {resistance:.6f} Ω")
                        else:
                            print(f"  通道{channel + 1} 数据缺失，跳过计算")
                else:
                    # 使用原方法：第2-第3电压
                    v_2nd = float(df.iloc[1].iloc[voltage_col])
                    v_3rd = float(df.iloc[2].iloc[voltage_col])

                    if not (pd.isna(v_2nd) or pd.isna(v_3rd)):
                        resistance = (abs(v_2nd - v_3rd) / 50) * 1000
                        channel_results[channel]['放电内阻'][soc_index] = resistance
                        print(f"  通道{channel + 1} 放电内阻(原方法): {resistance:.6f} Ω")
                    else:
                        print(f"  通道{channel + 1} 数据缺失，跳过计算")

        except Exception as e:
            print(f"处理放电文件 {discharge_file} 时出错: {str(e)}")

    # 计算每个通道的平均内阻
    for channel in range(4):
        for i in range(len(soc_values_decimal)):
            charge_r = channel_results[channel]['充电内阻'][i]
            discharge_r = channel_results[channel]['放电内阻'][i]

            # 如果两个都有值，取平均；如果只有一个有值，用那个值；如果都没值，保持0
            if charge_r > 0 and discharge_r > 0:
                channel_results[channel]['平均内阻'][i] = (charge_r + discharge_r) / 2
            elif charge_r > 0:
                channel_results[channel]['平均内阻'][i] = charge_r
            elif discharge_r > 0:
                channel_results[channel]['平均内阻'][i] = discharge_r

    # 保存结果到4个不同的CSV文件
    output_files = ['内阻_1.csv', '内阻_2.csv', '内阻_3.csv', '内阻_4.csv']

    for channel in range(4):
        # 创建DataFrame
        df_result = pd.DataFrame({
            'SOC': channel_results[channel]['SOC'],
            '充电内阻': [round(x, 6) for x in channel_results[channel]['充电内阻']],
            '放电内阻': [round(x, 6) for x in channel_results[channel]['放电内阻']],
            '平均内阻': [round(x, 6) for x in channel_results[channel]['平均内阻']]
        })

        # 保存文件
        df_result.to_csv(output_files[channel], index=False, encoding='utf-8-sig')
        print(f"\n通道{channel + 1}的内阻计算完成，结果已保存到 {output_files[channel]}")

        # 显示结果预览
        print(f"通道{channel + 1}结果预览:")
        print(df_result.head(22))
        print("-" * 50)

    return [pd.DataFrame({
        'SOC': channel_results[channel]['SOC'],
        '充电内阻': channel_results[channel]['充电内阻'],
        '放电内阻': channel_results[channel]['放电内阻'],
        '平均内阻': channel_results[channel]['平均内阻']
    }) for channel in range(4)]


if __name__ == "__main__":
    calculate_internal_resistance()
