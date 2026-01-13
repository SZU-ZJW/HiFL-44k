import json
import random
from collections import defaultdict

# 设置随机种子确保可重现性
random.seed(42)

# 文件路径设置
true_element = "./element/results/new-ground-truth-random.jsonl"
full_element = "./element/results/keyongdapei.jsonl"

# 读取相关元素文件（正确修改内容，集合B）
with open(true_element, "r") as f:
    related_elements = [json.loads(line) for line in f]

# 创建实例ID到代码元素的映射（正确修改集合B）
instance_to_correct_elements = {}
for element in related_elements:
    instance_id = element["instance_id"]
    if instance_id not in instance_to_correct_elements:
        instance_to_correct_elements[instance_id] = {}
    
    # 合并此实例的所有正确修改点
    for file_path, elements in element["result"]["code_elements"].items():
        if file_path not in instance_to_correct_elements[instance_id]:
            instance_to_correct_elements[instance_id][file_path] = []
        instance_to_correct_elements[instance_id][file_path].extend(elements)

# 读取元素级别集合文件（可能的全部修改点，集合A）
with open(full_element, "r") as f:
    element_sets = [json.loads(line) for line in f]

# 构建实例ID到各种集合的映射
instance_data = {}
for element_set in element_sets:
    instance_id = element_set["instance_id"]
    pred0 = element_set.get("pred0", [])  # 保留最准确的预测
    file_set = element_set.get("file_set", [])  # 所有可用文件
    code_elements = element_set.get("code_elements", {})
    
    # 为这个实例构建所有可能的修改点（集合A）
    all_possible_elements = {}
    for file_path, elements in code_elements.items():
        all_possible_elements[file_path] = elements
    
    # 获取正确的修改集（集合B）
    correct_elements = instance_to_correct_elements.get(instance_id, {})
    
    # 计算错误的修改集（集合C = A - B）
    incorrect_elements = {}
    for file_path, elements in all_possible_elements.items():
        if file_path not in incorrect_elements:
            incorrect_elements[file_path] = []
        
        # 找出不在正确集合中的元素
        for element in elements:
            if file_path not in correct_elements or element not in correct_elements[file_path]:
                incorrect_elements[file_path].append(element)
    
    # 找出有可修改内容的文件（正确修改或错误修改）
    modifiable_files = []
    for file_path in file_set:
        has_correct = file_path in correct_elements and correct_elements[file_path]
        has_incorrect = file_path in incorrect_elements and incorrect_elements[file_path]
        if has_correct or has_incorrect:
            modifiable_files.append(file_path)
    
    instance_data[instance_id] = {
        "pred0": pred0,
        "file_set": file_set,
        "modifiable_files": modifiable_files,
        "correct_elements": correct_elements,
        "incorrect_elements": incorrect_elements
    }

# 添加辅助函数用于安全添加非重复元素
def add_non_duplicate_elements(existing_elements, new_elements_pool, count):
    """
    从候选池中添加指定数量的非重复元素到现有元素集合中
    
    Args:
        existing_elements: 已有的元素列表
        new_elements_pool: 新元素候选池
        count: 需要添加的元素数量
        
    Returns:
        list: 成功添加的非重复元素列表
    """
    # 将现有元素转换为可哈希形式的集合，用于快速检查重复
    existing_set = set(tuple(sorted(element.items())) if isinstance(element, dict) else element 
                       for element in existing_elements)
    
    added_elements = []
    # 尝试添加所有候选元素，跳过重复的
    candidates = list(new_elements_pool)  # 创建副本避免修改原列表
    random.shuffle(candidates)  # 随机打乱，避免总是从前面选择
    
    for element in candidates:
        element_key = tuple(sorted(element.items())) if isinstance(element, dict) else element
        if element_key not in existing_set:
            added_elements.append(element)
            existing_set.add(element_key)
            if len(added_elements) >= count:
                break
                
    return added_elements

# 生成五种组合
results = {}
processed_count = 0
total_count = len(instance_data)

def calculate_metrics(predicted_elements, true_elements):
    """
    计算预测结果的精确率、召回率和F1值
    
    Args:
        predicted_elements: 预测的修改内容，格式为 {file_path: [elements]}
        true_elements: 真实的修改内容，格式为 {file_path: [elements]}
    
    Returns:
        tuple: (precision, recall, f1)
    """
    # 统计正确预测的元素数量
    true_positives = 0
    # 统计所有预测的元素数量
    total_predicted = 0
    # 统计所有真实的元素数量
    total_true = 0
    
    # 计算所有文件中的元素数量
    for file_path, elements in predicted_elements.items():
        total_predicted += len(elements)
        if file_path in true_elements:
            # 将元素转换为元组以使其可哈希
            pred_set = set(tuple(sorted(element.items())) if isinstance(element, dict) else element for element in elements)
            true_set = set(tuple(sorted(element.items())) if isinstance(element, dict) else element for element in true_elements[file_path])
            # 计算当前文件中正确预测的元素数量
            true_positives += len(pred_set & true_set)
    
    # 计算所有真实元素的数量
    for elements in true_elements.values():
        total_true += len(elements)
    
    # 计算指标
    precision = true_positives / total_predicted if total_predicted > 0 else 0
    recall = true_positives / total_true if total_true > 0 else 0
    f1 = 0.8 * recall + 0.2 * 10 * (precision * recall) / (9 * precision + recall) if (precision + recall) > 0 else 0
    
    return precision, recall, f1

# 用于存储所有实例的评估结果
metrics_results = defaultdict(lambda: defaultdict(list))

for instance_id, data in instance_data.items():
    # 更新进度
    processed_count += 1
    if processed_count % 100 == 0:
        print(f"处理进度: {processed_count}/{total_count}")
    
    # 跳过没有正确修改的实例
    if not data["correct_elements"]:
        continue
    
    # 获取数据
    correct_elements = data["correct_elements"]
    incorrect_elements = data["incorrect_elements"]
    pred0_files = data["pred0"]
    file_set = data["file_set"]
    modifiable_files = data["modifiable_files"]
    
    # 确定pred0中有正确修改内容的文件
    modifiable_pred0 = [f for f in pred0_files if f in correct_elements]
    
    # 判断能否从file_set中找到额外文件(不在pred0中)
    non_pred0_files = [f for f in modifiable_files if f not in pred0_files]
    
    # 组合1: 最正确的 - 使用pred0和正确的修改，但可能会遗漏一些文件或包含少量无关文件
    pred0_correct_files = [f for f in pred0_files if f in correct_elements]
    # 随机遗漏0-20%的正确文件
    keep_ratio = random.uniform(0.8, 1.0)
    selected_correct_files = random.sample(pred0_correct_files, int(len(pred0_correct_files) * keep_ratio))
    # 随机添加1-2个无关文件
    other_files = [f for f in file_set if f not in correct_elements]
    if other_files:
        num_other = random.randint(0, min(2, len(other_files)))
        selected_correct_files.extend(random.sample(other_files, num_other))
    
    combination1_modifications = {}
    for file_path in selected_correct_files:
        if file_path in correct_elements:
            # 随机遗漏0-10%的正确修改
            keep_ratio = random.uniform(0.9, 1.0)
            elements = correct_elements[file_path]
            keep_count = max(1, int(len(elements) * keep_ratio))
            combination1_modifications[file_path] = random.sample(elements, keep_count)
            
            # 可能添加1-2个置信度较高的错误修改
            if file_path in incorrect_elements and random.random() < 0.3:  # 30%的概率添加错误
                num_errors = random.randint(0, 2)
                if incorrect_elements[file_path]:
                    # 使用辅助函数添加非重复错误元素
                    non_duplicate_errors = add_non_duplicate_elements(
                        combination1_modifications[file_path],
                        incorrect_elements[file_path],
                        num_errors
                    )
                    combination1_modifications[file_path].extend(non_duplicate_errors)
    
    combination1 = {
        "files": selected_correct_files,
        "modifications": combination1_modifications
    }
    
    # 组合2: 混入少量错误 - 保留70-80%的正确修改，添加20-30%的错误修改
    # 构建文件列表：3/4的pred0文件 + 1/4的其他文件
    pred0_sample_size = max(1, int(len(modifiable_pred0) * 0.75))
    other_sample_size = max(1, int(len(modifiable_pred0) * 0.25))
    
    selected_pred0 = random.sample(modifiable_pred0, min(pred0_sample_size, len(modifiable_pred0))) if modifiable_pred0 else []
    selected_others = random.sample(non_pred0_files, min(other_sample_size, len(non_pred0_files))) if non_pred0_files else []
    
    combination2_files = selected_pred0 + selected_others
    if not combination2_files and modifiable_pred0:
        combination2_files = modifiable_pred0
    
    combination2_modifications = {}
    for file_path in combination2_files:
        if file_path in correct_elements:
            # 保留70-80%的正确修改
            keep_ratio = random.uniform(0.7, 0.8)
            elements = correct_elements[file_path]
            keep_count = max(1, int(len(elements) * keep_ratio))
            
            if elements:
                correct_to_keep = random.sample(elements, min(keep_count, len(elements)))
                combination2_modifications[file_path] = correct_to_keep
                
                # 添加20-30%的错误修改
                if file_path in incorrect_elements and incorrect_elements[file_path]:
                    error_ratio = random.uniform(0.2, 0.3)
                    error_count = max(1, int(len(elements) * error_ratio))
                    if error_count > 0:
                        # 使用辅助函数添加非重复错误元素
                        non_duplicate_errors = add_non_duplicate_elements(
                            combination2_modifications[file_path],
                            incorrect_elements[file_path],
                            error_count
                        )
                        combination2_modifications[file_path].extend(non_duplicate_errors)
        else:
            # 对于不在正确集合中的文件，添加2-4个错误修改
            if file_path in incorrect_elements and incorrect_elements[file_path]:
                wrong_count = random.randint(2, 4)
                if wrong_count > 0:
                    combination2_modifications[file_path] = random.sample(incorrect_elements[file_path], min(wrong_count, len(incorrect_elements[file_path])))
    
    combination2 = {
        "files": combination2_files,
        "modifications": combination2_modifications
    }
    
    # 组合3: 混入较多错误 - 保留30-50%的正确修改，添加50-70%的错误修改
    # 构建文件列表：1/2的pred0文件 + 1/2的其他文件
    pred0_sample_size3 = max(1, int(len(modifiable_pred0) * 0.5))
    other_sample_size3 = max(1, int(len(modifiable_pred0) * 0.5))
    
    selected_pred0_3 = random.sample(modifiable_pred0, min(pred0_sample_size3, len(modifiable_pred0))) if modifiable_pred0 else []
    selected_others_3 = random.sample(non_pred0_files, min(other_sample_size3, len(non_pred0_files))) if non_pred0_files else []
    
    combination3_files = selected_pred0_3 + selected_others_3
    if not combination3_files and file_set:
        # 回退策略: 使用任何可用文件
        combination3_files = random.sample(file_set, min(2, len(file_set)))
    
    combination3_modifications = {}
    for file_path in combination3_files:
        if file_path in correct_elements:
            # 保留30-50%的正确修改
            keep_ratio = random.uniform(0.3, 0.5)
            elements = correct_elements[file_path]
            keep_count = max(1, int(len(elements) * keep_ratio))
            
            if elements:
                correct_to_keep = random.sample(elements, min(keep_count, len(elements)))
                combination3_modifications[file_path] = correct_to_keep
                
                # 添加50-70%的错误修改
                if file_path in incorrect_elements and incorrect_elements[file_path]:
                    error_ratio = random.uniform(0.5, 0.7)
                    error_count = max(2, int(len(elements) * error_ratio))
                    if error_count > 0:
                        # 使用辅助函数添加非重复错误元素
                        non_duplicate_errors = add_non_duplicate_elements(
                            combination3_modifications[file_path],
                            incorrect_elements[file_path],
                            error_count
                        )
                        combination3_modifications[file_path].extend(non_duplicate_errors)
        else:
            # 对于不在正确集合中的文件，添加3-6个错误修改
            if file_path in incorrect_elements and incorrect_elements[file_path]:
                wrong_count = random.randint(3, 6)
                if wrong_count > 0:
                    combination3_modifications[file_path] = random.sample(incorrect_elements[file_path], min(wrong_count, len(incorrect_elements[file_path])))
    
    combination3 = {
        "files": combination3_files,
        "modifications": combination3_modifications
    }
    
    # 组合4: 全是错误 - 使用完全不同的文件和错误修改
    # 优先从非pred0文件中选择
    wrong_files = non_pred0_files[:2] if len(non_pred0_files) >= 2 else non_pred0_files
    
    # 如果没有足够的非pred0文件，添加一些pred0文件但给出错误修改
    if len(wrong_files) < 2:
        # 找出有错误修改的pred0文件
        pred0_with_errors = [f for f in pred0_files if f in incorrect_elements and incorrect_elements[f]]
        needed = 2 - len(wrong_files)
        if pred0_with_errors and needed > 0:
            wrong_files.extend(random.sample(pred0_with_errors, min(needed, len(pred0_with_errors))))
    
    # 如果仍然没有足够文件，使用任何可用文件
    if len(wrong_files) < 2 and file_set:
        available = [f for f in file_set if f not in wrong_files]
        needed = 2 - len(wrong_files)
        if available and needed > 0:
            wrong_files.extend(random.sample(available, min(needed, len(available))))
    
    # 创建完全错误的修改
    combination4_modifications = {}
    for file_path in wrong_files:
        if file_path in incorrect_elements and incorrect_elements[file_path]:
            # 选择4-8个错误元素
            num_errors = random.randint(4, 8)
            if num_errors > 0:
                combination4_modifications[file_path] = random.sample(incorrect_elements[file_path], min(num_errors, len(incorrect_elements[file_path])))
    
    combination4 = {
        "files": wrong_files,
        "modifications": combination4_modifications
    }
    
    # 组合5: 最正确的结果加上一些错误的内容 - 保留所有正确修改，添加10-30%的错误修改
    combination5_files = list(correct_elements.keys())
    # 随机添加1-3个可能包含错误修改的文件
    other_files = [f for f in file_set if f not in correct_elements and f in incorrect_elements]
    if other_files:
        num_other = random.randint(1, min(3, len(other_files)))
        combination5_files.extend(random.sample(other_files, num_other))
    
    combination5_modifications = {}
    for file_path in combination5_files:
        combination5_modifications[file_path] = []
        # 添加所有正确的修改
        if file_path in correct_elements:
            combination5_modifications[file_path].extend(correct_elements[file_path])
        
        # 添加10-30%的错误修改
        if file_path in incorrect_elements and incorrect_elements[file_path]:
            if file_path in correct_elements:
                correct_count = len(correct_elements[file_path])
                error_ratio = random.uniform(0.1, 0.3)
                error_count = max(1, int(correct_count * error_ratio))
            else:
                error_count = random.randint(2, 4)
            
            if error_count > 0:
                # 使用辅助函数添加非重复错误元素
                non_duplicate_errors = add_non_duplicate_elements(
                    combination5_modifications[file_path],
                    incorrect_elements[file_path],
                    error_count
                )
                combination5_modifications[file_path].extend(non_duplicate_errors)

    combination5 = {
        "files": combination5_files,
        "modifications": combination5_modifications
    }
    
    results[instance_id] = {
        "combination1": combination1,
        "combination2": combination2,
        "combination3": combination3,
        "combination4": combination4,
        "combination5": combination5
    }
    
    # 计算每个组合的评估指标
    for combo_name, combo_data in results[instance_id].items():
        precision, recall, f1 = calculate_metrics(combo_data["modifications"], correct_elements)
        metrics_results[combo_name]["precision"].append(precision)
        metrics_results[combo_name]["recall"].append(recall)
        metrics_results[combo_name]["f1"].append(f1)
        # 在原始结果中添加评估指标
        combo_data[f"{combo_name}_eval"] = {
            "precision": precision,
            "recall": recall,
            "f1": f1
        }

print(f"总共处理了 {len(results)} 个实例")

# 计算并输出平均指标
print("\n各组合的平均评估指标：")
for combo_name in ["combination1", "combination2", "combination3", "combination4", "combination5"]:
    avg_precision = sum(metrics_results[combo_name]["precision"]) / len(results)
    avg_recall = sum(metrics_results[combo_name]["recall"]) / len(results)
    avg_f1 = sum(metrics_results[combo_name]["f1"]) / len(results)
    print(f"\n{combo_name}:")
    print(f"  平均精确率 (Precision): {avg_precision:.4f}")
    print(f"  平均召回率 (Recall): {avg_recall:.4f}")
    print(f"  平均F1值: {avg_f1:.4f}")

# 保存结果到文件
output_file = "./element/results/new-zuhe_results-PRF.jsonl"
metrics_output_file = "./element/results/new-zuhe_metrics-PRF.json"

# 保存组合结果
with open(output_file, "w") as f:
    for instance_id, combinations in results.items():
        # 过滤掉空的组合
        filtered_combinations = {}
        for combo_name, combo_data in combinations.items():
            if combo_name.endswith("_eval"):
                continue  # 跳过评估指标，这些会被重新添加
            if combo_data["modifications"]:  # 只保留非空的组合
                filtered_combinations[combo_name] = combo_data
                # 保留对应的评估指标
                eval_key = f"{combo_name}_eval"
                if eval_key in combinations:
                    filtered_combinations[eval_key] = combinations[eval_key]
        
        # 如果全部组合都为空，则跳过此实例
        if not filtered_combinations:
            continue
            
        line = {"instance_id": instance_id, **filtered_combinations}
        f.write(json.dumps(line) + "\n")

# 保存评估指标结果
with open(metrics_output_file, "w") as f:
    metrics_summary = {
        combo_name: {
            "precision": sum(values["precision"]) / len(results),
            "recall": sum(values["recall"]) / len(results),
            "f1": sum(values["f1"]) / len(results)
        }
        for combo_name, values in metrics_results.items()
    }
    json.dump(metrics_summary, f, indent=2)

print(f"\n组合结果已保存到 {output_file}")
print(f"评估指标已保存到 {metrics_output_file}")

# 输出一个示例结果
if results:
    sample_instance = next(iter(results))
    print(f"\n示例实例 {sample_instance} 的组合结果:")
    print(json.dumps(results[sample_instance], indent=2))
else:
    print("没有找到匹配的实例数据")
