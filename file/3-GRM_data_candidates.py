import json
import yaml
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

def load_template(template_path):
    """加载提示模板"""
    with open(template_path, 'r') as f:
        template_data = yaml.safe_load(f)
    return template_data['obtain_relevant_files_prompt']

def read_jsonl(file_path):
    """读取jsonl文件"""
    data = []
    with open(file_path, 'r') as f:
        for line in f:
            data.append(json.loads(line.strip()))
    return data

def generate_human_value_with_candidates(template, problem_statement, structure, candidates):
    """生成包含多个候选答案的人类提示内容"""
    query = template.format(problem_statement=problem_statement, structure=structure)
    candidates_str = ""
    
    for i, candidate in enumerate(candidates, 1):
        candidates_str += f"candidate {i}:\n```\n{candidate}\n```\n\n"
    
    return qa_multi_candidates_scoring_prompt.format(query=query, candidates=candidates_str)

def generate_score_json_with_markers(completeness_score: float, accuracy_score: float, final_score: float, best_candidate: str = None) -> str:
    """
    生成包含评分信息的JSON字符串，带有代码块标记
    
    参数:
        completeness_score: 完整性评分 (0-1之间的浮点数)
        accuracy_score: 准确性评分 (0-1之间的浮点数)
        final_score: 最终评分 (0-1之间的浮点数)
        best_candidate: 最佳候选答案的编号（可选）
        
    返回:
        带有代码块标记的格式化JSON字符串
    """
    
    # 简化为只包含最佳候选答案的格式
    if best_candidate:
        json_content = {
            "answer": best_candidate
        }
    else:
        json_content = {
            "completeness_score": round(completeness_score, 2),
            "accuracy_score": round(accuracy_score, 2),
            "final_score": round(final_score, 2)
        }
    
    json_str = json.dumps(json_content, indent=2)
    return f"```json\n{json_str}\n```"

def generate_candidates_score_json(candidates_scores, best_candidate):
    """
    生成多候选答案的评分JSON
    
    参数:
        candidates_scores: 包含多个候选答案分数的列表
        best_candidate: 最佳候选答案的编号
        
    返回:
        带有代码块标记的格式化JSON字符串
    """
    # 简化为只包含最佳候选答案的格式
    json_content = {
        "answer": best_candidate
    }
    
    json_str = json.dumps(json_content, indent=2)
    return f"```json\n{json_str}\n```"

def generate_rm_data_with_candidates(template_path, main_data_path, output_path):
    """生成包含多候选答案的奖励模型训练数据"""
    # 加载模板
    template = load_template(template_path)
    
    # 读取数据
    print("正在读取数据...")
    main_data = read_jsonl(main_data_path)
    
    rm_data = []
    
    print("开始生成训练数据...")
    for item in tqdm(main_data, desc="处理实例"):
        structure = item.get("structure", "")
        problem_statement = item.get("problem_statement", "")
        
        # 收集所有可能的候选答案
        candidates = []
        candidates_scores = []
        
        # 添加modified_files作为候选答案（如果存在）
        if "modified_files" in item:
            files = item["modified_files"]
            files_str = "\n".join(files)
            candidates.append(files_str)
            score = 1.0  # 完美分数
            candidates_scores.append({
                "completeness_score": score,
                "accuracy_score": score,
                "final_score": score
            })
        
        # 添加another作为候选答案（如果存在）
        if "another" in item and "another_eval" in item:
            files = item["another"]
            files_str = "\n".join(files)
            candidates.append(files_str)
            candidates_scores.append({
                "completeness_score": round(item["another_eval"][1], 2),
                "accuracy_score": round(item["another_eval"][0], 2),
                "final_score": round(item["another_eval"][2], 2)
            })
        
        # 添加file_locN作为其他候选答案（如果存在）
        for i in range(1, 7):  # 处理file_loc1到file_loc6
            loc_key = f'file_loc{i}'
            eval_key = f'file_loc{i}_eval'
            
            if loc_key in item and eval_key in item:
                files = item[loc_key]
                files_str = "\n".join(files)
                candidates.append(files_str)
                candidates_scores.append({
                    "completeness_score": round(item[eval_key][1], 2),
                    "accuracy_score": round(item[eval_key][0], 2),
                    "final_score": round(item[eval_key][2], 2)
                })
        
        # 添加一个无效答案
        wrong_answer = "path/to/file1\npath/to/file2\npath/to/file3"
        candidates.append(wrong_answer)
        candidates_scores.append({
            "completeness_score": 0.0,
            "accuracy_score": 0.0,
            "final_score": 0.0
        })
        
        # 如果至少有两个候选答案，创建一个训练数据项
        if len(candidates) >= 2:
            # 找出最佳候选答案的索引（在打乱前）
            best_candidate_idx = 0
            max_f1_score = candidates_scores[0]["final_score"]
            
            for i, score in enumerate(candidates_scores[1:], 1):
                if score["final_score"] > max_f1_score:
                    max_f1_score = score["final_score"]
                    best_candidate_idx = i
            
            # 记录最佳候选答案的内容
            best_candidate_content = candidates[best_candidate_idx]
            
            # 打乱候选答案和评分的顺序（使用相同的随机排序）
            combined = list(zip(candidates, candidates_scores))
            random.shuffle(combined)
            candidates, candidates_scores = zip(*combined)
            candidates = list(candidates)
            candidates_scores = list(candidates_scores)
            
            # 找出打乱后最佳候选答案的新索引
            new_best_idx = candidates.index(best_candidate_content)
            best_candidate = f"candidate {new_best_idx + 1}"
            
            # 为候选答案添加ID
            for i, score in enumerate(candidates_scores):
                score["id"] = f"candidate {i+1}"
            
            # 生成多候选答案的人类提示
            human_prompt = generate_human_value_with_candidates(template, problem_statement, structure, candidates)
            
            # 生成评分结果
            score_content = generate_candidates_score_json(candidates_scores, best_candidate)
            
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
    with open(output_path, 'w') as f:
        for item in rm_data:
            f.write(json.dumps(item) + "\n")
    
    print(f"已生成 {len(rm_data)} 条训练数据，保存在 {output_path}")
    
    # 随机展示一条保存的内容
    if rm_data:
        print("\n随机展示一条生成的数据:")
        sample_data = random.choice(rm_data)
        print("Human 提问 (包含query和candidates):")
        print(sample_data["messages"][0]["content"])  # 只显示前500个字符
        print("\nGPT 回答 (评分和最佳候选项):")
        print(sample_data["messages"][1]["content"])

if __name__ == "__main__":
    template_path = "./prompt/file_level.yaml"
    main_data_path = "./file/resuts/pred_result_PRF_eval.jsonl"
    output_path = "./final_data/GRPO/init_datasets/file_level_candidates.jsonl"
    
    generate_rm_data_with_candidates(template_path, main_data_path, output_path) 