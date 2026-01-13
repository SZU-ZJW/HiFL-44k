import json
import random
from typing import Dict, List
import os
from tqdm import tqdm
import multiprocessing as mp
from multiprocessing import Manager

from utils.gen.gen import process_entry

# 添加评分提示模板
qa_scoring_prompt = """
You are tasked with selecting the single best answer from a list of potential solutions provided for a specific code-related task.

You will be given two main sections:

1.  Task Definition & Context
  This section contains all the necessary information to understand the task you need to evaluate responses for. 
  This includes the original prompt that specifies the requirements and expected output format, the problem description you are addressing, and any relevant context like repository structure or file contents.
2.  Candidate Answers
  This section contains a list of potential solutions that were generated based on the information in the first section.

Your goal is to carefully read and understand everything presented in the Task Definition & Context section. 
This is crucial for knowing what constitutes a correct and well-formatted answer. 
Then, you must evaluate each candidate answer presented in the Candidate Answers section. 
Select the *single* candidate answer that you believe most accurately and effectively solves the problem *and* strictly adheres to the specific instructions and formatting requested within the Task Definition & Context.

---

TASK DEFINITION & CONTEXT:
{query}

---

CANDIDATE ANSWERS:
{answer}

---

**Selection Instruction:**

Based on your comprehensive evaluation of the **Task Definition & Context** and the **Candidate Answers**, select the single best candidate answer.

Provide your selection in the following **strict JSON format**. Do not include any other text, comments, or explanations outside the JSON object. The value for the "answer" key must be the exact unique identifier (e.g., "Candidate 1", "Candidate 5", "Candidate 28") corresponding to your selected best answer from the **Candidate Answers** list.

```json
{{
    "answer": "candidate X"
}}
```
"""

def load_jsonl(file_path: str) -> List[Dict]:
    """加载JSONL文件"""
    data = []
    with open(file_path, 'r', encoding='utf-8') as f:
        for line in f:
            if line.strip():
                data.append(json.loads(line))
    return data

def load_problem_statements(file_path: str) -> Dict[str, str]:
    """加载问题描述"""
    problem_statements = {}
    with open(file_path, 'r', encoding='utf-8') as f:
        for line in f:
            if line.strip():
                data = json.loads(line)
                problem_statements[data['instance_id']] = data.get('problem_statement', '')
    return problem_statements

def calculate_f1_score(prediction_elements: List[Dict], truth_elements: List[Dict]) -> float:
    """计算F1分数
    
    Args:
        prediction_elements: 预测的元素列表
        truth_elements: 真实的元素列表
    
    Returns:
        float: F1分数 (0-1之间)
    """
    # 将元素转换为可比较的格式
    def normalize_element(element):
        file = element.get("file", "")
        element_type = element.get("type", "")
        value = element.get("value", "")
        lines = tuple(sorted(element.get("lines", [])))
        return (file, element_type, value, lines)
    
    prediction_set = {normalize_element(e) for e in prediction_elements}
    truth_set = {normalize_element(e) for e in truth_elements}
    
    # 计算交集
    intersection = prediction_set.intersection(truth_set)
    
    # 计算精确率和召回率
    precision = len(intersection) / len(prediction_set) if prediction_set else 0
    recall = len(intersection) / len(truth_set) if truth_set else 0
    
    # 计算F1值
    f1 = 10 * (precision * recall) / (9 * precision + recall) if (precision + recall) > 0 else 0
    
    return f1

def format_answer(modifications: Dict[str, List[Dict]]) -> str:
    """格式化修改内容为回答字符串"""
    answer = []
    for file_path, elements in modifications.items():
        answer.append(f"{file_path}")
        for element in elements:
            element_type = element.get("type", "")
            element_value = element.get("value", "")
            answer.append(f"{element_type}: {element_value}")
        answer.append("")  # 添加空行分隔
    return "\n".join(answer).strip()


def shuffle_strings_and_find_original_highest_score_index(data):
    if not data:
        return [], None

    strings = [item[0] for item in data]
    scores = [item[1] for item in data]

    # 1. 打乱字符串列表
    shuffled_strings = strings[:]
    random.shuffle(shuffled_strings)

    # 2. 找到原始分数列表中的最高分及其索引
    highest_score = -1
    highest_score_original_index = -1

    for index, score in enumerate(scores):
        if score > highest_score:
            highest_score = score
            highest_score_original_index = index + 1  # 返回基于 1 的索引

    return shuffled_strings, highest_score_original_index


def generate_answer_from_elements(elements: List[Dict]) -> str:
    """根据元素列表生成答案字符串"""
    answer = []
    
    # 对elements进行排序，确保生成的答案是确定的
    sorted_elements = sorted(elements, key=lambda x: (x.get("file", ""), x.get("type", ""), x.get("value", "")))
    
    for element in sorted_elements:
        file_path = element.get("file", "")
        if not file_path:
            continue
            
        answer.append(file_path)
        
        if "type" in element and "value" in element:
            answer.append(f"{element['type']}: {element['value']}")
            
        if "lines" in element:
            for line in element["lines"]:
                answer.append(f"line: {line}")
                
        answer.append("")  # 添加空行分隔
    
    return "\n".join(answer).strip()

def merge_dicts(dict_a, dict_b):
    """
    合并两个字典，当键重复时，将值（列表）合并并去重。
    """
    result = dict_a.copy()  # 创建第一个字典的副本
    
    for key, value in dict_b.items():
        if key in result:
            # 如果键已存在，合并值列表并去重
            existing_values = set(result[key])  # 使用集合快速去重
            for item in value:
                if item not in existing_values:
                    result[key].append(item)
                    existing_values.add(item)
        else:
            # 如果键不存在，直接添加
            result[key] = value.copy()  # 创建值列表的副本
            
    return result

def add_unique_elements_with_set(list_a, list_b):
    set_b = set(list_b)  # 将 list_b 转换为集合
    for element in list_a:
        if element not in set_b:
            list_b.append(element)
            set_b.add(element)
    return list_b


def process_instance(args):
    """处理单个实例，返回该实例生成的所有奖励模型训练数据
    
    Args:
        args: 包含实例ID和数据字典的元组 (instance_id, correct_dict, fanli_dict, problem_statements)
    
    Returns:
        List[Dict]: 奖励模型训练数据列表
    """
    instance_id, correct_dict, fanli_dict, problem_statements = args
    result_entries = []
    
    try:
        # 准备数据
        if instance_id not in correct_dict or instance_id not in fanli_dict or instance_id not in problem_statements:
            return []
            
        correct_data = correct_dict[instance_id]
        fanli_data = fanli_dict[instance_id]
        problem_statement = problem_statements[instance_id]
        
        # 获取正确的元素
        correct_elements = correct_data.get("elements", [])
        
        file_set_list = []
        found_related_locs_list = {}
        instance_answer_list = []
        answer_score_list = []

        # 获取所有fanli的元素和它们对应的文件集合与位置信息
        fanli_elements_list = []
        fanli_file_sets = []
        fanli_locs_list = []
        final_result = []
        i = 1
        while f"fanli{i}" in fanli_data:
            fanli_elements = fanli_data[f"fanli{i}"].get("elements", [])
            if fanli_elements:
                fanli_elements_list.append(fanli_elements)
                fanli_file_sets.append(fanli_data[f"fanli{i}"].get("file_set", []))
                fanli_locs_list.append(fanli_data[f"fanli{i}"].get("found_related_locs", {}))
            i += 1
        
        if not correct_elements or not fanli_elements_list:
            return []
        
        # 创建噪音池 - 包含所有可能的文件和位置
        all_file_sets = correct_data.get("file_set", []).copy()
        all_found_related_locs = correct_data.get("found_related_locs", {}).copy()
        
        # 添加所有反例文件到噪音池
        for file_set, locs in zip(fanli_file_sets, fanli_locs_list):
            for file in file_set:
                if file not in all_file_sets:
                    all_file_sets.append(file)
            
            for file, file_locs in locs.items():
                if file not in all_found_related_locs:
                    all_found_related_locs[file] = file_locs.copy()
                else:
                    # 合并位置信息并去重
                    combined_locs = all_found_related_locs[file] + file_locs
                    all_found_related_locs[file] = list(set(combined_locs))
        
        # 辅助函数：为基础文件集添加随机噪音
        def add_random_noise(base_files, base_locs, required_files=None):
            """
            为基础文件集添加随机噪音
            
            Args:
                base_files: 基础文件集，必须保留
                base_locs: 基础位置信息，必须保留
                required_files: 必须包含的文件集（通常是答案中引用的文件）
                
            Returns:
                添加噪音后的文件集和位置信息
            """
            # 创建副本避免修改原始数据
            noisy_files = base_files.copy()
            noisy_locs = base_locs.copy()
            
            if required_files is None:
                required_files = base_files
            else:
                # 过滤掉空字符串文件名
                required_files = [f for f in required_files if f]
                
            # 确保必须包含的文件都在结果文件集中
            for file in required_files:
                if file not in noisy_files:
                    noisy_files.append(file)
                    # 如果有对应位置信息，也添加进去
                    if file in all_found_related_locs:
                        noisy_locs[file] = all_found_related_locs[file]
            
            # 创建可用的噪音文件集（排除已有文件）
            available_noise_files = [f for f in all_file_sets if f not in noisy_files]
            
            # 如果没有可用噪音文件，直接返回
            if not available_noise_files:
                return noisy_files, noisy_locs
            
            # 随机决定添加噪音的比例 (10% - 50%)
            noise_ratio = random.uniform(0.1, 0.5)
            
            # 计算要添加的噪音文件数量
            noise_count = max(1, min(int(len(noisy_files) * noise_ratio), len(available_noise_files)))
            
            # 随机选择噪音文件
            selected_noise = random.sample(available_noise_files, min(noise_count, len(available_noise_files)))
            
            # 添加噪音文件和对应的位置信息
            for file in selected_noise:
                noisy_files.append(file)
                if file in all_found_related_locs:
                    noisy_locs[file] = all_found_related_locs[file]
            
            return noisy_files, noisy_locs
        
        # 1. 完全正确答案 - 10分
        # 提取正确答案中引用的文件（过滤空字符串）
        correct_referenced_files = [element.get("file", "") for element in correct_elements if "file" in element and element.get("file")]
        
        # 随机决定是否添加噪音 (80%概率添加)
        if random.random() < 0.8:
            correct_files, correct_locs = add_random_noise(
                correct_data.get("file_set", []).copy(),
                correct_data.get("found_related_locs", {}).copy(),
                correct_referenced_files
            )
        else:
            correct_files = correct_data.get("file_set", []).copy()
            correct_locs = correct_data.get("found_related_locs", {}).copy()
            # 仍然确保包含所有引用的文件
            for file in correct_referenced_files:
                if file and file not in correct_files:
                    correct_files.append(file)
                    if file in all_found_related_locs:
                        correct_locs[file] = all_found_related_locs[file]
        
        correct_entry = {
            "instance_id": instance_id,
            "file_set": correct_files,
            "found_related_locs": correct_locs,
            "problem_statement": problem_statement
        }
        file_set_list = add_unique_elements_with_set(correct_files, file_set_list)
        found_related_locs_list = merge_dicts(correct_locs, found_related_locs_list)
            
        correct_answer = generate_answer_from_elements(correct_elements)
        answer_score_list.append((correct_answer, 10.00))
        
        # 2. 单个反例 - 随机选择一个，确保不重复选择
        # 跟踪已使用的反例索引以避免重复
        used_fanli_indices = set()
        
        if fanli_elements_list:
            # 选择一个未使用的反例索引
            available_indices = [i for i in range(len(fanli_elements_list)) if i not in used_fanli_indices]
            if not available_indices:  # 如果所有反例都已使用，重置
                available_indices = list(range(len(fanli_elements_list)))
            
            idx = random.choice(available_indices)
            used_fanli_indices.add(idx)
            
            fanli_elements = fanli_elements_list[idx]
            fanli_base_files = fanli_file_sets[idx]
            fanli_base_locs = fanli_locs_list[idx]
            
            # 提取反例答案中引用的文件（过滤空字符串）
            fanli_referenced_files = [element.get("file", "") for element in fanli_elements if "file" in element and element.get("file")]
            
            # 随机决定是否添加噪音 (70%概率添加)
            if random.random() < 0.7:
                fanli_files, fanli_locs = add_random_noise(
                    fanli_base_files.copy(),
                    fanli_base_locs.copy(),
                    fanli_referenced_files
                )
            else:
                fanli_files = fanli_base_files.copy()
                fanli_locs = fanli_base_locs.copy()
                # 确保包含所有引用的文件
                for file in fanli_referenced_files:
                    if file not in fanli_files:
                        fanli_files.append(file)
                        if file in all_found_related_locs:
                            fanli_locs[file] = all_found_related_locs[file]
            
            fanli_entry = {
                "instance_id": instance_id,
                "file_set": fanli_files,
                "found_related_locs": fanli_locs,
                "problem_statement": problem_statement
            }
            file_set_list = add_unique_elements_with_set(fanli_files, file_set_list)
            found_related_locs_list = merge_dicts(fanli_locs, found_related_locs_list)

            fanli_answer = generate_answer_from_elements(fanli_elements)
            
            f1_score = calculate_f1_score(fanli_elements, correct_elements)
            score = f1_score * 10
            answer_score_list.append((fanli_answer, score))

        # 3. 一个反例 + 一个完全正确 - 随机选择一个反例
        if fanli_elements_list:
            # 选择一个未使用的反例索引
            available_indices = [i for i in range(len(fanli_elements_list)) if i not in used_fanli_indices]
            if not available_indices:  # 如果所有反例都已使用，重置
                available_indices = list(range(len(fanli_elements_list)))
                
            idx = random.choice(available_indices)
            used_fanli_indices.add(idx)
            
            fanli_elements = fanli_elements_list[idx]
            combined_elements = correct_elements + fanli_elements
            
            # 合并文件集合和位置信息
            combined_base_files = list(set(correct_data.get("file_set", []) + fanli_file_sets[idx]))
            combined_base_locs = correct_data.get("found_related_locs", {}).copy()
            for file, locs in fanli_locs_list[idx].items():
                if file not in combined_base_locs:
                    combined_base_locs[file] = locs.copy()
                else:
                    combined_base_locs[file] = list(set(combined_base_locs[file] + locs))
            
            # 提取组合答案中引用的文件（过滤空字符串）
            combined_referenced_files = [element.get("file", "") for element in combined_elements if "file" in element and element.get("file")]
            
            # 随机决定是否添加噪音 (60%概率添加)
            if random.random() < 0.6:
                combined_files, combined_locs = add_random_noise(
                    combined_base_files.copy(), 
                    combined_base_locs.copy(),
                    combined_referenced_files
                )
            else:
                combined_files = combined_base_files.copy()
                combined_locs = combined_base_locs.copy()
                # 确保包含所有引用的文件
                for file in combined_referenced_files:
                    if file not in combined_files:
                        combined_files.append(file)
                        if file in all_found_related_locs:
                            combined_locs[file] = all_found_related_locs[file]
            
            combined_entry = {
                "instance_id": instance_id,
                "file_set": combined_files,
                "found_related_locs": combined_locs,
                "problem_statement": problem_statement
            }
            file_set_list = add_unique_elements_with_set(combined_files, file_set_list)
            found_related_locs_list = merge_dicts(combined_locs, found_related_locs_list)
            
            combined_answer = generate_answer_from_elements(combined_elements)
            combined_f1 = calculate_f1_score(combined_elements, correct_elements)
            combined_score = combined_f1 * 10
            answer_score_list.append((combined_answer, combined_score))

        # 4. 两个反例 + 一个完全正确 - 随机选择两个不同的反例
        if len(fanli_elements_list) >= 2:
            # 选择未使用的反例索引，如果不够两个，重置已使用索引
            available_indices = [i for i in range(len(fanli_elements_list)) if i not in used_fanli_indices]
            if len(available_indices) < 2:
                # 重置使用的索引并保留一个已选择的
                preserved_idx = list(used_fanli_indices)[-1] if used_fanli_indices else None
                used_fanli_indices.clear()
                if preserved_idx is not None:
                    used_fanli_indices.add(preserved_idx)
                available_indices = [i for i in range(len(fanli_elements_list)) if i not in used_fanli_indices]
            
            # 选择两个不同的索引
            indices = random.sample(available_indices, 2)
            for idx in indices:
                used_fanli_indices.add(idx)
                
            fanli_elements1 = fanli_elements_list[indices[0]]
            fanli_elements2 = fanli_elements_list[indices[1]]
            
            combined_elements = correct_elements + fanli_elements1 + fanli_elements2
            
            # 合并文件集合和位置信息
            combined_base_files = list(set(correct_data.get("file_set", []) + 
                                      fanli_file_sets[indices[0]] + 
                                      fanli_file_sets[indices[1]]))
            
            combined_base_locs = correct_data.get("found_related_locs", {}).copy()
            for idx in indices:
                for file, locs in fanli_locs_list[idx].items():
                    if file not in combined_base_locs:
                        combined_base_locs[file] = locs.copy()
                    else:
                        combined_base_locs[file] = list(set(combined_base_locs[file] + locs))
            
            # 提取组合答案中引用的文件（过滤空字符串）
            combined_referenced_files = [element.get("file", "") for element in combined_elements if "file" in element and element.get("file")]
            
            # 随机决定是否添加噪音 (50%概率添加)
            if random.random() < 0.5:
                combined_files, combined_locs = add_random_noise(
                    combined_base_files.copy(),
                    combined_base_locs.copy(),
                    combined_referenced_files
                )
            else:
                combined_files = combined_base_files.copy()
                combined_locs = combined_base_locs.copy()
                # 确保包含所有引用的文件
                for file in combined_referenced_files:
                    if file not in combined_files:
                        combined_files.append(file)
                        if file in all_found_related_locs:
                            combined_locs[file] = all_found_related_locs[file]
            
            combined_entry = {
                "instance_id": instance_id,
                "file_set": combined_files,
                "found_related_locs": combined_locs,
                "problem_statement": problem_statement
            }
            file_set_list = add_unique_elements_with_set(combined_files, file_set_list)
            found_related_locs_list = merge_dicts(combined_locs, found_related_locs_list)
            
            combined_answer = generate_answer_from_elements(combined_elements)
            combined_f1 = calculate_f1_score(combined_elements, correct_elements)
            combined_score = combined_f1 * 10
            answer_score_list.append((combined_answer, combined_score))
        
        # 5. 完全无关的错误答案 - 0分
        # 使用随机选择的几个文件，但不使用答案中引用的文件
        wrong_answer = "path/to/src/file1.py\nfunction: random_function\nline: 42\n\npath/to/src/file2.py\nclass: UnrelatedClass\nline: 99"
        
        # 安全随机选择几个文件作为展示（与答案无关的噪音文件）
        if all_file_sets:
            random_file_count = random.randint(1, min(5, len(all_file_sets)))
            random_files = random.sample(all_file_sets, random_file_count)
            random_locs = {}
            for file in random_files:
                if file in all_found_related_locs:
                    random_locs[file] = all_found_related_locs[file]
        else:
            # 退化情况：使用正确答案的文件，确保至少有内容展示
            random_files = correct_data.get("file_set", []).copy()
            random_locs = correct_data.get("found_related_locs", {}).copy()
        
        wrong_entry = {
            "instance_id": instance_id,
            "file_set": random_files,
            "found_related_locs": random_locs,
            "problem_statement": problem_statement
        }
        file_set_list = add_unique_elements_with_set(random_files, file_set_list)
        found_related_locs_list = merge_dicts(random_locs, found_related_locs_list)

        answer_score_list.append((wrong_answer, 0.00))

        final_entry = {
            "instance_id": instance_id,
            "file_set": file_set_list,
            "found_related_locs": found_related_locs_list,
            "problem_statement": problem_statement,
        }
        final_query = process_entry(final_entry)
        if not final_query:
            return []
            
        final_answer, final_score_index = shuffle_strings_and_find_original_highest_score_index(answer_score_list)
        answer_content = f"```json\n{{\n  \"answer\": \"candidate {final_score_index}\"\n}}\n```"
        candidates_str = ""
        for i, candidate in enumerate(final_answer, 1):
                candidates_str += f"candidate {i}:\n```\n{candidate}\n```\n\n"
        
        final_human_prompt = qa_scoring_prompt.format(query=final_query, answer=candidates_str)
        final_item = {
            "problem": final_human_prompt,
            "solution": answer_content,
            "messages": [
                {"role": "user", "content": final_human_prompt},
                {"role": "assistant", "content": answer_content}
            ]
        }
        final_result.append(final_item)
        return final_result
        
    except Exception as e:
        print(f"处理实例 {instance_id} 时出错: {e}")
        return []

def generate_rm_dataset_f1(correct_path, fanli_path, problem_statements_path, output_path, num_processes=None):
    """生成基于F1评分的奖励模型训练数据
    
    Args:
        correct_path: 正确答案数据路径
        fanli_path: 反例数据路径
        problem_statements_path: 问题描述数据路径
        output_path: 输出文件路径
        num_processes: 进程数量，默认为 None（自动确定最佳进程数）
    """
    # 加载数据
    print("加载数据...")
    correct_answers = load_jsonl(correct_path)
    fanli_data = load_jsonl(fanli_path)
    problem_statements = load_problem_statements(problem_statements_path)
    
    # 映射数据
    correct_dict = {item["instance_id"]: item for item in correct_answers}
    fanli_dict = {item["instance_id"]: item for item in fanli_data}
    
    # 获取需要处理的实例
    instances = list(set(correct_dict.keys()) & set(fanli_dict.keys()) & set(problem_statements.keys()))
    print(f"找到 {len(instances)} 个有效实例")
    
    # 设置进程数
    if num_processes is None:
        # 自动确定合适的进程数，但不超过CPU核心数或30
        num_processes = min(os.cpu_count() or 4, 30)
    
    # 设置批处理大小，以减少进程间通信开销
    batch_size = max(1, len(instances) // (num_processes * 4))
    
    # 准备多进程共享数据管理器
    manager = Manager()
    rm_dataset = manager.list()  # 线程安全的列表
    
    # 创建进程安全的进度条
    print(f"使用 {num_processes} 个进程处理数据...")
    
    # 将实例ID批量分组
    instance_batches = [instances[i:i + batch_size] for i in range(0, len(instances), batch_size)]
    
    # 创建进度条
    pbar = tqdm(total=len(instances), desc="生成训练数据", unit="实例")
    
    # 创建结果收集函数
    def collect_results(results):
        if results:
            rm_dataset.extend(results)
        pbar.update(len(results) if results else 0)
    
    # 使用进程池处理实例
    with mp.Pool(processes=num_processes) as pool:
        jobs = []
        
        # 提交所有批处理任务
        for batch in instance_batches:
            batch_args = [(instance_id, correct_dict, fanli_dict, problem_statements) for instance_id in batch]
            batch_results = []
            for args in batch_args:
                job = pool.apply_async(process_instance, (args,), 
                                      callback=lambda result: collect_results(result))
                jobs.append(job)
        
        # 等待所有任务完成
        for job in jobs:
            job.wait()
        
        # 更新进度条至100%完成（以防有些结果处理错误）
        pbar.n = len(instances)
        pbar.refresh()
    
    pbar.close()
    
    # 将结果转换为普通列表
    rm_dataset_list = list(rm_dataset)
    
    # 保存数据集
    os.makedirs(os.path.dirname(output_path), exist_ok=True)
    
    with open(output_path, 'w', encoding='utf-8') as f:
        for item in rm_dataset_list:
            f.write(json.dumps(item, ensure_ascii=False) + "\n")
    
    print(f"生成了 {len(rm_dataset_list)} 条奖励模型训练数据，保存在 {output_path}")
    
    # 随机打印一个结果示例
    if rm_dataset_list:
        sample_entry = random.choice(rm_dataset_list)
        print("\n=== 随机样本示例 ===")
        print("Human Query:")
        print("-" * 40)
        print(sample_entry["messages"][0]["content"])
        print("-" * 40)
        print("\nGPT Response (Score):")
        print("-" * 40)
        print(sample_entry["messages"][1]["content"])
        print("-" * 40)

if __name__ == "__main__":
    correct_path = "/home/zjw/RM/line_level/result/py_files_tree_8k_line_level_modified_line-reformat.jsonl"
    fanli_path = "./line/results/py_files_tree_8k_line_level_fanli.jsonl"
    problem_statements_path = "./element/results/keyongdapei.jsonl"
    output_path = "./final_data/GRPO/init_datasets/line_level_candidates.jsonl"
    
    # 设置MP启动方法
    mp.set_start_method('spawn', force=True)
    
    # 可以指定进程数，默认为自动确定最佳进程数
    generate_rm_dataset_f1(correct_path, fanli_path, problem_statements_path, output_path, num_processes=72) 