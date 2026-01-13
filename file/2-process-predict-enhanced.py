"""
处理文件级别的预测数据，主要功能包括：

1. 计算预测文件与实际修改文件之间的F1分数，使用了加权版本的F1计算公式
2. 解析仓库结构字符串，提取完整的文件路径列表
3. 处理每个实例，去除重复的文件位置预测，重新排序并编号
4. 如果预测列表中的路径都不在真实修改文件列表中（没有一个预测是正确的），F1值为0
5. 过滤掉F1=1的结果，只保留F1<1的预测
6. 为F1值添加一个权重，权重计算方式为：1-不存在的路径总数/预测的路径总数
7. 在保存的结果中为每个预测添加对应的F1分数
8. 绘制不同排名位置的F1分数分布直方图，并计算统计信息
9. 将处理后的结果保存到新文件中
10. 为每个实例生成一个额外的预测结果，包含modified_files和1-4个其他文件路径

"""

import json
import matplotlib.pyplot as plt
import numpy as np
import random

def calculate_f1_score(predicted_files, actual_files):
    """计算F1分数
    
    如果预测列表中的路径都不在真实修改文件列表中（无交集），则F1值为0
    否则计算加权F1分数
    """
    predicted_set = set(predicted_files)
    actual_set = set(actual_files)
    
    # 计算交集
    true_positives = len(predicted_set.intersection(actual_set))
    
    # 如果没有正确的预测（无交集），返回0
    if not true_positives:
        return 0, 0, 0.00
        
    # 计算精确率和召回率
    precision = true_positives / len(predicted_set)
    recall = true_positives / len(actual_set)
    
    # 计算加权F1分数
    f1 = 0.8 * recall + 0.2 * 10 * (precision * recall) / (9 * precision + recall)
    return precision, recall, f1

def calculate_weight(predicted_files, valid_files_in_repo):
    """计算权重
    
    权重计算方式：1-不存在的路径总数/预测的路径总数
    不存在指路径不在valid_files_in_repo列表中
    """
    if not predicted_files:
        return 0.0
    
    # 计算不存在于仓库中的路径数量
    nonexistent_count = 0
    for file_path in predicted_files:
        # 检查文件是否存在于仓库结构中
        if file_path not in valid_files_in_repo:
            nonexistent_count += 1
    
    # 计算权重：1-不存在的路径总数/预测的路径总数
    weight = 1.0 - (nonexistent_count / len(predicted_files))
    return weight

def parse_repo_structure(structure_str):
    """解析仓库结构字符串，提取完整的文件路径列表"""
    all_files = []
    structure_lines = structure_str.strip().split('\n')
    
    # 跟踪当前路径
    path_stack = []
    prev_indent = 0
    
    for line in structure_lines:
        # 检查是否为空行
        if not line.strip():
            continue
            
        # 计算缩进级别
        current_line = line.rstrip()
        indent = len(current_line) - len(current_line.lstrip())
        name = current_line.strip()
        
        # 根据缩进调整路径栈
        if indent > prev_indent:  # 进入子目录
            pass  # 保持之前的路径栈
        elif indent < prev_indent:  # 返回上层目录
            # 计算需要弹出多少层
            levels_to_pop = (prev_indent - indent) // 4  # 假设每级缩进是4个空格
            for _ in range(levels_to_pop):
                if path_stack:  # 确保栈不为空
                    path_stack.pop()
        
        # 更新前一个缩进
        prev_indent = indent
        
        # 处理目录和文件
        if name.endswith('/'):  # 目录
            path_stack.append(name[:-1])  # 移除末尾的斜杠
        else:  # 文件
            # 构建完整路径
            if path_stack:
                full_path = '/'.join(path_stack) + '/' + name
                all_files.append(full_path)
            else:
                all_files.append(name)
    
    return all_files

def generate_additional_prediction(modified_files, valid_files_in_repo, existing_predictions):
    """生成额外的预测结果
    
    Args:
        modified_files: 实际修改的文件列表
        valid_files_in_repo: 仓库中所有有效的文件路径
        existing_predictions: 已存在的预测结果，用于避免重复
    
    Returns:
        list: 新的预测结果列表，包含所有modified_files和1-4个其他文件
    """
    max_attempts = 10  # 最大尝试次数
    
    for attempt in range(max_attempts):
        new_prediction = list(modified_files)
        used_files = set(modified_files)
        
        available_files = [f for f in valid_files_in_repo if f not in used_files]
        
        # 随机选择1-4个额外的文件路径
        if available_files:
            num_extra_files = random.randint(1, min(4, len(available_files)))
            extra_files = random.sample(available_files, num_extra_files)
            new_prediction.extend(extra_files)
        
        # 检查新生成的预测是否与现有预测重复
        is_duplicate = False
        new_prediction_set = set(new_prediction)
        for pred in existing_predictions:
            if new_prediction_set == set(pred):
                is_duplicate = True
                break
        
        # 如果不是重复的，返回这个预测
        if not is_duplicate:
            return new_prediction
    
    # 如果多次尝试后仍然无法生成唯一的预测，
    # 返回一个只包含modified_files的预测（这种情况很少发生）
    return []

def process_instance(instance):
    """处理单个实例数据"""
    # 1. 收集所有file_loci键值对
    file_locs = {}
    for i in range(1, 6):
        key = f'file_loc{i}'
        if key in instance:
            files_tuple = tuple(sorted(instance[key]))  # 转换为元组以便比较
            file_locs[key] = files_tuple
    
    # 2. 去除重复的file_loci
    unique_values = {}
    seen_values = set()
    for key, value in file_locs.items():
        if value not in seen_values:
            seen_values.add(value)
            unique_values[key] = list(value)  # 转回列表
    
    # 3. 获取仓库结构信息
    valid_files_in_repo = []
    if 'structure' in instance:
        structure_str = instance['structure']
        valid_files_in_repo = parse_repo_structure(structure_str)
    
    # 4. 生成额外的预测结果
    modified_files = instance.get('modified_files', [])
    existing_predictions = [files for files in unique_values.values()]
    additional_prediction = generate_additional_prediction(modified_files, valid_files_in_repo, existing_predictions)
    
    # 5. 重新编号
    new_file_locs = {}
    f1_score_dict = {}  # 单独存储F1分数
    weighted_f1_score_dict = {}  # 存储加权后的F1分数
    f1_score_list = []  # 用于返回的F1分数列表
    
    # 先计算所有F1分数（包括额外预测结果）
    temp_scores = {}
    # 处理原有预测
    for key, files in unique_values.items():
        if files:  # 如果列表非空
            prec_score, recall_score, f1_score = calculate_f1_score(files, modified_files)
            # 只保留F1分数小于1的结果（过滤掉F1=1的完全正确预测）
            if f1_score < 1.0:
                # 计算权重
                weight = calculate_weight(files, valid_files_in_repo)
                # 加权F1分数
                weighted_f1 = weight * f1_score
                temp_scores[key] = (files, prec_score, recall_score, weighted_f1)
    
    # 处理额外预测结果
    if len(additional_prediction) > 0:
        prec_score, recall_score, f1_score = calculate_f1_score(additional_prediction, modified_files)
        weight = calculate_weight(additional_prediction, valid_files_in_repo)
        weighted_f1 = weight * f1_score
        temp_scores['another'] = (additional_prediction, prec_score, recall_score, weighted_f1)
    
    # 重新编号并排序（按加权F1分数排序）
    for i, (old_key, (files, prec_score, recall_score, weighted_f1)) in enumerate(sorted(temp_scores.items(), key=lambda x: x[1][3], reverse=True), 1):
        if old_key == 'another':
            new_file_locs['another'] = files
            weighted_f1_key = 'another_eval'
        else:
            new_key = f'file_loc{i}'
            new_file_locs[new_key] = files
            weighted_f1_key = f'file_loc{i}_eval'
        
        weighted_f1_score_dict[weighted_f1_key] = [prec_score, recall_score, weighted_f1]
        f1_score_list.append(weighted_f1)
    
    # 更新实例
    result = instance.copy()
    # 删除原有的file_loci键和可能存在的f1键
    for i in range(1, 7):  # 增加到7以确保清理额外的预测键
        result.pop(f'file_loc{i}', None)
        result.pop(f'file_loc{i}_f1', None)
        result.pop(f'file_loc{i}_weight', None)
        result.pop(f'file_loc{i}_weighted_f1', None)
   
    # 删除可能存在的额外预测键
    result.pop('another', None)
    result.pop('another_eval', None)
    
    # 添加新的排序后的file_loci键
    result.update(new_file_locs)
    # 添加F1分数键、权重键和加权F1分数键
    result.update(f1_score_dict)
    result.update(weighted_f1_score_dict)
    
    return result, f1_score_list

def plot_f1_distribution(all_f1_scores):
    """绘制F1分数分布的直方图"""
    if not all_f1_scores:  # 检查是否有数据
        print("No F1 scores to plot (all scores might be 1.0)")
        return
    
    # 创建多个子图，每个排名一个直方图
    max_rank = max(len(scores) for scores in all_f1_scores) if all_f1_scores else 0
    if max_rank == 0:
        print("No ranks found in F1 scores")
        return
        
    fig, axes = plt.subplots(1, max_rank, figsize=(5*max_rank, 5))
    if max_rank == 1:
        axes = [axes]
    
    # 获取每个排名位置的所有F1分数
    rank_scores = [[] for _ in range(max_rank)]
    for instance_scores in all_f1_scores:
        for i, score in enumerate(instance_scores):
            if i < max_rank:  # 确保索引不越界
                rank_scores[i].append(score)
    
    # 设置分数区间
    bins = np.linspace(0, 1, 11)  # 0-1之间分成10个区间
    
    # 为每个排名绘制直方图
    for i, scores in enumerate(rank_scores):
        if scores:  # 只处理有数据的排名
            ax = axes[i]
            
            # 绘制直方图
            counts, edges, _ = ax.hist(scores, bins=bins, alpha=0.8)
            
            # 添加标题和标签
            ax.set_title(f'Rank {i+1} Weighted F1 Score Distribution')
            ax.set_xlabel('Weighted F1 Score')
            ax.set_ylabel('Count')
            
            # 在每个柱子上方添加计数
            for j in range(len(counts)):
                if counts[j] > 0:
                    ax.text((edges[j] + edges[j+1])/2, counts[j], 
                           int(counts[j]), ha='center', va='bottom')
            
            # 打印该排名的统计信息
            print(f"\nRank {i+1} Statistics:")
            print(f"Count:   {len(scores)}")
            print(f"Average: {np.mean(scores):.3f}")
            print(f"Median:  {np.median(scores):.3f}")
            print(f"Std:     {np.std(scores):.3f}")
            print(f"Min:     {min(scores):.3f}")
            print(f"Max:     {max(scores):.3f}")
            # 统计F1=0的比例
            zero_f1_count = sum(1 for s in scores if s == 0.0)
            print(f"F1=0比例: {zero_f1_count/len(scores):.2%}")
    
    plt.tight_layout()
    plt.savefig('f1_distributions_enhanced_v5.png')
    plt.close()

def main():
    data_path = './file/resuts/py_files_tree_8k_file_loc.jsonl'
    save_path = './file/resuts/pred_result_PRF_eval.jsonl'

    processed_instances = []
    all_f1_scores = []
    
    # 读取jsonl文件并处理每个实例
    with open(data_path, 'r', encoding='utf-8') as f:
        for line in f:
            if line.strip():
                instance = json.loads(line)
                processed_instance, f1_scores = process_instance(instance)
                processed_instances.append(processed_instance)
                all_f1_scores.append(f1_scores)
    
    # 绘制F1分数分布图
    plot_f1_distribution(all_f1_scores)
    
    # 将处理后的结果写入新文件
    with open(save_path, 'w', encoding='utf-8') as f:
        for instance in processed_instances:
            json.dump(instance, f, ensure_ascii=False)
            f.write('\n')

if __name__ == '__main__':
    main() 