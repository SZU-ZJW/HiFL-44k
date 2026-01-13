import re
import json
import logging
import time
from datetime import datetime
from tqdm import tqdm

# 配置日志
logging.basicConfig(
    level=logging.INFO, 
    format='INFO - %(message)s',
    datefmt='%Y-%m-%d %H:%M:%S'
)
logger = logging.getLogger(__name__)

def process_repo_data(repo_data, prefer_classes=False):
    """
    处理仓库数据，提取文件路径和内容，并生成YAML格式的输出
    
    参数:
    repo_data - 包含file_set和文件内容的字典
    prefer_classes - 是否优先显示类而非方法
    
    返回:
    YAML格式的相关位置列表
    """
    file_set = repo_data.get("file_set", [])
    skeleton_data = {}
    
    # 提取每个文件的内容
    for file_path in file_set:
        # 检查文件路径是否存在于repo_data中
        if file_path in repo_data:
            file_content = repo_data[file_path]
            # 使用文件内容作为骨架
            skeleton_data[file_path] = file_content
    
    # 将骨架数据转换为YAML格式
    return convert_skeleton_to_yaml(skeleton_data, prefer_classes)

def extract_code_elements(skeleton_code, file_path=""):
    """
    从代码骨架中提取所有代码元素（类、函数、变量）
    
    参数:
    skeleton_code - 代码骨架字符串
    file_path - 当前处理的文件路径（用于日志）
    
    返回:
    类、方法、变量的信息
    """
    # 处理空文件或仅注释文件
    if not skeleton_code.strip() or all(line.strip().startswith('#') for line in skeleton_code.strip().split('\n')):
        return [], [], []
    
    # 找出所有类定义
    classes = []
    class_pattern = r'class\s+(\w+)(?:\s*\([^)]*\))?:'
    class_matches = re.finditer(class_pattern, skeleton_code, re.MULTILINE)
    
    for match in class_matches:
        class_name = match.group(1)
        class_start = match.start()
        class_line = skeleton_code.count('\n', 0, class_start) + 1
        classes.append({
            'name': class_name,
            'start': class_start,
            'line': class_line
        })
    
    # 按照位置排序类
    classes.sort(key=lambda c: c['start'])
    
    # 计算每个类的结束位置
    for i in range(len(classes) - 1):
        classes[i]['end'] = classes[i + 1]['start']
    
    if classes:
        classes[-1]['end'] = len(skeleton_code)
    
    # 找出所有函数定义
    functions = []
    func_pattern = r'def\s+(\w+)\s*\('
    func_matches = re.finditer(func_pattern, skeleton_code, re.MULTILINE)
    
    for match in func_matches:
        func_name = match.group(1)
        func_start = match.start()
        func_line = skeleton_code.count('\n', 0, func_start) + 1
        
        # 计算缩进级别
        line_start = skeleton_code.rfind('\n', 0, func_start) + 1
        indentation = func_start - line_start
        
        functions.append({
            'name': func_name,
            'start': func_start,
            'line': func_line,
            'indent': indentation,
            'class': None  # 将在下一步设置类关系
        })
    
    # 找出所有全局变量
    variables = []
    var_pattern = r'^(\w+)\s*='
    var_matches = re.finditer(var_pattern, skeleton_code, re.MULTILINE)
    
    for match in var_matches:
        var_name = match.group(1)
        var_start = match.start()
        var_line = skeleton_code.count('\n', 0, var_start) + 1
        
        # 计算缩进级别
        line_start = skeleton_code.rfind('\n', 0, var_start) + 1
        indentation = var_start - line_start
        
        # 只收集顶层变量
        if indentation == 0:
            variables.append({
                'name': var_name,
                'start': var_start,
                'line': var_line
            })
    
    # 建立函数和类的关系
    for func in functions:
        # 如果函数有缩进，尝试找出它属于哪个类
        if func['indent'] > 0:
            for cls in classes:
                # 如果函数在类的范围内
                if cls['start'] < func['start'] < cls['end']:
                    func['class'] = cls['name']
                    break
    
    return classes, functions, variables

def skeleton_to_yaml_format(skeleton_data, prefer_classes=True):
    """
    将代码骨架转换为YAML格式的相关函数和变量列表
    
    参数:
    skeleton_data - 字典，键为文件路径，值为对应的代码骨架字符串
    prefer_classes - 如果为True，优先列出类而非其方法；如果为False，则只列出方法而不列类
    
    返回:
    格式化后的字符串，包含各文件的相关函数、类和变量
    """
    result = []
    total_elements = 0
    
    for file_path, skeleton_code in skeleton_data.items():
        file_elements = []
        
        # 提取代码元素
        classes, functions, variables = extract_code_elements(skeleton_code, file_path)
        
        # 添加变量
        for var in variables:
            file_elements.append(f"variable: {var['name']}")
        
        # 创建类和其方法的映射
        class_methods = {}
        for cls in classes:
            class_methods[cls['name']] = []
        
        for func in functions:
            if func['class'] is not None:
                class_methods[func['class']].append(func['name'])
        
        # 根据策略添加类或类方法
        if prefer_classes:
            # 优先添加类
            for cls in classes:
                file_elements.append(f"class: {cls['name']}")
                
            # 添加不属于任何类的函数
            for func in functions:
                if func['class'] is None:
                    file_elements.append(f"function: {func['name']}")
        else:
            # 优先添加类方法，但对于没有方法的类，添加类
            for cls_name, methods in class_methods.items():
                if methods:  # 如果类有方法
                    for method in methods:
                        file_elements.append(f"function: {cls_name}.{method}")
                else:  # 如果类没有方法
                    file_elements.append(f"class: {cls_name}")
            
            # 添加不属于任何类的独立函数
            for func in functions:
                if func['class'] is None:
                    file_elements.append(f"function: {func['name']}")
        
        # 添加文件路径和元素
        result.append(file_path)
        if file_elements:
            result.extend(sorted(file_elements))
        result.append("")  # 添加空行分隔不同文件
    
    return "\n".join(result), total_elements

def yaml_to_json_format(yaml_output):
    """
    将YAML格式的输出转换为特定的JSON格式
    
    参数:
    yaml_output - YAML格式的字符串
    
    返回:
    符合要求的JSON对象，以文件路径为键
    """
    lines = yaml_output.split('\n')
    result = {}
    
    current_file = None
    
    for line in lines:
        line = line.strip()
        if not line:
            continue
            
        # 如果是文件路径行
        if not line.startswith(('function:', 'class:', 'variable:')):
            current_file = line
            # 为每个文件初始化一个空的元素列表
            if current_file not in result:
                result[current_file] = []
            continue
            
        # 确保我们有当前文件
        if current_file is None:
            continue
            
        # 解析元素类型和值
        parts = line.split(':', 1)
        if len(parts) != 2:
            continue
            
        element_type = parts[0].strip()
        element_value = parts[1].strip()
        
        # 映射类型名称
        type_mapping = {
            'function': 'method',
            'class': 'class',
            'variable': 'variable'
        }
        
        # 添加到当前文件的元素列表
        result[current_file].append({
            "type": type_mapping.get(element_type, element_type),
            "value": element_value
        })
    
    return result

def convert_skeleton_to_yaml(skeleton_data, prefer_classes=True):
    """
    主函数：将骨架代码转换为YAML格式
    
    参数:
    skeleton_data - 字典，键为文件路径，值为对应的代码骨架
    prefer_classes - 如果为True，优先列出类；如果为False，优先列出类的方法
    
    返回:
    符合YAML格式的字符串
    """
    formatted_output, total_elements = skeleton_to_yaml_format(skeleton_data, prefer_classes)
    return formatted_output

def format_extraction_result(yaml_output):
    """格式化提取结果为简洁的显示字符串"""
    lines = yaml_output.split('\n')
    result = []
    current_file = None
    elements = []
    
    for line in lines:
        line = line.strip()
        if not line:
            continue
            
        # 如果是文件路径行
        if not line.startswith(('function:', 'class:', 'variable:')):
            if current_file and elements:
                result.append(f"{current_file} -> {', '.join(elements)}")
            current_file = line
            elements = []
        else:
            elements.append(line)
    
    # 处理最后一个文件
    if current_file and elements:
        result.append(f"{current_file} -> {', '.join(elements)}")
        
    return "\n".join(result)

def process_jsonl_file(input_path, output_path, prefer_classes=False):
    """
    处理JSONL文件中的每一行JSON对象，并将结果保存为新的JSONL文件
    
    参数:
    input_path - 输入JSONL文件路径
    output_path - 输出JSONL文件路径
    prefer_classes - 是否优先显示类
    """
    # 初始化统计
    start_time = time.time()
    logger.info(f"开始处理: {datetime.now()}")
    
    # 计算总行数
    with open(input_path, 'r', encoding='utf-8') as f:
        total_lines = sum(1 for _ in f)
    logger.info(f"输入文件包含 {total_lines} 行")
    print()  # 空行
    
    # 初始化统计计数器
    processed_count = 0
    success_count = 0
    empty_count = 0
    error_count = 0
    
    # 设置进度条
    pbar = tqdm(total=total_lines, desc="处理进度")
    
    with open(output_path, 'w', encoding='utf-8') as out_file:
        with open(input_path, 'r', encoding='utf-8') as in_file:
            for line_num, line in enumerate(in_file, 1):
                try:
                    # 更新进度条
                    pbar.update(1)
                    
                    # 跳过空行
                    if not line.strip():
                        continue
                    
                    # 解析JSON行
                    repo_data = json.loads(line)
                    instance_id = repo_data.get("instance_id", f"行 {line_num}")
                    
                    # 按照step-exact_element.log的格式显示信息
                    logger.info(" ")
                    logger.info("****************************************")
                    logger.info(f"💽 === {instance_id} ===")
                    logger.info("****************************************")
                    
                    # 为每个文件处理骨架和提取结果
                    file_set = repo_data.get("file_set", [])
                    skeleton_data = {}
                    has_element = False
                    
                    # 首先为每个文件提取骨架数据
                    for file_path in file_set:
                        if file_path in repo_data:
                            skeleton_data[file_path] = repo_data[file_path]
                    
                    # 为每个文件单独处理和展示结果
                    for file_path, skeleton in skeleton_data.items():
                        # 显示文件骨架
                        if skeleton:
                            logger.info(f"📄 SKELETON {file_path}:\n{skeleton}\n\n")
                        
                        # 为该文件提取代码元素
                        file_yaml = convert_skeleton_to_yaml({file_path: skeleton}, prefer_classes)
                        file_elements = yaml_to_json_format(file_yaml)
                        
                        # 格式化该文件的提取结果
                        file_extraction = format_extraction_result(file_yaml)
                        
                        # 显示该文件的提取结果
                        if file_extraction:
                            logger.info(f"🧐 RESULT:\n {file_extraction}")
                            has_element = True
                        else:
                            logger.info(f"❌ RESULT: \n None\n\n")
                    
                    # 处理整个实例的元素
                    yaml_output = process_repo_data(repo_data, prefer_classes)
                    code_elements = yaml_to_json_format(yaml_output)
                    
                    # 统计是否有提取结果
                    if has_element:
                        success_count += 1
                    else:
                        empty_count += 1
                    
                    # 添加代码元素到原始数据
                    output_data = repo_data.copy()
                    output_data["code_elements"] = code_elements
                    
                    # 写入到输出文件
                    out_file.write(json.dumps(output_data) + '\n')
                    processed_count += 1
                    
                except Exception as e:
                    logger.error(f"处理第 {line_num} 行时出错: {str(e)}")
                    error_count += 1
    
    # 关闭进度条
    pbar.close()
    
    # 计算处理时间
    end_time = time.time()
    duration = datetime.now() - datetime.fromtimestamp(start_time)
    
    # 显示统计结果
    logger.info("")
    logger.info("📝 统计结果:")
    logger.info(f"总实例: {total_lines} | 处理: {processed_count} | 成功: {success_count} | 空结果: {empty_count} | 失败: {error_count} | 跳过: 0 | 无结构: 0")
    logger.info(f"成功率: {success_count/processed_count*100:.1f}% | 空结果率: {empty_count/processed_count*100:.1f}% | 失败率: {error_count/processed_count*100:.1f}%")
    logger.info(f"处理结束: {datetime.now()}")
    logger.info(f"总耗时: {duration}")
    
    # 添加分隔线
    logger.info("-" * 40)
    
    return processed_count

# 示例用法
if __name__ == "__main__":
    data_path = "./element/results/py_files_tree_8k_file_level_zuhe_with_skeletons.jsonl"
    save_path = "./element/results/py_files_tree_8k_element_level_ele_set.jsonl"

    # 处理JSONL文件
    processed_count = process_jsonl_file(data_path, save_path, prefer_classes=False)
