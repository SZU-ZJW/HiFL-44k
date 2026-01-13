import json
import yaml
import os
import random
from tqdm import tqdm
from typing import Dict, List, Tuple

# 添加多候选答案评分提示模板
qa_multi_candidates_scoring_prompt = """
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
{candidates}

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


def load_yaml(template_path):
    """加载提示模板"""
    with open(template_path, 'r') as f:
        template_data = yaml.safe_load(f)
    return template_data['related_functions_and_vars_prompt']

def read_jsonl(file_path):
    """读取jsonl文件"""
    data = []
    with open(file_path, 'r') as f:
        for line in f:
            if line.strip():
                data.append(json.loads(line))
    return data

def calculate_scores(prediction_elements: Dict[str, List[Dict]], truth_elements: Dict[str, List[Dict]]) -> Tuple[float, float, float]:
    """计算准确性、完整性和最终分数
    
    Args:
        prediction_elements: 预测的元素字典 {file_path: [elements]}
        truth_elements: 真实的元素字典 {file_path: [elements]}
    
    Returns:
        Tuple[float, float, float]: (accuracy_score, completeness_score, final_score)
    """
    def normalize_element(element):
        file = element.get("file", "")
        element_type = element.get("type", "")
        value = element.get("value", "")
        lines = tuple(sorted(element.get("lines", [])))
        return (file, element_type, value, lines)
    
    # 将所有元素合并到集合中
    prediction_set = set()
    truth_set = set()
    
    for elements_list in prediction_elements.values():
        prediction_set.update(normalize_element(e) for e in elements_list)
    
    for elements_list in truth_elements.values():
        truth_set.update(normalize_element(e) for e in elements_list)
    
    # 计算交集
    intersection = prediction_set.intersection(truth_set)
    
    # 计算准确性（precision）和完整性（recall）
    accuracy = len(intersection) / len(prediction_set) if prediction_set else 0
    completeness = len(intersection) / len(truth_set) if truth_set else 0
    
    # 计算最终分数
    if accuracy + completeness > 0:
        final_score = 0.8 * completeness + (2 * accuracy * completeness) / (9 * accuracy + completeness)
    else:
        final_score = 0
    
    return round(accuracy, 2), round(completeness, 2), round(final_score, 2)

def generate_score_json_with_markers(completeness_score: float, accuracy_score: float, final_score: float) -> str:
    """生成包含评分信息的JSON字符串，带有代码块标记"""
    json_content = {
        "completeness_score": round(completeness_score, 2),
        "accuracy_score": round(accuracy_score, 2),
        "final_score": round(final_score, 2)
    }
    
    json_str = json.dumps(json_content, indent=2)
    return f"```json\n{json_str}\n```"

def generate_candidates_score_json(best_candidate: str) -> str:
    """生成多候选答案评分的JSON字符串
    
    Args:
        best_candidate: 最佳候选答案的标识符（如 "candidate 1"）
        
    Returns:
        str: 带有代码块标记的JSON字符串
    """
    json_content = {
        "answer": best_candidate
    }
    
    json_str = json.dumps(json_content, indent=2)
    return f"```json\n{json_str}\n```"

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

def generate_human_value_with_candidates(template: str, problem_statement: str, file_contents: Dict[str, str], candidates: List[Dict[str, List[Dict]]]) -> str:
    """生成包含多个候选答案的人类提示内容
    
    Args:
        template: 提示模板
        problem_statement: 问题描述
        file_contents: 所有可用的文件内容
        candidates: 候选答案列表，每个答案是一个修改内容字典
        
    Returns:
        str: 包含多个候选答案的人类提示内容
    """
    # 获取所有候选答案中提到的文件
    answer_files = set()
    for candidate in candidates:
        answer_files.update(candidate.keys())
    
    # 随机选择一些其他文件
    other_files = [f for f in file_contents.keys() if f not in answer_files]
    if other_files:
        # 随机选择0-3个其他文件
        num_other = random.randint(0, min(2, len(other_files)))
        selected_other = random.sample(other_files, num_other)
    else:
        selected_other = []
    
    # 将所有要展示的文件合并并随机打乱顺序
    all_files_to_show = list(answer_files) + selected_other
    random.shuffle(all_files_to_show)
    
    # 创建文件内容字符串
    file_content_str = ""
    for file_name in all_files_to_show:
        if file_name in file_contents:
            file_content_str += f"\n### File: {file_name} ###\n{file_contents[file_name]}"
    
    # 生成query
    query = template.format(
        problem_statement=problem_statement,
        file_contents=file_content_str
    )
    
    # 格式化候选答案
    candidates_str = ""
    for i, candidate in enumerate(candidates, 1):
        formatted_answer = format_answer(candidate)
        candidates_str += f"candidate {i}:\n```\n{formatted_answer}\n```\n\n"
    
    # 返回完整的提示
    return qa_multi_candidates_scoring_prompt.format(query=query, candidates=candidates_str)

def generate_rm_data_with_candidates(template_path: str, skeleton_path: str, zuhe_results_path: str, output_path: str):
    """生成包含多候选答案的奖励模型训练数据
    
    Args:
        template_path: 提示模板文件路径
        skeleton_path: 包含问题描述和文件内容的文件路径
        zuhe_results_path: 包含预测结果的文件路径
        output_path: 输出文件路径
    """
    # 加载模板和数据
    template = load_yaml(template_path)
    
    # 读取骨架数据（包含问题描述和文件内容）
    print("加载骨架数据...")
    skeletons = {}
    with open(skeleton_path, 'r') as f:
        for line in f:
            if line.strip():
                data = json.loads(line)
                instance_id = data["instance_id"]
                # 提取问题描述和文件内容
                skeletons[instance_id] = {
                    "problem_statement": data.get("problem_statement", ""),
                    "file_contents": {k: v for k, v in data.items() 
                                   if k not in ["repo", "instance_id", "base_commit", "problem_statement", "patch", "test_patch", "file_set", "pred0", "pred1", "pred2", "pred3"]}
                }
    
    # 读取组合结果数据
    print("加载预测结果...")
    rm_data = []
    with open(zuhe_results_path, 'r') as f:
        for line in tqdm(f, desc="处理实例"):
            if not line.strip():
                continue
                
            data = json.loads(line)
            instance_id = data.get("instance_id")
            
            # 获取该实例的骨架数据
            skeleton = skeletons.get(instance_id)
            if not skeleton:
                print(f"警告：找不到实例 {instance_id} 的骨架数据")
                continue
            
            problem_statement = skeleton["problem_statement"]
            file_contents = skeleton["file_contents"]
            
            # 收集所有候选答案
            candidates = []
            candidates_scores = []
            
            # 处理每个组合作为候选答案
            for i in range(1, 6):  # 处理5个组合
                combination_key = f"combination{i}"
                if combination_key in data and data[combination_key]:
                    combination = data[combination_key]
                    modifications = combination.get("modifications", {})
                    if modifications == {}:
                        continue
                    
                    # 获取组合的评估结果
                    eval_key = f"{combination_key}_eval"
                    if eval_key in combination:
                        eval_data = combination[eval_key]
                        accuracy = eval_data.get("precision", 0.0)
                        completeness = eval_data.get("recall", 0.0)
                        final_score = eval_data.get("f1", 0.0)
                        
                        candidates.append(modifications)
                        candidates_scores.append({
                            "completeness_score": round(completeness, 2),
                            "accuracy_score": round(accuracy, 2),
                            "final_score": round(final_score, 2)
                        })
            
            # 添加一个随机生成的无效答案
            if len(candidates) >= 1:
                # 创建一个随机无效答案
                invalid_modifications = {}
                if candidates and len(candidates[0]) > 0:
                    # 从第一个候选答案中获取一个文件路径
                    sample_file = list(candidates[0].keys())[0]
                    invalid_modifications[sample_file] = [
                        {
                            "type": "function",
                            "value": "random_function_name",
                            "lines": [random.randint(1, 100), random.randint(101, 200)]
                        }
                    ]
                
                candidates.append(invalid_modifications)
                candidates_scores.append({
                    "completeness_score": 0.0,
                    "accuracy_score": 0.0,
                    "final_score": 0.0
                })
            
            # 如果至少有两个候选答案，创建一个训练数据项
            if len(candidates) >= 2:
                # 找出最佳候选答案的索引
                best_idx = 0
                max_score = candidates_scores[0]["final_score"]
                
                for i, score in enumerate(candidates_scores[1:], 1):
                    if score["final_score"] > max_score:
                        max_score = score["final_score"]
                        best_idx = i
                
                # 记录最佳候选答案
                best_candidate_content = candidates[best_idx]
                
                # 打乱候选答案和评分
                combined = list(zip(candidates, candidates_scores))
                random.shuffle(combined)
                candidates, candidates_scores = zip(*combined)
                candidates = list(candidates)
                candidates_scores = list(candidates_scores)
                
                # 找出打乱后最佳候选答案的新索引
                for i, candidate in enumerate(candidates):
                    if candidate == best_candidate_content:
                        best_candidate = f"candidate {i+1}"
                        break
                
                # 生成多候选答案的人类提示
                human_prompt = generate_human_value_with_candidates(
                    template, 
                    problem_statement, 
                    file_contents, 
                    candidates
                )
                
                # 生成评分JSON
                score_content = generate_candidates_score_json(best_candidate)
                
                # 创建训练样本
                rm_item = {
                    "problem": human_prompt,
                    "solution": score_content,
                    "messages": [
                        {
                            "content": human_prompt,
                            "role": "user"
                        },
                        {
                            "content": score_content,
                            "role": "assistant"
                        }
                    ]
                }
                rm_data.append(rm_item)
    
    # 保存结果
    print("正在保存数据...")
    os.makedirs(os.path.dirname(output_path), exist_ok=True)
    with open(output_path, 'w') as f:
        for item in rm_data:
            json.dump(item, f, ensure_ascii=False)
            f.write('\n')
    
    print(f"已生成 {len(rm_data)} 条训练数据，保存在 {output_path}")
    
    # 随机展示一条保存的内容
    if rm_data:
        print("\n随机展示一条生成的数据:")
        sample_data = random.choice(rm_data)
        print("\nUser 提问 (包含query和candidates):")
        print(sample_data["messages"][0]["content"])
        print("\nGPT 回答 (选择最佳候选项):")
        print(sample_data["messages"][1]["content"])

if __name__ == "__main__":
    template_path = "./prompt/related_level.yaml"
    skeleton_path = "./element/results/py_files_tree_8k_file_level_zuhe_with_skeletons.jsonl"
    zuhe_results_path = "./element/results/new-zuhe_metrics-PRF.json"
    output_path = "./final_data/GRPO/init_datasets/element_level_candidates.jsonl"
    
    # 使用带候选答案的版本生成数据
    generate_rm_data_with_candidates(template_path, skeleton_path, zuhe_results_path, output_path) 

