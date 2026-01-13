#!/usr/bin/env python
# -*- coding: utf-8 -*-

import json
import sys
import random
from tqdm import tqdm

def method_to_function(data):
    """
    将JSON数据中的'method'类型转换为'function'类型
    
    参数:
        data: 包含代码元素的JSON数据
        
    返回:
        转换后的JSON数据
    """
    # 检查是否存在code_elements键
    if "code_elements" not in data:
        return data
    
    # 遍历所有code_elements
    for file_path, elements in data["code_elements"].items():
        for i, element in enumerate(elements):
            # 如果元素类型为method，将其更改为function
            if "type" in element and element["type"] == "method":
                elements[i]["type"] = "function"
    
    return data

def process_function_values(data):
    """
    处理数据中的function类型元素:
    1. 对于value是XXX.YYY形式的function，随机决定是否将其转换为class类型
    2. 确保每个文件路径下不存在重复内容
    
    参数:
        data: 包含代码元素的JSON数据
        
    返回:
        处理后的JSON数据
    """
    # 检查是否存在code_elements键
    if "code_elements" not in data:
        return data
    
    # 遍历所有code_elements
    for file_path, elements in data["code_elements"].items():
        # 用于去重的集合
        unique_elements = set()
        processed_elements = []
        
        for element in elements:
            # 处理function类型的元素
            if "type" in element and element["type"] == "function" and "value" in element:
                value = element["value"]
                
                # 检查是否是XXX.YYY形式
                if "." in value:
                    # 随机决定是否转换为class类型
                    if random.random() < 0.5:  # 50%的概率转换
                        class_name = value.split(".")[0]
                        element = {"type": "class", "value": class_name}
                
            # 生成元素的唯一标识
            element_id = f"{element.get('type', '')}-{element.get('value', '')}"
            
            # 只添加未出现过的元素
            if element_id not in unique_elements:
                unique_elements.add(element_id)
                processed_elements.append(element)
        
        # 更新处理后的元素列表
        data["code_elements"][file_path] = processed_elements
    
    return data

def count_lines(file_path):
    """计算文件的总行数"""
    with open(file_path, 'r', encoding='utf-8') as f:
        return sum(1 for _ in f)

def process_jsonl_file(input_file, output_file):
    """处理JSONL文件并输出转换后的结果"""
    # 获取总行数用于进度条
    total_lines = count_lines(input_file)
    print(f"共发现 {total_lines} 行数据，开始处理...")
    
    with open(input_file, 'r', encoding='utf-8') as infile:
        if output_file:
            outfile = open(output_file, 'w', encoding='utf-8')
        else:
            outfile = sys.stdout
            
        try:
            # 使用tqdm创建进度条
            for line in tqdm(infile, total=total_lines, desc="处理进度"):
                line = line.strip()
                if not line:  # 跳过空行
                    continue
                
                try:
                    # 解析当前行的JSON数据
                    input_json = json.loads(line)
                    
                    # 转换method为function
                    result = method_to_function(input_json)
                    
                    # 处理function值和去重
                    result = process_function_values(result)
                    
                    # 输出转换后的JSON
                    print(json.dumps(result, ensure_ascii=False), file=outfile)
                    
                except json.JSONDecodeError as e:
                    print(f"\n错误: 解析JSON失败: {str(e)}", file=sys.stderr)
        finally:
            if output_file and outfile != sys.stdout:
                outfile.close()
    
    print(f"\n处理完成！结果已保存到: {output_file}")

def main():
    """主函数，处理命令行参数"""
    input_file = "./element/results/py_files_tree_8k_element_level_ele_set.jsonl"
    output_file = "./element/results/keyongdapei.jsonl"
    
    try:
        process_jsonl_file(input_file, output_file)
    except FileNotFoundError:
        print(f"错误: 找不到文件 '{input_file}'", file=sys.stderr)
        sys.exit(1)
    except PermissionError:
        print(f"错误: 没有权限读取文件 '{input_file}'", file=sys.stderr)
        sys.exit(1)
    except IOError as e:
        print(f"错误: 文件操作失败: {str(e)}", file=sys.stderr)
        sys.exit(1)

if __name__ == "__main__":
    main()
