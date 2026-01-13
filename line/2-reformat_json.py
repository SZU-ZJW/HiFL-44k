import json
import os

def transform_json_structure(input_file, output_file):
    """
    将输入的JSON文件转换为新的格式并写入输出文件
    """
    with open(input_file, 'r', encoding='utf-8') as f:
        lines = f.readlines()
    
    transformed_lines = []
    
    for line in lines:
        try:
            data = json.loads(line.strip())
            
            # 提取实例ID
            instance_id = data.get('instance_id', '')
            elements = data.get('elements', [])
            
            # 创建file_set (所有不重复的文件路径)
            file_set = list(set(element['file'] for element in elements))
            
            # 创建found_related_locs
            found_related_locs = {}
            for element in elements:
                file_path = element['file']
                element_type = element['type']
                element_value = element['value']
                
                if file_path not in found_related_locs:
                    found_related_locs[file_path] = []
                
                location = f"{element_type}: {element_value}"
                if location not in found_related_locs[file_path]:
                    found_related_locs[file_path].append(location)
            
            # 创建新的数据结构
            new_data = {
                'instance_id': instance_id,
                'file_set': file_set,
                'found_related_locs': found_related_locs,
                'elements': elements
            }
            
            transformed_lines.append(json.dumps(new_data))
        except json.JSONDecodeError:
            print(f"警告: 无法解析行: {line}")
    
    # 写入输出文件
    with open(output_file, 'w', encoding='utf-8') as f:
        for line in transformed_lines:
            f.write(f"{line}\n")

def main():
    input_file = '/home/zjw/RM/line_level/result/py_files_tree_8k_line_level_modified_line.jsonl'
    output_file = '/home/zjw/RM/line_level/result/py_files_tree_8k_line_level_modified_line-reformat.jsonl'
    
    # 确保输出目录存在
    os.makedirs(os.path.dirname(output_file), exist_ok=True)
    
    transform_json_structure(input_file, output_file)
    print(f"文件转换完成，结果保存在: {output_file}")

if __name__ == "__main__":
    main() 