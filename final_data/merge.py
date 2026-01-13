import json
import argparse
import os
import random  # 添加random模块
from tqdm import tqdm

def count_lines(file_path):
    """计算文件行数"""
    with open(file_path, 'r', encoding='utf-8') as f:
        return sum(1 for _ in f)

def merge_jsonl_files(input_files, output_file, check_json=True, shuffle=False):
    """
    合并多个JSONL文件到一个输出文件
    
    参数:
    - input_files: 输入文件路径列表
    - output_file: 输出文件路径
    - check_json: 是否检查每行是否为合法的JSON
    - shuffle: 是否打乱输出文件中的行
    """
    total_lines = 0
    valid_lines = 0
    error_lines = 0
    
    # 计算总行数用于进度显示
    total_count = sum(count_lines(f) for f in input_files if os.path.exists(f))
    print(f"共找到 {total_count} 行数据需要合并")
    
    # 确保输出目录存在
    os.makedirs(os.path.dirname(os.path.abspath(output_file)), exist_ok=True)
    
    # 如果需要打乱，先将所有有效行收集到一个列表中
    all_lines = []
    
    # 创建进度条
    with tqdm(total=total_count, desc="读取数据") as pbar:
        for input_file in input_files:
            if not os.path.exists(input_file):
                print(f"警告: 文件 {input_file} 不存在，跳过")
                continue
            
            try:
                with open(input_file, 'r', encoding='utf-8') as infile:
                    for line in infile:
                        line = line.strip()
                        if not line:  # 跳过空行
                            continue
                        
                        total_lines += 1
                        
                        # 检查是否为有效的JSON
                        if check_json:
                            try:
                                json.loads(line)
                                valid_lines += 1
                                all_lines.append(line)
                            except json.JSONDecodeError:
                                error_lines += 1
                                print(f"警告: 文件 {input_file} 中发现无效JSON: {line[:50]}...")
                                continue
                        else:
                            valid_lines += 1
                            all_lines.append(line)
                        
                        pbar.update(1)
            
            except Exception as e:
                print(f"处理文件 {input_file} 时出错: {str(e)}")
    
    # 如果需要打乱，则随机打乱所有行
    if shuffle:
        print("正在打乱数据...")
        random.shuffle(all_lines)
    
    # 写入输出文件
    with tqdm(total=len(all_lines), desc="写入数据") as pbar:
        with open(output_file, 'w', encoding='utf-8') as outfile:
            for line in all_lines:
                outfile.write(line + '\n')
                pbar.update(1)
    
    print(f"合并完成: 总行数 {total_lines}, 有效行数 {valid_lines}, 错误行数 {error_lines}")
    print(f"合并结果已保存到: {output_file}")
    if shuffle:
        print(f"数据已随机打乱")

def main():
    input = [
        "./final_data/GRPO/init_datasets/file_level_candidates.jsonl",
        "./final_data/GRPO/init_datasets/irrelevant_file_candidates.jsonl",
        "./final_data/GRPO/init_datasets/element_level_candidates.jsonl",
        "./final_data/GRPO/init_datasets/line_level_candidates.jsonl"
    ]
    output = "./final_data/HiFL-data.jsonl"
    no_check = True
    shuffle = True  # 默认不打乱
    
    merge_jsonl_files(input, output, not no_check, shuffle)

if __name__ == '__main__':
    main()
