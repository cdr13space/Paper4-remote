import pandas as pd
import numpy as np


def extract_nonzero_segments(input_file, current_column_index=1, start_row=0, end_row=None,
                             min_segment_length=0, max_segment_length=None,
                             segment_type='charge', min_interval=0):
    """
    根据电流列值提取非零段（支持正/负电流）

    参数:
    input_file: 输入文件路径
    current_column_index: 电流所在列索引，默认为1
    start_row: 起始处理行号，默认0
    end_row: 结束处理行号，默认None表示最后一行
    min_segment_length: 最小段长度
    max_segment_length: 最大段长度
    segment_type: 'charge'（充电段，要求负值）或 'discharge'（放电段，要求正值）
    min_interval: 两个符合条件的段之间的最小间隔行数

    返回:
    [(start_index, end_index), ...]：每个段在原始数据中的实际起止索引（不扩展）
    """

    try:
        # 读取文件
        if input_file.endswith('.csv'):
            df = pd.read_csv(input_file)
        elif input_file.endswith(('.xlsx', '.xls')):
            df = pd.read_excel(input_file)
        else:
            df = pd.read_csv(input_file, sep=None, engine='python')

        # 验证范围参数
        total_rows = len(df)
        if start_row < 0 or start_row >= total_rows:
            raise ValueError("起始行超范围")
        if end_row is None:
            end_row = total_rows - 1
        elif end_row < start_row or end_row >= total_rows:
            raise ValueError("结束行不合法")

        # 截取指定范围
        truncated_df = df.iloc[start_row:end_row + 1].copy()
        current_data = truncated_df.iloc[:, current_column_index]

        # 检查段类型合法性
        if segment_type not in ['charge', 'discharge']:
            raise ValueError("段类型必须为 'charge' 或 'discharge'")

        # 初始化变量
        segments = []
        in_segment = False
        start_idx = 0
        next_search_idx = 0

        for i, value in enumerate(current_data):
            if i < next_search_idx:
                continue

            is_nonzero = value != 0 and not pd.isna(value)

            # 判断方向是否正确
            if segment_type == 'charge':
                is_correct_sign = value < 0
            else:
                is_correct_sign = value > 0

            valid_value = is_nonzero and is_correct_sign

            if not in_segment and valid_value:
                start_idx = i
                in_segment = True
            elif in_segment and (not valid_value or pd.isna(value)):
                end_idx = i - 1
                segment_length = end_idx - start_idx + 1

                segment_values = current_data.iloc[start_idx:end_idx + 1].dropna()

                # 判断长度与符号一致性
                length_valid = segment_length >= min_segment_length
                if max_segment_length is not None:
                    length_valid &= segment_length <= max_segment_length

                sign_consistent = True
                if len(segment_values) > 0:
                    if segment_type == 'charge' and (segment_values > 0).any():
                        sign_consistent = False
                    elif segment_type == 'discharge' and (segment_values < 0).any():
                        sign_consistent = False

                if length_valid and sign_consistent:
                    actual_start = start_idx + start_row
                    actual_end = end_idx + start_row
                    # 不扩展，直接返回原始段落范围
                    segments.append((actual_start, actual_end))
                    next_search_idx = start_idx + min_interval + 1

                in_segment = False

        # 处理最后一个段
        if in_segment:
            end_idx = len(current_data) - 1
            segment_length = end_idx - start_idx + 1

            segment_values = current_data.iloc[start_idx:end_idx + 1].dropna()

            length_valid = segment_length >= min_segment_length
            if max_segment_length is not None:
                length_valid &= segment_length <= max_segment_length

            sign_consistent = True
            if len(segment_values) > 0:
                if segment_type == 'charge' and (segment_values > 0).any():
                    sign_consistent = False
                elif segment_type == 'discharge' and (segment_values < 0).any():
                    sign_consistent = False

            if length_valid and sign_consistent:
                actual_start = start_idx + start_row
                actual_end = end_idx + start_row
                # 不扩展，直接返回原始段落范围
                segments.append((actual_start, actual_end))

        return segments

    except Exception as e:
        print(f"[错误] 提取失败: {e}")
        return []


def format_segments_output(segments, segment_name):
    """
    格式化输出段落信息

    参数:
    segments: 段落列表 [(start, end), ...]
    segment_name: 段落名称，如 'charge_segments' 或 'discharge_segments'

    返回:
    格式化的字符串
    """
    if not segments:
        return f"{segment_name} = []"

    # 将段落转换为 "start,end" 格式
    segment_strings = [f"{start},{end}" for start, end in segments]

    # 构建输出字符串
    output = f"{segment_name} = ["

    # 每行最多显示几个段落（可以根据需要调整）
    segments_per_line = 5

    for i in range(0, len(segment_strings), segments_per_line):
        line_segments = segment_strings[i:i + segments_per_line]
        if i == 0:
            # 第一行
            output += "; ".join(line_segments)
        else:
            # 后续行，添加适当的缩进
            output += "; \n    " + "; ".join(line_segments)

    output += "]"
    return output


# 使用示例
if __name__ == "__main__":

    # input_file: 1c_new50_0902.xlsx  1c_new_0902.xlsx  05c_new.xlsx
    # min_interval: 2600 2600 3200

    # 提取充电段
    print("提取充电段...")
    charge_segments = extract_nonzero_segments(input_file='1c_new50_0902.xlsx',
                                               current_column_index=3,
                                               segment_type='charge',
                                               min_segment_length=8,
                                               max_segment_length=12,
                                               min_interval=2600)

    # 格式化输出充电段
    charge_output = format_segments_output(charge_segments, "charge_segments")
    print(charge_output)

    print("\n" + "=" * 50 + "\n")

    # 提取放电段
    print("提取放电段...")
    discharge_segments = extract_nonzero_segments(input_file='1c_new50_0902.xlsx',
                                                  current_column_index=3,
                                                  segment_type='discharge',
                                                  min_segment_length=8,
                                                  max_segment_length=12,
                                                  min_interval=2600)

    # 格式化输出放电段
    discharge_output = format_segments_output(discharge_segments, "discharge_segments")
    print(discharge_output)
