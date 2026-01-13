import json

def merge_preds_to_file_set(input_file, output_file):
    """
    读取JSONL文件，将每行的pred0, pred1, pred2等合并成一个file_set集合
    
    Args:
        input_file: 输入的JSONL文件路径
        output_file: 输出的JSONL文件路径
    """
    with open(input_file, 'r', encoding='utf-8') as f_in, \
         open(output_file, 'w', encoding='utf-8') as f_out:
        
        for line in f_in:
            # 解析JSON行
            data = json.loads(line.strip())
            
            # 收集所有pred开头的键
            file_set = set()
            keys_to_remove = []
            
            for key in data.keys():
                if key.startswith('pred'):
                    # 将pred键对应的值（列表）添加到集合中
                    if isinstance(data[key], list):
                        file_set.update(data[key])
                    keys_to_remove.append(key)

            # 添加file_set键
            data['file_set'] = sorted(list(file_set))
            
            # 写入输出文件
            f_out.write(json.dumps(data, ensure_ascii=False) + '\n')

if __name__ == '__main__':
    # 使用示例
    input_file = './file/resuts/py_files_tree_8k_file_loc.jsonl'
    output_file = './element/results/py_files_tree_8k_file_level_zuhe_with_file_set.json'
    
    merge_preds_to_file_set(input_file, output_file)
    print(f'处理完成！结果已保存到 {output_file}')