import json
from tqdm import tqdm
from utils.log import get_logger

logger = get_logger()

def get_files_from_structure(structure_text):
    """
    将目录结构文本转换为文件路径列表
    
    Args:
        structure_text (str): 包含目录结构的文本，每行以空格或制表符缩进表示层级
        
    Returns:
        list: 包含所有文件完整路径的列表
    """
    paths = []
    current_path = []
    prev_indent = -1
    prev_line = ""  # 初始化 prev_line
    
    # 处理每一行
    for line in structure_text.strip().split('\n'):
        # 跳过空行
        if not line.strip():
            continue
            
        # 计算当前行的缩进级别（通过计算前导空格数）
        indent = len(line) - len(line.lstrip())
        clean_line = line.strip()
        
        # 如果是第一行，直接处理
        if prev_indent == -1:
            if not clean_line.endswith('/'):  # 如果第一行是文件
                paths.append(clean_line)
        else:
            # 根据缩进调整当前路径
            if indent > prev_indent:
                # 进入更深层级
                if prev_line.endswith('/'):  # 只有目录才能作为路径
                    current_path.append(prev_line.rstrip('/'))
            elif indent < prev_indent:
                # 返回上层目录
                levels_up = (prev_indent - indent) // 4  # 假设4个空格为一个缩进级别
                for _ in range(levels_up):
                    if current_path:
                        current_path.pop()
        
            # 如果是文件（包含扩展名或没有结尾的/）
            if '.' in clean_line or not clean_line.endswith('/'):
                if current_path:  # 如果有父目录
                    full_path = '/'.join(current_path + [clean_line])
                else:  # 根目录下的文件
                    full_path = clean_line
                paths.append(full_path)
            
        prev_indent = indent
        prev_line = clean_line
        
    return paths


def get_files_from_prediction(prediction, valid_files):
    """从预测结果中获取所有有效文件"""
    predicted_files = set()
    
    if not prediction or not isinstance(prediction, list):
        return predicted_files
    
    for file_path in prediction:
        file_path = file_path.strip()
        if not file_path:
            continue
            
        # 检查是否为目录
        if file_path.endswith('/'):
            # 如果是目录，添加该目录下的所有文件
            dir_path = file_path[:-1]
            for valid_file in valid_files:
                if valid_file.startswith(dir_path + '/'):
                    predicted_files.add(valid_file)
        else:
            # 如果是文件，直接添加（如果在有效文件集合中）
            if file_path in valid_files:
                predicted_files.add(file_path)
                
    return predicted_files

def calculate_evaluation_scores(predicted_files, modified_files, max_file_count, current_file_count):
    """计算三个评估指标的分数"""
    # 1. 计算accuracy_score（精确性分数）
    if not predicted_files:  # 如果没有预测任何文件
        return 0.0, 0.0, 0.0  # 返回最安全的分数
        
    # 计算与需要修改的文件的重叠
    overlap_files = predicted_files.intersection(modified_files)
    overlap_count = len(overlap_files)
    
    if overlap_count > 0:
        # 如果有重叠，根据重叠程度计算惩罚
        # 使用修改文件的比例来计算accuracy_score
        accuracy_score = max(0.0, 1.0 - (overlap_count / len(modified_files)))
    else:
        accuracy_score = 1.0
    
    # 2. 计算completeness_score（完整性分数）
    if max_file_count > 0:
        completeness_score = current_file_count / max_file_count
    else:
        completeness_score = 0.0
    
    # 3. 计算final_score（最终分数）
    final_score = round(0.9 * accuracy_score + 0.1 * completeness_score, 2)
    
    return round(accuracy_score, 2), round(completeness_score, 2), final_score

def calculate_scores(input_file, output_file):
    """计算每个预测结果的得分"""
    logger.info("开始计算预测得分...")
    
    # 读取并处理数据
    processed_data = []
    with open(input_file, 'r', encoding='utf-8') as f:
        for line in tqdm(f, desc="处理数据"):
            try:
                data = json.loads(line.strip())
                
                # 获取所有有效文件
                valid_files = get_files_from_structure(data['structure'])
                
                # 获取修改的文件
                modified_files = set(data.get('modified_files', []))
                
                # 首先计算最大文件数
                max_file_count = 0
                predictions_file_counts = {}
                
                for i in range(1, 11):
                    key = f'irrelevant{i}'
                    if key in data:
                        predicted_files = get_files_from_prediction(data[key], valid_files)
                        file_count = len(predicted_files)
                        predictions_file_counts[key] = (predicted_files, file_count)
                        max_file_count = max(max_file_count, file_count)
                
                # 计算每个预测的评分
                for i in range(1, 11):
                    key = f'irrelevant{i}'
                    if key in data:
                        predicted_files, current_file_count = predictions_file_counts[key]
                        
                        # 计算三个评分指标
                        accuracy, completeness, final = calculate_evaluation_scores(
                            predicted_files,
                            modified_files,
                            max_file_count,
                            current_file_count
                        )
                        
                        # 添加评分到数据中
                        data[f'{key}_eval'] = {
                            'accuracy_score': accuracy,
                            'completeness_score': completeness,
                            'final_score': final
                        }
                
                processed_data.append(data)
                
            except Exception as e:
                logger.error(f"处理数据时出错: {e}")
                continue
    
    # 写入结果
    logger.info("写入处理后的数据...")
    with open(output_file, 'w', encoding='utf-8') as f:
        for data in tqdm(processed_data, desc="写入文件"):
            json.dump(data, f, ensure_ascii=False)
            f.write('\n')
    
    logger.info("处理完成！")

def main():
    input_file = './irrelevant/results/py_files_tree_8k_irrelevant_file_loc_fixed.jsonl'
    output_file = './irrelevant/results/score_PRF.jsonl'
    
    calculate_scores(input_file, output_file)

if __name__ == "__main__":
    main() 