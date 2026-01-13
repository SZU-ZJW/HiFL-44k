import json
import yaml
from typing import List
import random
from tqdm import tqdm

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

def load_yaml(file_path: str):
    """加载YAML文件"""
    with open(file_path,'r') as file:
        return yaml.safe_load(file)
    
def load_jsonl(file_path: str):
    """加载JSONL文件"""
    with open(file_path,'r') as file:
        return [json.loads(line) for line in file]

def normalize_candidate(candidate):
    """
    将候选答案标准化为换行符分隔的文本格式
    
    参数:
        candidate: 候选答案，可能是列表或字符串
        
    返回:
        标准化后的字符串
    """
    if isinstance(candidate, list):
        # 列表格式转换为换行符分隔的文本
        return '\n'.join(candidate)
    return candidate

def generate_human_value_with_candidates(template: str, problem_statement: str, structure: str, candidates: List[str]) -> str:
    """生成包含多个候选答案的人类提示内容"""
    query = template.format(problem_statement=problem_statement, structure=structure)
    candidates_str = ""
    
    for i, candidate in enumerate(candidates, 1):
        # 确保候选答案是标准格式
        normalized_candidate = normalize_candidate(candidate)
        candidates_str += f"candidate {i}:\n```\n{normalized_candidate}\n```\n\n"
    
    return qa_multi_candidates_scoring_prompt.format(query=query, candidates=candidates_str)

def generate_candidates_score_json(best_candidate: str) -> str:
    """
    生成最佳候选答案的JSON字符串
    
    参数:
        best_candidate: 最佳候选答案的编号
        
    返回:
        带有代码块标记的格式化JSON字符串
    """
    json_content = {
        "answer": best_candidate
    }
    
    json_str = json.dumps(json_content, indent=2)
    return f"```json\n{json_str}\n```"

def main():
    """主函数，处理数据并生成训练数据"""
    data_path = "./irrelevant/results/score_PRF.jsonl"
    prompt_path = "./prompt/irrelevant_files.yaml"
    save_path = "./final_data/GRPO/init_datasets/irrelevant_file_candidates.jsonl"

    data = load_jsonl(data_path)
    prompt = load_yaml(prompt_path)["obtain_irrelevant_files_prompt"]
    
    rm_data = []
    
    print("开始生成训练数据...")
    for item in tqdm(data, desc="处理实例"):
        problem_statement = item["problem_statement"]
        structure = item["structure"]
        
        # 收集所有可用的候选答案
        candidates = []
        scores = []
        
        # 从irrelevant1到irrelevant10收集候选答案
        for i in range(1, 11):
            key = f'irrelevant{i}'
            eval_key = f'{key}_eval'
            
            if key in item and eval_key in item:
                # 获取候选答案，可能是列表或字符串
                candidate_answer = item[key]
                # 保存原始格式以便后续比较
                candidates.append(candidate_answer)
                scores.append({
                    "completeness_score": item[eval_key]["completeness_score"],
                    "accuracy_score": item[eval_key]["accuracy_score"],
                    "final_score": item[eval_key]["final_score"]
                })
        
        # 添加一个明显错误的候选答案
        wrong_answer = "src/\nREADME.md\npackage.json\nlib/\n.gitignore"
        candidates.append(wrong_answer)
        scores.append({
            "completeness_score": 0.0,
            "accuracy_score": 0.0,
            "final_score": 0.0
        })
        
        # 确保有足够的候选答案
        if len(candidates) >= 2:
            # 找出最佳候选答案（最高分）
            best_idx = 0
            max_score = scores[0]["final_score"]
            
            for i, score in enumerate(scores[1:], 1):
                if score["final_score"] > max_score:
                    max_score = score["final_score"]
                    best_idx = i
                    
            # 记录最佳候选答案的内容（原始格式）
            best_content = candidates[best_idx]
            
            # 随机打乱候选答案和分数
            combined = list(zip(candidates, scores))
            random.shuffle(combined)
            candidates, scores = zip(*combined)
            candidates = list(candidates)
            scores = list(scores)
            
            # 找出打乱后的最佳候选答案索引
            # 对比时需要考虑不同格式的情况
            for idx, candidate in enumerate(candidates):
                if isinstance(best_content, list) and isinstance(candidate, list):
                    # 两者都是列表，比较内容
                    if set(best_content) == set(candidate):
                        new_best_idx = idx
                        break
                elif not isinstance(best_content, list) and not isinstance(candidate, list):
                    # 两者都是字符串，直接比较
                    if best_content == candidate:
                        new_best_idx = idx
                        break
                else:
                    # 一个是列表，一个是字符串，需要标准化后比较
                    normalized_best = normalize_candidate(best_content)
                    normalized_candidate = normalize_candidate(candidate)
                    if normalized_best == normalized_candidate:
                        new_best_idx = idx
                        break
            else:
                # 如果没有找到匹配项（不应该发生），使用第一个
                new_best_idx = 0
            
            best_candidate = f"candidate {new_best_idx + 1}"
            
            # 为打乱后的候选答案添加ID
            for i, score in enumerate(scores):
                score["id"] = f"candidate {i+1}"
                
            # 生成问题和答案
            query = generate_human_value_with_candidates(prompt, problem_statement, structure, candidates)
            score_content = generate_candidates_score_json(best_candidate)
            
            rm_item = {
                "problem": query,
                "solution": score_content,
                "messages": [
                    {
                        "content": query,
                        "role": "user"
                    },
                    {
                        "content": score_content,
                        "role": "assistant"
                    }
                ]
            }
            rm_data.append(rm_item)
    
    print("正在保存数据...")
    with open(save_path, 'w') as file:
        for item in rm_data:
            json.dump(item, file)
            file.write('\n')
            
    print(f"已生成 {len(rm_data)} 条训练数据，保存在 {save_path}")
    
    # 随机展示一条生成的数据
    if rm_data:
        print("\n随机展示一条生成的数据:")
        sample_data = random.choice(rm_data)
        print("Human 提问 (包含query和candidates):")
        print(sample_data["messages"][0]["content"])
        print("\nGPT 回答 (最佳候选项):")
        print(sample_data["messages"][1]["content"])

if __name__ == "__main__":
    main() 