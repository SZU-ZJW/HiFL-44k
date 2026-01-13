import json
from tqdm import tqdm
from utils.log import get_logger

logger = get_logger()

def fix_json_keys(input_file, output_file):
    """
    修正jsonl文件中的键名，将'file_loc'改为'irrelevant'
    
    Args:
        input_file: 输入的jsonl文件路径
        output_file: 输出的jsonl文件路径
    """
    logger.info(f"开始处理文件：{input_file}")
    modified_count = 0
    
    # 首先计算总行数
    with open(input_file, 'r', encoding='utf-8') as f:
        total_lines = sum(1 for _ in f)
    
    with open(input_file, 'r', encoding='utf-8') as f_in, \
         open(output_file, 'w', encoding='utf-8') as f_out:
        
        for line in tqdm(f_in, total=total_lines, desc="处理进度"):
            data = json.loads(line)
            modified = False
            
            # 创建键名的映射
            keys_to_modify = []
            for key in data.keys():
                if key.startswith('file_loc'):
                    number = key.replace('file_loc', '')
                    keys_to_modify.append((key, f'irrelevant{number}'))
            
            # 修改键名
            for old_key, new_key in keys_to_modify:
                data[new_key] = data.pop(old_key)
                modified = True
            
            if modified:
                modified_count += 1
            
            # 写入修改后的数据
            f_out.write(json.dumps(data, ensure_ascii=False) + '\n')
    
    logger.info(f"处理完成！")
    logger.info(f"总共处理了 {total_lines} 条数据")
    logger.info(f"修改了 {modified_count} 条数据的键名")
    logger.info(f"结果已保存到：{output_file}")

if __name__ == "__main__":
    input_file = "./irrelevant/results/py_files_tree_8k_irrelevant_file_loc.jsonl"
    output_file = "./irrelevant/results/py_files_tree_8k_irrelevant_file_loc_fixed.jsonl"
    
    fix_json_keys(input_file, output_file) 