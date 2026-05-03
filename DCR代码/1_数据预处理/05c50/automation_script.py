import pandas as pd
import numpy as np
import os


def extract_nonzero_segments(input_file, current_column_index=1, start_row=0, end_row=None,
                             min_segment_length=0, max_segment_length=None,
                             segment_type='charge', min_interval=0, soc_values=None, output_prefix="segment"):
    """
    根据索引电流2的值提取非零段，并保存为不同的文件

    参数:
    input_file: 输入文件路径
    current_column_index: 电流值所在的列索引（默认为1，即第二列）
    start_row: 开始处理的行号（默认为0，即从第一行开始）
    end_row: 结束处理的行号（默认为None，即处理到最后一行）
    min_segment_length: 非零段的最小长度限制（默认为0，即无下限）
    max_segment_length: 非零段的最大长度限制（默认为None，即无上限）
    segment_type: 段类型，'charge'表示充电段（负电流），'discharge'表示放电段（正电流）
    min_interval: 两个符合条件的非零段之间的最小间隔行数
    soc_values: SOC值列表，用于文件命名
    output_prefix: 输出文件前缀
    """

    try:
        # 读取文件（支持多种格式）
        if input_file.endswith('.csv'):
            df = pd.read_csv(input_file)
        elif input_file.endswith('.xlsx') or input_file.endswith('.xls'):
            df = pd.read_excel(input_file)
        else:
            # 假设是文本文件，用空格或制表符分隔
            df = pd.read_csv(input_file, sep=None, engine='python')

        print(f"文件读取成功，共有 {len(df)} 行数据")
        print(f"列名: {list(df.columns)}")

        # 验证start_row参数
        if start_row < 0 or start_row >= len(df):
            raise ValueError(f"起始行号 {start_row} 超出范围 (0-{len(df) - 1})")

        # 验证end_row参数
        if end_row is None:
            end_row = len(df) - 1
        elif end_row < 0 or end_row >= len(df):
            raise ValueError(f"结束行号 {end_row} 超出范围 (0-{len(df) - 1})")
        elif end_row < start_row:
            raise ValueError(f"结束行号 {end_row} 不能小于起始行号 {start_row}")

        # 验证min_segment_length参数
        if min_segment_length < 0:
            raise ValueError(f"最小段长度 {min_segment_length} 不能小于0")

        # 验证max_segment_length参数
        if max_segment_length is not None:
            if max_segment_length <= 0:
                raise ValueError(f"最大段长度 {max_segment_length} 必须大于0")
            if max_segment_length < min_segment_length:
                raise ValueError(f"最大段长度 {max_segment_length} 不能小于最小段长度 {min_segment_length}")

        # 验证segment_type参数
        if segment_type not in ['charge', 'discharge']:
            raise ValueError(f"段类型 {segment_type} 必须是 'charge' 或 'discharge'")

        # 验证min_interval参数
        if min_interval < 0:
            raise ValueError(f"最小间隔 {min_interval} 不能小于0")

        # 设置默认SOC值
        if soc_values is None:
            soc_values = [95, 90, 85, 80, 75, 70, 65, 60, 55, 50, 45, 40, 35, 30, 25, 20, 15, 10, 5, 0]

        print(f"SOC值列表: {soc_values}")

        # 截取指定范围的数据
        original_df = df.copy()  # 保存原始数据用于后续提取
        df = df.iloc[start_row:end_row + 1]  # 从指定行开始到指定行结束的数据
        print(f"处理范围: 第 {start_row} 行到第 {end_row} 行，共 {len(df)} 行数据")

        if min_segment_length > 0:
            print(f"最小段长度限制: {min_segment_length} 行")
        if max_segment_length is not None:
            print(f"最大段长度限制: {max_segment_length} 行")

        segment_description = "充电段(负电流)" if segment_type == 'charge' else "放电段(正电流)"
        print(f"提取类型: {segment_description}")
        print(f"段间最小间隔: {min_interval} 行")

        # 获取电流列数据
        if current_column_index < len(df.columns):
            current_data = df.iloc[:, current_column_index]
        else:
            raise ValueError(f"指定的列索引 {current_column_index} 超出范围")

        print(f"电流列数据预览:")
        print(current_data.head(10))

        # 找出符合条件的非零段
        segments = []
        in_segment = False
        start_idx = 0
        next_search_idx = 0  # 下一次可以开始搜索的位置

        for i, value in enumerate(current_data):
            # 如果当前索引小于下次搜索的起始位置，跳过
            if i < next_search_idx:
                continue

            is_nonzero = value != 0 and not pd.isna(value)

            # 根据段类型判断电流符号是否符合要求
            if segment_type == 'charge':
                is_correct_sign = value < 0  # 充电段要求负电流
            else:  # discharge
                is_correct_sign = value > 0  # 放电段要求正电流

            # 只有非零且符号正确的值才考虑
            valid_value = is_nonzero and is_correct_sign

            if not in_segment and valid_value:
                # 开始一个新的符合条件的非零段
                start_idx = i
                in_segment = True
            elif in_segment and (not valid_value or pd.isna(value)):
                # 结束当前非零段
                end_idx = i - 1
                segment_length = end_idx - start_idx + 1

                # 提取该段的数据
                segment_data = current_data.iloc[start_idx:end_idx + 1]

                # 检查段长度是否符合要求
                length_valid = segment_length >= min_segment_length
                if max_segment_length is not None:
                    length_valid = length_valid and segment_length <= max_segment_length

                # 检查符号一致性（确保整个段都是同符号的）
                sign_consistent = True
                if length_valid and len(segment_data) > 0:
                    # 过滤掉NaN值
                    valid_data = segment_data.dropna()
                    if len(valid_data) > 0:
                        if segment_type == 'charge':
                            # 充电段应该全为负数
                            positive_count = (valid_data > 0).sum()
                            if positive_count > 0:
                                sign_consistent = False
                        else:  # discharge
                            # 放电段应该全为正数
                            negative_count = (valid_data < 0).sum()
                            if negative_count > 0:
                                sign_consistent = False

                # 如果所有条件都满足，则保存该段
                if length_valid and sign_consistent:
                    segments.append((start_idx, end_idx))
                    # 设置下一次搜索的起始位置（当前段起始位置 + 最小间隔）
                    next_search_idx = start_idx + 1 + min_interval
                    actual_start_row = start_idx + start_row
                    actual_end_row = end_idx + start_row
                    print(
                        f"找到{segment_description}: 行 {actual_start_row}-{actual_end_row}，长度 {segment_length}，下次从行 {next_search_idx + start_row} 开始搜索")
                else:
                    actual_start_row = start_idx + start_row
                    actual_end_row = end_idx + start_row
                    if not length_valid:
                        print(
                            f"跳过{segment_description}: 行 {actual_start_row}-{actual_end_row}，长度 {segment_length} 不符合要求")
                    elif not sign_consistent:
                        print(f"跳过{segment_description}: 行 {actual_start_row}-{actual_end_row}，电流符号不一致")
                in_segment = False

        # 处理最后一个段（如果以符合条件的值结束）
        if in_segment and len(current_data) > 0:
            # 检查是否超过了下次搜索的位置
            if len(current_data) - 1 >= next_search_idx:
                end_idx = len(current_data) - 1
                segment_length = end_idx - start_idx + 1

                # 提取该段的数据
                segment_data = current_data.iloc[start_idx:end_idx + 1]

                # 检查段长度是否符合要求
                length_valid = segment_length >= min_segment_length
                if max_segment_length is not None:
                    length_valid = length_valid and segment_length <= max_segment_length

                # 检查符号一致性
                sign_consistent = True
                if length_valid and len(segment_data) > 0:
                    # 过滤掉NaN值
                    valid_data = segment_data.dropna()
                    if len(valid_data) > 0:
                        if segment_type == 'charge':
                            # 充电段应该全为负数
                            positive_count = (valid_data > 0).sum()
                            if positive_count > 0:
                                sign_consistent = False
                        else:  # discharge
                            # 放电段应该全为正数
                            negative_count = (valid_data < 0).sum()
                            if negative_count > 0:
                                sign_consistent = False

                # 如果所有条件都满足，则保存该段
                if length_valid and sign_consistent:
                    segments.append((start_idx, end_idx))
                    actual_start_row = start_idx + start_row
                    actual_end_row = end_idx + start_row
                    print(f"找到{segment_description}: 行 {actual_start_row}-{actual_end_row}，长度 {segment_length}")
                else:
                    actual_start_row = start_idx + start_row
                    actual_end_row = end_idx + start_row
                    if not length_valid:
                        print(
                            f"跳过{segment_description}: 行 {actual_start_row}-{actual_end_row}，长度 {segment_length} 不符合要求")
                    elif not sign_consistent:
                        print(f"跳过{segment_description}: 行 {actual_start_row}-{actual_end_row}，电流符号不一致")

        print(f"找到 {len(segments)} 个符合条件的{segment_description}")

        # 创建充放电目录
        charge_dir = "charge_data"
        discharge_dir = "discharge_data"

        if segment_type == 'charge':
            os.makedirs(charge_dir, exist_ok=True)
            output_dir = charge_dir
        else:
            os.makedirs(discharge_dir, exist_ok=True)
            output_dir = discharge_dir

        # 为每个段创建扩展范围（上下各多一列）
        segment_files = []

        for i, (start, end) in enumerate(segments):
            # 检查是否超出SOC值列表范围
            if i >= len(soc_values):
                print(f"警告: 找到的段数({len(segments)})超过SOC值列表长度({len(soc_values)})，跳过多余的段")
                break

            # 计算扩展范围（上下各多一行）
            # 注意：这里的start和end是相对于截取后的数据的索引
            actual_start = start + start_row  # 转换为原始数据的索引
            actual_end = end + start_row  # 转换为原始数据的索引

            extended_start = max(0, actual_start - 2)
            extended_end = min(len(original_df) - 1, actual_end + 2)

            # 提取数据段（使用原始数据）
            segment_df = original_df.iloc[extended_start:extended_end + 1]

            # 生成输出文件名（区分充放电）
            type_prefix = "charge" if segment_type == 'charge' else "discharge"
            soc_value = soc_values[i]
            output_file = os.path.join(output_dir, f"{output_prefix}_{type_prefix}_{soc_value}.csv")

            # 保存文件
            segment_df.to_csv(output_file, index=False)
            segment_files.append(output_file)

            segment_length = end - start + 1
            print(
                f"保存段 {i + 1}: 行 {actual_start}-{actual_end} (长度: {segment_length}, 扩展后: {extended_start}-{extended_end}) 到 {output_file}")

        print(f"\n总共保存了 {len(segment_files)} 个文件到目录 {output_dir}:")
        for file in segment_files:
            print(f"  - {file}")

        return segment_files

    except Exception as e:
        print(f"处理文件时出错: {str(e)}")
        return []





if __name__ == "__main__":
    # SOC值列表
    soc_values = [100, 95, 90, 85, 80, 75, 70, 65, 60, 55, 50, 45, 40, 35, 30, 25, 20, 15, 10, 5, 0]

    # 提取充电段
    print("提取充电段...")
    extract_nonzero_segments('0.5C-dcr.csv', current_column_index=3, start_row=14000, end_row=None,
                             min_segment_length=8, max_segment_length=12,
                             segment_type='charge', min_interval=3200,
                             soc_values=soc_values, output_prefix='05C-dcr')

    print("\n" + "=" * 50 + "\n")

    # # 提取放电段：同样的参数
    print("提取放电段...")
    extract_nonzero_segments('0.5C-dcr.csv', current_column_index=3, start_row=14000, end_row=None,
                             min_segment_length=8, max_segment_length=12,
                             segment_type='discharge', min_interval=3200,
                             soc_values=soc_values, output_prefix='05C-dcr')

