import json
import random
import os
import sys
from pathlib import Path
import argparse
import tqdm  # 添加tqdm库导入
from collections import defaultdict

def filter_out_test_files(structure):
    """过滤掉项目结构中的测试文件"""
    for key, value in list(structure.items()):
        if key.startswith("test"):
            del structure[key]
        elif isinstance(value, dict):
            filter_out_test_files(value)


def filter_none_python(structure):
    """过滤掉非Python文件和不包含函数/类的结构"""
    for key, value in list(structure.items()):
        if (
            not "functions" in value.keys()
            and not "classes" in value.keys()
            and not "text" in value.keys()
        ) or not len(value.keys()) == 3:
            filter_none_python(value)

            if structure[key] == {}:
                del structure[key]
        else:
            if not key.endswith(".py"):
                del structure[key]

def load_repo_structure(instance_id):
    """
    加载指定instance_id的repo结构
    
    参数:
    instance_id: 实例ID字符串
    
    返回:
    加载的JSON数据
    """
    repo_structure_path = f"/home/zjw/RM/repo_structure/{instance_id}.json"
    try:
        with open(repo_structure_path, 'r', encoding='utf-8') as f:
            data = json.load(f)
            # 应用过滤器
            filter_out_test_files(data["structure"])
            filter_none_python(data["structure"])
            return data
    except FileNotFoundError:
        print(f"错误: 找不到结构文件 {repo_structure_path}")
        sys.exit(1)
    except json.JSONDecodeError:
        print(f"错误: 无法解析JSON文件 {repo_structure_path}")
        sys.exit(1)

def get_all_code_blocks(repo_structure):
    """
    从repo结构中提取所有代码块(函数、方法、类)
    
    参数:
    repo_structure: 仓库结构JSON数据
    
    返回:
    代码块列表，每个元素包含文件路径、块类型、块名称、起始行、结束行和文本内容
    """
    code_blocks = []
    
    # 递归处理结构
    def process_structure(structure, current_path=""):
        for name, content in structure.items():
            if isinstance(content, dict):
                new_path = os.path.join(current_path, name)
                
                # 检查是否为文件(包含classes或functions键)
                if "classes" in content or "functions" in content:
                    # 处理类
                    for cls in content.get("classes", []):
                        code_blocks.append({
                            "file_path": new_path,
                            "type": "class",
                            "name": cls["name"],
                            "start_line": cls["start_line"],
                            "end_line": cls["end_line"],
                            "text": cls["text"]
                        })
                        
                        # 处理方法
                        if "methods" in cls:
                            for method in cls["methods"]:
                                code_blocks.append({
                                    "file_path": new_path,
                                    "type": "method",
                                    "name": f"{cls['name']}.{method['name']}",
                                    "start_line": method["start_line"],
                                    "end_line": method["end_line"],
                                    "text": method["text"]
                                })
                    
                    # 处理函数
                    for func in content.get("functions", []):
                        code_blocks.append({
                            "file_path": new_path,
                            "type": "function",
                            "name": func["name"],
                            "start_line": func["start_line"],
                            "end_line": func["end_line"],
                            "text": func["text"]
                        })
                else:
                    # 继续递归处理子目录
                    process_structure(content, new_path)
    
    # 开始处理结构
    process_structure(repo_structure["structure"])
    return code_blocks

def load_positive_examples(file_path):
    """
    加载正例文件，返回实例ID到正例的映射
    
    参数:
    file_path: 正例文件的路径
    
    返回:
    字典，键为实例ID，值为正例列表
    """
    positive_examples = {}
    try:
        with open(file_path, 'r', encoding='utf-8') as f:
            for line in f:
                data = json.loads(line.strip())
                instance_id = data.get("instance_id")
                elements = data.get("elements", [])
                if instance_id:
                    positive_examples[instance_id] = elements
        return positive_examples
    except Exception as e:
        print(f"加载正例文件时出错: {e}")
        return {}

def generate_counterexample(code_block, positive_elements=None):
    """
    为代码块生成反例
    
    参数:
    code_block: 代码块信息
    positive_elements: 要避开的正例元素列表
    
    返回:
    格式化的反例字典
    """
    file_path = code_block["file_path"]
    block_type = code_block["type"]
    name = code_block["name"]
    
    # 获取该代码块的起始行和结束行
    start_line = code_block["start_line"]
    end_line = code_block["end_line"]
    
    # 检查是否与正例重叠
    if positive_elements:
        for element in positive_elements:
            if (element.get("file") == file_path and 
                element.get("type") == block_type and 
                element.get("value") == name):
                # 如果完全匹配，则尝试使用不同的行号
                pos_lines = element.get("lines", [])
                possible_lines = [line for line in range(start_line, end_line + 1) if line not in pos_lines]
                
                # 如果没有可用的行号，则跳过此代码块
                if not possible_lines:
                    return None
    
    # 构建file_set
    file_set = [file_path]
    
    # 构建found_related_locs
    location_type_prefix = ""
    if block_type == "method":
        location_type_prefix = "method: "
    elif block_type == "function":
        location_type_prefix = "function: "
    elif block_type == "class":
        location_type_prefix = "class: "
    
    found_related_locs = {file_path: [f"{location_type_prefix}{name}"]}
    
    # 构建elements
    elements = []
    # 50%几率包含行号
    if random.random() < 0.5:
        # 选择1-3个随机行
        num_lines = random.randint(1, 3)
        possible_lines = list(range(start_line, end_line + 1))
        
        # 如果有正例，避开正例的行
        if positive_elements:
            for element in positive_elements:
                if (element.get("file") == file_path and 
                    element.get("type") == block_type and 
                    element.get("value") == name):
                    pos_lines = element.get("lines", [])
                    possible_lines = [line for line in possible_lines if line not in pos_lines]
        
        if possible_lines:
            lines = sorted(random.sample(possible_lines, min(num_lines, len(possible_lines))))
            elements.append({
                "file": file_path,
                "type": block_type,
                "value": name,
                "lines": lines
            })
    else:
        # 不包含行号
        elements.append({
            "file": file_path,
            "type": block_type,
            "value": name
        })
    
    return {
        "file_set": file_set,
        "found_related_locs": found_related_locs,
        "elements": elements
    }

def generate_counterexamples(instance_id, num_examples=4, positive_examples=None):
    """
    为指定实例生成多个反例
    
    参数:
    instance_id: 实例ID
    num_examples: 要生成的反例数量
    positive_examples: 要避开的正例元素列表
    
    返回:
    反例列表
    """
    repo_structure = load_repo_structure(instance_id)
    code_blocks = get_all_code_blocks(repo_structure)
    
    if not code_blocks:
        print(f"警告: 在实例 {instance_id} 中找不到代码块")
        return []
    
    # 获取该实例的正例
    instance_positives = positive_examples.get(instance_id, []) if positive_examples else []
    
    # 随机打乱代码块顺序
    random.shuffle(code_blocks)
    
    # 生成反例
    counterexamples = []
    for block in code_blocks:
        if len(counterexamples) >= num_examples:
            break
            
        example = generate_counterexample(block, instance_positives)
        if example:
            counterexamples.append(example)
    
    # 如果没有生成足够的反例，重复使用已有的反例
    while len(counterexamples) < num_examples and counterexamples:
        # 创建一个新的反例，略微修改已有的反例
        base_example = random.choice(counterexamples)
        new_example = {
            "file_set": base_example["file_set"].copy(),
            "found_related_locs": {k: v.copy() for k, v in base_example["found_related_locs"].items()},
            "elements": []
        }
        
        # 修改elements
        for element in base_example["elements"]:
            new_element = element.copy()
            # 如果有行号，修改行号
            if "lines" in new_element:
                lines = new_element["lines"]
                # 随机增加或减少一些行号
                new_lines = []
                for line in lines:
                    new_line = line + random.randint(-2, 2)
                    if new_line > 0:  # 确保行号为正
                        new_lines.append(new_line)
                if new_lines:
                    new_element["lines"] = sorted(new_lines)
                else:
                    # 如果没有有效行号，移除行号
                    del new_element["lines"]
            new_example["elements"].append(new_element)
        
        counterexamples.append(new_example)
    
    # 返回指定数量的反例
    return counterexamples[:num_examples]

def process_instances_from_file(input_file, output_file, positive_file):
    """
    从jsonl文件读取实例ID，生成反例并保存
    
    参数:
    input_file: 包含实例ID的jsonl文件路径
    output_file: 输出文件路径
    positive_file: 正例文件路径
    """
    # 加载正例
    positive_examples = load_positive_examples(positive_file)
    
    # 读取实例ID
    instance_ids = []
    try:
        with open(input_file, 'r', encoding='utf-8') as f:
            for line in f:
                data = json.loads(line.strip())
                if 'instance_id' in data:
                    instance_ids.append(data['instance_id'])
    except Exception as e:
        print(f"读取实例ID文件时出错: {e}")
        return
    
    print(f"从 {input_file} 读取了 {len(instance_ids)} 个实例ID")
    
    # 打开输出文件
    with open(output_file, 'w', encoding='utf-8') as out_f:
        # 处理每个实例，添加进度条
        for instance_id in tqdm.tqdm(instance_ids, desc="生成反例"):
            try:
                # 为每个实例生成4个反例
                counterexamples = generate_counterexamples(
                    instance_id, 
                    num_examples=4, 
                    positive_examples=positive_examples
                )
                
                # 构建输出结果
                result = {"instance_id": instance_id}
                for i, example in enumerate(counterexamples, 1):
                    result[f"fanli{i}"] = example
                
                # 写入jsonl文件
                out_f.write(json.dumps(result) + "\n")
                
                # 使用tqdm.write来避免与进度条冲突
                tqdm.tqdm.write(f"  - 实例 {instance_id}: 生成了 {len(counterexamples)} 个反例")
            except Exception as e:
                tqdm.tqdm.write(f"  - 实例 {instance_id}: 处理失败: {e}")
                # 写入空结果，确保每个实例都有一行
                result = {"instance_id": instance_id}
                for i in range(1, 5):
                    result[f"fanli{i}"] = {}
                out_f.write(json.dumps(result) + "\n")

def main():
    parser = argparse.ArgumentParser(description='生成反例数据')
    parser.add_argument('--positive_file', type=str, default="./line/results/py_files_tree_8k_line_level_modified_line.jsonl", help='正例文件路径')
    parser.add_argument('--output_file', type=str, default="./line/results/py_files_tree_8k_line_level_fanli.jsonl", help='输出文件路径')
    args = parser.parse_args()
    
    # 处理实例并生成反例
    process_instances_from_file(args.positive_file, args.output_file, args.positive_file)
    print(f"处理完成，结果已保存到 {args.output_file}")

if __name__ == "__main__":
    main()
