import yaml
import json
import os
from tqdm import tqdm
import concurrent.futures
from utils.utils import get_repo_files, get_skeleton, get_repo_structure

def load_yaml(file_path: str):
    with open(file_path,'r') as file:
        return yaml.safe_load(file)

def load_jsonl_entries(file_path: str):
    entries = []
    with open(file_path, 'r') as file:
        for line in file:
            entries.append(json.loads(line))
    return entries

def process_entry(entry):
    """处理单个数据条目"""
    instance_id = entry.get("instance_id")
    file_set = entry.get("file_set", [])
    
    if not instance_id or not file_set:
        return None, f"跳过条目：{instance_id} - 缺少必要信息"
    
    # 创建输出数据，复制原始数据
    output_data = entry.copy()
    success_flag = True  # 标记是否成功处理
    error_msg = None
    
    try:
        structure = get_repo_structure(instance_id)
        
        # 单独处理每个文件
        for file_path in file_set:
            try:
                # 获取单个文件内容
                single_file_list = [file_path]
                single_file_contents = get_repo_files(structure, single_file_list)
                
                if file_path in single_file_contents:
                    # 生成该文件的skeleton
                    skeleton = get_skeleton(
                        single_file_contents[file_path],
                        compress_assign=True,
                        total_lines=30,
                        prefix_lines=10,
                        suffix_lines=10,
                    )
                    
                    # 将文件路径作为键，skeleton作为值添加到输出数据
                    output_data[file_path] = skeleton
                else:
                    error_msg = f"警告：无法获取文件 {file_path} 的内容"
                    success_flag = False  # 有文件内容获取失败，标记为处理失败
            
            except Exception as e:
                error_msg = f"处理文件 {file_path} 时出错: {e}"
                success_flag = False  # 处理文件出错，标记为处理失败
                
    except Exception as e:
        error_msg = f"处理 {instance_id} 时出错: {e}"
        success_flag = False  # 处理实例出错，标记为处理失败
    
    if success_flag:
        return output_data, None
    else:
        return None, error_msg

# 文件路径
jsonl_file_path = "./element/results/py_files_tree_8k_file_level_zuhe_with_file_set.jsonl"
output_jsonl_path = "./element/results/py_files_tree_8k_file_level_zuhe_with_skeletons.jsonl"

# 加载所有数据条目
entries = load_jsonl_entries(jsonl_file_path)
print(f"加载了 {len(entries)} 个实例")

# 记录成功和失败的计数
success_count = 0
error_count = 0

# 设置进程数量 - 可根据CPU核心数调整
max_workers = os.cpu_count()
print(f"使用 {max_workers} 个并行处理进程")

# 打开输出文件
with open(output_jsonl_path, 'w') as output_file:
    # 创建进程池
    with concurrent.futures.ProcessPoolExecutor(max_workers=max_workers) as executor:
        # 提交所有任务
        future_to_entry = {executor.submit(process_entry, entry): entry for entry in entries}
        
        # 使用tqdm显示进度
        for future in tqdm(concurrent.futures.as_completed(future_to_entry), total=len(entries), desc="处理实例"):
            try:
                result, error = future.result()
                if result:
                    output_file.write(json.dumps(result) + '\n')
                    success_count += 1
                else:
                    if error:
                        print(error)
                    error_count += 1
            except Exception as exc:
                print(f'处理过程发生异常: {exc}')
                error_count += 1

print(f"所有实例处理完成，成功：{success_count}，失败：{error_count}")
print(f"结果已保存到 {output_jsonl_path}")
