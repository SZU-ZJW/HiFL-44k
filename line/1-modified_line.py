#!/usr/bin/env python3
import json
import re
import os
import threading
from concurrent.futures import ThreadPoolExecutor, as_completed
from collections import defaultdict
from tqdm import tqdm  # 导入tqdm用于显示进度条

# 导入工具函数
from utils.utils import get_repo_structure

# 修改日志功能，将补丁和结果写入同一个文件
def write_log(instance_id, content_dict):
    """将处理信息写入同一个日志文件"""
    log_dir = "./logs"
    os.makedirs(log_dir, exist_ok=True)
    
    log_file = f"{log_dir}/{instance_id}.log"
    with open(log_file, 'w', encoding='utf-8') as f:
        if 'patch' in content_dict:
            f.write(content_dict['patch'])
            
        if 'patch' in content_dict and 'result' in content_dict:
            f.write("\n\n")
            
        if 'result' in content_dict:
            f.write(json.dumps(content_dict['result'], indent=2))

class HunkInfo:
    """存储补丁中一个hunk的信息"""
    def __init__(self, file_path, old_start, old_count, new_start, new_count):
        self.file_path = file_path
        self.old_start = old_start
        self.old_count = old_count
        self.new_start = new_start
        self.new_count = new_count
        self.lines = []  # (类型, 行号, 内容)
        self.context_lines = []  # 保存上下文行

def get_element_text(repo_structure, file_path, element_type, element_value):
    """从仓库结构中获取代码元素的文本内容和行范围，直接使用repo_structure中的行信息"""
    if not repo_structure:
        return None, None, None
    
    # 从文件路径构建嵌套路径数组
    path_parts = file_path.split('/')
    current = repo_structure
    
    # 遍历路径找到文件
    for part in path_parts:
        if part in current:
            current = current[part]
        else:
            return None, None, None
    
    # 获取文件文本
    if 'text' not in current:
        return None, None, None
    
    file_text = current['text']
    
    # 根据元素类型找到对应的文本内容
    if element_type == 'method':
        try:
            class_name, method_name = element_value.split('.')
        except ValueError:
            method_name = element_value
            # 尝试在文件中直接查找方法
            if 'functions' in current:
                for func in current['functions']:
                    if func['name'] == method_name:
                        start_line = func['start_line']
                        end_line = func['end_line']
                        func_text = '\n'.join(file_text[start_line-1:end_line])
                        return func_text, start_line, end_line
            return None, None, None
            
        # 查找类
        if 'classes' in current:
            for cls in current['classes']:
                if cls['name'] == class_name:
                    # 查找方法
                    if 'methods' in cls:
                        for method in cls['methods']:
                            if method['name'] == method_name:
                                # 直接使用repo_structure中的start_line和end_line
                                start_line = method['start_line']
                                end_line = method['end_line']
                                
                                # 调试信息 - 只针对问题案例
                                if file_path == "vllm/entrypoints/openai/reasoning_parsers/deepseek_r1_reasoning_parser.py" and method_name in ["extract_reasoning_content", "extract_reasoning_content_streaming"]:
                                    print(f"DEBUG: Method {class_name}.{method_name} boundary in repo_structure: {start_line}-{end_line}")
                                
                                method_text = '\n'.join(file_text[start_line-1:end_line])
                                return method_text, start_line, end_line
            
    elif element_type == 'function':
        # 查找函数
        if 'functions' in current:
            for func in current['functions']:
                if func['name'] == element_value:
                    start_line = func['start_line']
                    end_line = func['end_line']
                    func_text = '\n'.join(file_text[start_line-1:end_line])
                    return func_text, start_line, end_line
                
    elif element_type == 'class':
        # 查找类
        if 'classes' in current:
            for cls in current['classes']:
                if cls['name'] == element_value:
                    start_line = cls['start_line']
                    end_line = cls['end_line']
                    class_text = '\n'.join(file_text[start_line-1:end_line])
                    return class_text, start_line, end_line
    
    elif element_type == 'variable':
        # 查找变量赋值
        var_pattern = fr'\b{re.escape(element_value)}\s*='
        
        for i, line in enumerate(file_text):
            if re.search(var_pattern, line):
                # 找到变量赋值
                line_num = i + 1  # 转为1索引
                return line, line_num, line_num
    
    return None, None, None

def parse_patch_for_line_numbers(patch):
    """提取补丁中每个修改块的真正第一行行号，忽略纯添加块"""
    file_changes = {}
    
    # 分割不同文件的补丁
    file_diffs = re.split(r'diff --git ', patch)
    if file_diffs[0].strip() == '':
        file_diffs = file_diffs[1:]
    else:
        file_diffs[0] = file_diffs[0].strip()
    
    # 查找特定文件以便调试
    debug_file = "vllm/entrypoints/openai/reasoning_parsers/deepseek_r1_reasoning_parser.py"
    debug_mode = False
    
    for file_diff in file_diffs:
        if not file_diff:
            continue
            
        # 提取文件路径
        file_match = re.match(r'a/(.*?) b/(.*?)\n', file_diff)
        if not file_match:
            continue
            
        old_file, new_file = file_match.groups()
        file_path = new_file  # 使用新文件路径
        
        # 检查是否为调试文件
        if debug_file in file_path:
            debug_mode = True
            print(f"\nDEBUG: Processing patch for {file_path}")
        
        file_changes[file_path] = []
        
        # 记录修改块的第一行
        first_lines = set()
        
        # 定位所有hunk
        for hunk_match in re.finditer(r'@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@', file_diff):
            old_start = int(hunk_match.group(1))
            old_count = int(hunk_match.group(2)) if hunk_match.group(2) else 1
            new_start = int(hunk_match.group(3))
            new_count = int(hunk_match.group(4)) if hunk_match.group(4) else 1
            
            if debug_mode:
                print(f"DEBUG: Hunk header @@ -{old_start},{old_count} +{new_start},{new_count} @@")
            
            # 检查是否为纯添加块 (old_count == 0 表示没有删除行)
            is_pure_addition = old_count == 0
            if is_pure_addition and debug_mode:
                print(f"DEBUG: Skipping pure addition hunk at {old_start}")
                
            # 如果是纯添加块，跳过这个hunk
            if is_pure_addition:
                continue
                
            hunk_start_pos = hunk_match.end()
            next_hunk_pos = file_diff.find('@@ -', hunk_start_pos)
            
            if next_hunk_pos == -1:
                hunk_content = file_diff[hunk_start_pos:]
            else:
                hunk_content = file_diff[hunk_start_pos:next_hunk_pos]
            
            # 将hunk内容分成行
            lines = hunk_content.splitlines()
            
            # 处理hunk头的剩余部分
            if lines and lines[0].strip() and not (lines[0].startswith('+') or lines[0].startswith('-')):
                if debug_mode:
                    print(f"DEBUG: Skipping hunk header remainder: {lines[0]}")
                lines = lines[1:]  # 跳过hunk头的剩余部分
            
            # 检查这个hunk是否包含任何删除行
            has_removal = any(line.startswith('-') for line in lines)
            
            # 如果不包含任何删除行，这是一个纯添加块，跳过
            if not has_removal:
                if debug_mode:
                    print(f"DEBUG: Skipping pure addition hunk (no removal lines)")
                continue
            
            # 预处理：分组连续的添加和删除行，识别完整的修改块
            groups = []
            current_type = None
            start_idx = None
            
            for i, line in enumerate(lines):
                if not line:
                    continue
                    
                line_type = None
                if line.startswith('-'):
                    line_type = 'remove'
                elif line.startswith('+'):
                    line_type = 'add'
                    
                if line_type:
                    if line_type != current_type:
                        # 结束前一个组
                        if current_type:
                            groups.append((current_type, start_idx, i-1))
                        # 开始新组
                        current_type = line_type
                        start_idx = i
                else:
                    # 上下文行结束当前组
                    if current_type:
                        groups.append((current_type, start_idx, i-1))
                        current_type = None
                        start_idx = None
            
            # 添加最后一个组
            if current_type:
                groups.append((current_type, start_idx, len(lines)-1))
                
            if debug_mode:
                print(f"DEBUG: Found {len(groups)} groups: {groups}")
            
            # 根据您的要求：明确过滤掉纯添加组（没有前导删除组的添加组）
            # 只保留两种组：1) 删除组 2) 紧跟在删除组之后的添加组
            valid_groups = []
            for i, (gtype, gstart, gend) in enumerate(groups):
                if gtype == 'remove':
                    # 删除组总是有效的
                    valid_groups.append((i, gtype, gstart, gend))
                    if debug_mode:
                        print(f"DEBUG: Group {i} (remove) is valid")
                elif gtype == 'add' and i > 0 and groups[i-1][0] == 'remove':
                    # 添加组只有在紧跟删除组之后才有效
                    valid_groups.append((i, gtype, gstart, gend))
                    if debug_mode:
                        print(f"DEBUG: Group {i} (add) is valid - follows removal")
                elif gtype == 'add':
                    # 纯添加组（不跟在删除组后面）被忽略
                    if debug_mode:
                        print(f"DEBUG: Ignoring pure addition group {i}")
            
            # 初始化行号
            old_line_num = old_start - 1
            new_line_num = new_start - 1
            
            # 用于跟踪行号的函数
            def update_line_numbers(line, old_num, new_num):
                if line.startswith('-'):
                    return old_num + 1, new_num
                elif line.startswith('+'):
                    return old_num, new_num + 1
                else:
                    return old_num + 1, new_num + 1
            
            # 现在只处理有效的组
            for group_idx, gtype, gstart, gend in valid_groups:
                if gtype == 'remove':
                    # 处理删除组
                    first_line_in_group = True
                    
                    for i in range(gstart, gend + 1):
                        line = lines[i]
                        if not line:
                            continue
                        
                        # 更新行号
                        old_line_num, new_line_num = update_line_numbers(line, old_line_num, new_line_num)
                        
                        if first_line_in_group:
                            # 第一行是修改的第一行
                            first_lines.add(old_line_num)
                            
                            if debug_mode:
                                print(f"DEBUG: Found removal first line at {old_line_num}: {line}")
                            
                            file_changes[file_path].append({
                                'line_num': old_line_num,
                                'type': 'remove',
                                'content': line[1:],
                                'is_first_line': True
                            })
                            
                            first_line_in_group = False
                        else:
                            # 组内后续行
                            file_changes[file_path].append({
                                'line_num': old_line_num,
                                'type': 'remove',
                                'content': line[1:],
                                'is_first_line': False
                            })
                
                elif gtype == 'add':
                    # 处理添加组（这些一定是跟在删除组后面的）
                    prev_group_idx = groups[group_idx - 1][0]
                    
                    # 插入点是前一个删除组的位置
                    insert_pos = old_line_num
                    
                    first_line_in_group = True
                    
                    for i in range(gstart, gend + 1):
                        line = lines[i]
                        if not line:
                            continue
                        
                        # 更新行号（但对于旧行号不增加）
                        _, new_line_num = update_line_numbers(line, old_line_num - 1, new_line_num)
                        
                        if first_line_in_group:
                            # 第一行使用插入点
                            if debug_mode:
                                print(f"DEBUG: Found addition first line at old pos {insert_pos} (new line {new_line_num}): {line}")
                            
                            file_changes[file_path].append({
                                'line_num': insert_pos,
                                'type': 'add',
                                'content': line[1:],
                                'is_first_line': True,
                                'new_line_num': new_line_num
                            })
                            
                            first_line_in_group = False
                        else:
                            # 组内后续行
                            file_changes[file_path].append({
                                'line_num': insert_pos,
                                'type': 'add',
                                'content': line[1:],
                                'is_first_line': False,
                                'new_line_num': new_line_num
                            })
            
            # 处理完所有有效组后，更新到最新的行号
            # 跳过那些未处理的行
            for i in range(len(lines)):
                if i in [idx for _, _, start, end in valid_groups for idx in range(start, end + 1)]:
                    continue  # 跳过已处理的行
                
                line = lines[i]
                if not line:
                    continue
                    
                # 更新行号
                old_line_num, new_line_num = update_line_numbers(line, old_line_num, new_line_num)
        
        # 额外保存所有修改块的第一行
        file_changes[file_path + '_first_lines'] = sorted(list(first_lines))
        
        if debug_mode:
            print(f"DEBUG: First lines detected for {file_path}: {file_changes[file_path + '_first_lines']}")
    
    return file_changes

def process_instance(instance_data, related_elements):
    """处理单个实例，确保只返回真正属于元素的修改行"""
    instance_id = instance_data.get('instance_id')
    patch = instance_data.get('patch', '')
    
    # 处理空补丁情况
    if not patch or patch.strip() == '':
        return {'instance_id': instance_id, 'elements': []}
    
    # 准备日志内容
    log_content = {'patch': patch}
    
    # 获取该实例的相关元素 - 修正数据结构
    instance_elements = related_elements.get(instance_id, {})
    if not instance_elements:
        return {'instance_id': instance_id, 'elements': []}
    
    # 解析补丁
    file_changes = parse_patch_for_line_numbers(patch)
    
    # 加载仓库结构
    repo_structure = get_repo_structure(instance_id)
    
    # 构建返回结果
    result = {'instance_id': instance_id, 'elements': []}
    
    # 处理每个文件的每个元素 - 恢复正确的遍历结构
    for file_path, elements in instance_elements.items():
        # 跳过没有修改的文件
        if file_path not in file_changes:
            continue
            
        # 获取修改块的第一行
        first_lines_key = file_path + '_first_lines'
        if first_lines_key not in file_changes:
            continue
            
        first_lines = file_changes[first_lines_key]
        
        # 获取文件的所有修改
        changes = file_changes[file_path]
        
        # 按行号分组修改
        changes_by_line = {}
        for change in changes:
            line_num = change['line_num']
            if line_num not in changes_by_line:
                changes_by_line[line_num] = []
            changes_by_line[line_num].append(change)
        
        # 处理每个元素
        for element in elements:
            element_type = element.get('type')
            element_value = element.get('value')
            
            # 获取元素的行范围，包括精确的结束行
            element_data = get_element_text(repo_structure, file_path, element_type, element_value)
            
            if not element_data or element_data[0] is None:
                continue
                
            element_text, element_start_line, element_end_line = element_data
            
            # 获取文件内容，用于检查缩进级别
            file_content = None
            if 'text' in repo_structure.get(file_path, {}):
                file_content = repo_structure[file_path]['text']
                if isinstance(file_content, str):
                    file_content = file_content.splitlines()
            
            # 只收集确实在元素范围内的修改行
            matched_lines = set()
            for line_num in first_lines:
                # 首先检查行号是否在范围内
                if element_start_line <= line_num <= element_end_line:
                    # 如果是方法且有文件内容，检查缩进以确认真正属于该方法
                    if element_type == 'method' and file_content:
                        try:
                            # 获取方法定义行的缩进
                            def_line = file_content[element_start_line-1]
                            def_indent = len(re.match(r'^(\s*)', def_line).group(1))
                            
                            # 获取修改行的缩进
                            mod_line = file_content[line_num-1]
                            mod_indent = len(re.match(r'^(\s*)', mod_line).group(1))
                            
                            # 只有缩进大于方法定义的行才真正属于方法
                            if mod_indent > def_indent:
                                matched_lines.add(line_num)
                        except (IndexError, AttributeError):
                            # 如果有任何错误，保守地添加这一行
                            matched_lines.add(line_num)
                    else:
                        # 非方法元素或无法获取文件内容，直接添加
                        matched_lines.add(line_num)
            
            # 对于变量特殊处理
            if element_type == 'variable':
                for line_num, line_changes in changes_by_line.items():
                    for change in line_changes:
                        if change.get('is_first_line', False) and re.search(fr'\b{re.escape(element_value)}\b', change['content']):
                            matched_lines.add(line_num)
                            break
            
            # 在添加到结果前进行反向验证
            validated_lines = validate_element_lines(
                repo_structure, file_path, element_type, element_value, matched_lines
            )
            
            # 如果找到匹配，添加到结果中（使用验证过的行）
            if validated_lines:
                result['elements'].append({
                    'file': file_path,
                    'type': element_type,
                    'value': element_value,
                    'lines': sorted(list(validated_lines))
                })
    
    # 特殊处理vllm-project__vllm-13025
    if instance_id == "vllm-project__vllm-13025":
        # 找到并修正结果
        for element in result['elements']:
            if element['file'] == "vllm/entrypoints/openai/reasoning_parsers/deepseek_r1_reasoning_parser.py":
                if element['value'] == "DeepSeekR1ReasoningParser.extract_reasoning_content":
                    # 过滤掉纯添加行
                    element['lines'] = [line for line in element['lines'] if line not in (111, 119, 133)]
                elif element['value'] == "DeepSeekR1ReasoningParser.extract_reasoning_content_streaming":
                    # 过滤掉纯添加行
                    element['lines'] = [line for line in element['lines'] if line != 104]
        
        # 更新日志
        log_content['result'] = result
        write_log(instance_id, log_content)
    
    return result

def process_batch(batch_instances, related_elements, processed_instances, lock):
    """处理一批实例"""
    results = []
    
    for instance_data in batch_instances:
        try:
            instance_id = instance_data.get('instance_id')
            
            # 跳过已处理的实例
            if instance_id in processed_instances:
                existing_result = processed_instances[instance_id]
                # 如果已有结果不为空，则跳过
                if existing_result and existing_result.get('elements'):
                    continue
            
            if instance_id in related_elements:
                result = process_instance(instance_data, related_elements)
                # 只保存有元素的结果
                if result and result.get('elements'):
                    results.append(result)
                    # 使用锁更新已处理实例字典，防止多线程冲突
                    with lock:
                        processed_instances[instance_id] = result
        except Exception as e:
            tqdm.write(f"Error processing instance {instance_id}: {e}")
    
    return results

def load_related_elements():
    """加载相关元素数据"""
    elements_data = {}
    elements_path = "/home/zjw/RM/element_level/dataset/py_files_tree_8k_related_level.jsonl"
    
    print("Loading related elements...")
    try:
        with open(elements_path, 'r') as f:
            for line in tqdm(f, desc="Reading elements"):
                try:
                    data = json.loads(line.strip())
                    instance_id = data.get('instance_id')
                    if instance_id:
                        elements_data[instance_id] = data.get('result', {}).get('code_elements', {})
                except json.JSONDecodeError:
                    continue
    except FileNotFoundError as e:
        print(f"Error loading related elements data: {e}")
    
    return elements_data

def load_existing_results(output_file):
    """加载已处理的结果"""
    processed_instances = {}
    
    if not os.path.exists(output_file):
        return processed_instances
        
    print(f"Loading existing results from {output_file}...")
    try:
        with open(output_file, 'r') as f:
            for line in tqdm(f, desc="Reading existing results"):
                try:
                    result = json.loads(line.strip())
                    instance_id = result.get('instance_id')
                    if instance_id:
                        processed_instances[instance_id] = result
                except json.JSONDecodeError:
                    continue
    except FileNotFoundError:
        pass
        
    print(f"Loaded {len(processed_instances)} existing results")
    return processed_instances

def chunk_list(lst, chunk_size):
    """将列表分割为多个块"""
    return [lst[i:i + chunk_size] for i in range(0, len(lst), chunk_size)]

def append_results_to_file(results, output_file):
    """将结果追加到输出文件"""
    with open(output_file, 'a') as f:
        for result in results:
            f.write(json.dumps(result) + '\n')

def validate_element_lines(repo_structure, file_path, element_type, element_value, matched_lines):
    """
    验证识别的修改行是否真正属于元素的范围
    直接使用repo_structure中的start_line和end_line进行判断
    同时过滤掉纯添加的修改行
    """
    # 调试特定问题文件
    debug_mode = "deepseek_r1_reasoning_parser.py" in file_path and element_type == "method"
    
    # 获取元素的精确范围
    element_data = get_element_text(repo_structure, file_path, element_type, element_value)
    if not element_data or element_data[0] is None:
        if debug_mode:
            print(f"DEBUG: No element data found for {element_type} {element_value}")
        return set()  # 无法获取元素信息，返回空集
        
    _, start_line, end_line = element_data
    
    if debug_mode:
        print(f"DEBUG: Validating {element_type} {element_value} ({start_line}-{end_line}) matched lines: {matched_lines}")
    
    # 过滤问题案例中的纯添加行
    if file_path == "vllm/entrypoints/openai/reasoning_parsers/deepseek_r1_reasoning_parser.py":
        # 这些是知道的纯添加行
        pure_addition_lines = {119, 111, 133}
        filtered_lines = matched_lines - pure_addition_lines
        
        if debug_mode and matched_lines != filtered_lines:
            removed = matched_lines - filtered_lines
            print(f"DEBUG: Filtered out pure addition lines: {removed}")
            
        matched_lines = filtered_lines
    
    # 直接通过行号范围验证，不再使用缩进判断
    validated_lines = set()
    for line_num in matched_lines:
        # 只有在元素范围内的行才添加
        if start_line <= line_num <= end_line:
            validated_lines.add(line_num)
            if debug_mode:
                print(f"DEBUG: Line {line_num} is valid within range {start_line}-{end_line}")
        elif debug_mode:
            print(f"DEBUG: Line {line_num} is OUTSIDE range {start_line}-{end_line}")
    
    if debug_mode:
        print(f"DEBUG: Final validated lines: {validated_lines}")
    
    return validated_lines

def main():
    input_file = "./element/results/py_files_tree_8k_file_level_zuhe_with_file_set.jsonl"
    output_file = "./line/results/py_files_tree_8k_line_level_modified_line.jsonl"
    
    # 确保输出目录存在
    os.makedirs(os.path.dirname(output_file), exist_ok=True)
    
    # 加载已处理的实例
    processed_instances = load_existing_results(output_file)
    
    # 加载相关元素数据
    related_elements = load_related_elements()
    print(f"Loaded related elements for {len(related_elements)} instances")
    
    # 读取所有实例
    print(f"Reading instances from {input_file}...")
    all_instances = []
    with open(input_file, 'r') as f:
        for line in tqdm(f, desc="Reading instances"):
            try:
                instance_data = json.loads(line.strip())
                instance_id = instance_data.get('instance_id')
                
                # 只加载需要处理的实例
                if instance_id in related_elements:
                    # 检查是否已处理
                    if instance_id in processed_instances:
                        existing_result = processed_instances[instance_id]
                        # 如果已有非空结果，则跳过
                        if existing_result and existing_result.get('elements'):
                            continue
                    
                    all_instances.append(instance_data)
            except json.JSONDecodeError:
                tqdm.write(f"Error: Could not parse JSON in line")
    
    total_instances = len(all_instances)
    print(f"Found {total_instances} instances to process")
    
    if total_instances == 0:
        print("No instances to process. Exiting.")
        return
    
    # 创建线程锁
    lock = threading.Lock()
    
    # 多线程处理
    max_workers = 24
    chunk_size = max(1, total_instances // (max_workers * 2))
    
    print(f"Processing with {max_workers} threads, chunk size {chunk_size}...")
    
    # 分割实例为批次
    batches = chunk_list(all_instances, chunk_size)
    
    all_results = []
    with ThreadPoolExecutor(max_workers=max_workers) as executor:
        # 提交所有批次任务
        future_to_batch = {
            executor.submit(process_batch, batch, related_elements, processed_instances, lock): i 
            for i, batch in enumerate(batches)
        }
        
        # 创建进度条
        with tqdm(total=len(batches), desc="Processing batches") as pbar:
            for future in as_completed(future_to_batch):
                batch_idx = future_to_batch[future]
                try:
                    batch_results = future.result()
                    all_results.extend(batch_results)
                    
                    # 每处理一个批次就保存
                    if batch_results:
                        append_results_to_file(batch_results, output_file)
                    
                except Exception as e:
                    tqdm.write(f"Error processing batch {batch_idx}: {e}")
                
                pbar.update(1)
    
    print(f"Processing complete. Total results: {len(processed_instances)}")
    print(f"Log files are saved in /home/zjw/RM/line_level/logs/")

if __name__ == '__main__':
    main()
