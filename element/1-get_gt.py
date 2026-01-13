import os
import re
import json
import argparse
from typing import Union
from tree_sitter import Language, Parser, Node
import tree_sitter_python as tspython
from tqdm import tqdm
import concurrent.futures
import threading
PY_LANGUAGE = Language(tspython.language())
PY_PARSER = Parser(PY_LANGUAGE)
QUERY = PY_LANGUAGE.query
ASSIGN = QUERY('(expression_statement (assignment left: (identifier) @name))')
ASSIGN_TUPLE = QUERY('(expression_statement (assignment left: (pattern_list (identifier) @name)))')
ASSIGN_WALRUS = QUERY('(named_expression name: (identifier) @name)')

# 添加线程锁，用于写入文件时的同步
write_lock = threading.Lock()

def get_root_node(source_code: str):
    return PY_PARSER.parse(bytes(source_code, 'utf8')).root_node

def load_modified_files(modified_file_path: str):
    modified_files = {}
    with open(modified_file_path, 'r', encoding='utf-8') as f:
        for line in f:
            data = json.loads(line)
            instance_id = data['instance_id']
            modified_files[instance_id] = data['modified_files']
    return modified_files


def extract_identifier(node:   Node,
                       codes:  list[str]):
    stln, stch = node.start_point
    edln, edch = node.end_point
    # print(f'from row {stln} col {stch} to row {edln} col {edch}')
    if stln == edln: return codes[stln][stch:edch] 
    identifier = codes[stln][stch:]
    stln += 1
    while stln < edln: 
        identifier += codes[stln]
        stln += 1
    return identifier + codes[stln][:edch]



def extract_raw_match(matched: list[tuple[int, dict[str, list[Node]]]], 
                      codes:   Union[str, list[str]]):
    match_list: list[dict[str, Node]] = []
    if isinstance(codes, str): codes = codes.split('\n')
    for _ in matched:
        a_match_dict: dict[str, Node] = {}
        for key, value in _[1].items():
            a_match_dict[key] = value[0]
        match_list.append(a_match_dict)
    return match_list



# var_pattern = r'\s*([a-zA-Z_][a-zA-Z0-9_]*)\s*:?=\s*[^=]'
def get_var(file: dict, 
            offset = 1,
            top = True) -> dict[str, list[int]]:

    file_lines = file['text']
    file_len = len(file_lines)
    file_vis = [False] * file_len

    if 'classes' in file:
        for cls in file['classes']:
            for i in range(cls['start_line'] - offset, cls['end_line'] - offset + 1): 
                file_vis[i] = True 

    if 'methods' in file:
        for mthd in file['methods']:
            for i in range(mthd['start_line'] - offset, mthd['end_line'] - offset + 1): 
                file_vis[i] = True 

    if 'functions' in file:
        for func in file['functions']:
            for i in range(func['start_line'] - offset, func['end_line'] - offset + 1): 
                file_vis[i] = True 

    top_idx     = [idx              for idx, vis    in enumerate(file_vis) if not vis]
    top_lines   = [file_lines[idx]  for idx         in top_idx]
    root_node   = get_root_node('\n'.join(top_lines))
    assigns     = extract_raw_match(ASSIGN.         matches(root_node), top_lines) \
                + extract_raw_match(ASSIGN_TUPLE.   matches(root_node), top_lines) \
                + extract_raw_match(ASSIGN_WALRUS.  matches(root_node), top_lines)
    if top:
        assigns = [a for a in assigns if a['name'].start_point[1] == 0]

    var: dict[str, list[int]] = {}
    for assign in assigns:
        node = assign['name']
        name = extract_identifier(node, top_lines)
        if name in var: var[name].append(top_idx[node.start_point[0]] + offset)
        else: var[name] = [top_idx[node.start_point[0]] + offset]
        # print(extract_identifier(node, top_lines))

    return var



def get_elem(file: dict):
    class_names:        dict[str, dict] = {}
    methods:            dict[str, list[dict]] = {}
    functions:          dict[str, list[dict]] = {}

    elements = (file['functions'] + file['classes'])
    elements.sort(key=lambda x: (x['start_line'], x['end_line']))
    top_elements = [] if len(elements) == 0 else [elements[0]]
    for element in elements:
        top_element = top_elements[-1]
        if top_element['start_line'] <= element['start_line'] and element['end_line'] <= top_element['end_line']:
            # print(top_element['name'], top_element['start_line'], top_element['end_line'])
            # print(element['name'], element['start_line'], element['end_line'])
            continue
        top_elements.append(element)

    for top_element in top_elements:
        if 'methods' in top_element:
            cls = top_element
            class_names[cls['name']] = cls
            for method in cls['methods']:
                name = cls['name'] + '.' + method['name']
                if name not in methods: methods[name] = [method]
                else: methods[name].append(method)
        else:
            function = top_element
            name = function['name']
            if name not in functions: functions[name] = [function]
            else: functions[name].append(function)
    return class_names, methods, functions



def process_file(old_file: dict,
                 new_file: dict,):
    
    related_elements:   list[dict]      = []
    # old_class_names, old_methods, old_functions = get_elem(old_file)
    new_class_names, new_methods, new_functions = get_elem(new_file)
    # print(type(old_file['functions'] + old_file['classes']))
    old_elements = (old_file['functions'] + old_file['classes'])
    old_elements.sort(key=lambda x: (x['start_line'], x['end_line']))
    old_top_elements = [] if len(old_elements) == 0 else [old_elements[0]]

    for old_element in old_elements:
        old_top_element = old_top_elements[-1]
        if old_top_element['start_line'] <= old_element['start_line'] and old_element['end_line'] <= old_top_element['end_line']:
            # print(old_top_element['name'], old_top_element['start_line'], old_top_element['end_line'])
            # print(old_element['name'], old_element['start_line'], old_element['end_line'])
            continue
        old_top_elements.append(old_element)

    for old_top_element in old_top_elements:
        if 'methods' in old_top_element:
            old_class = old_top_element
            class_name = old_class['name']
            if class_name not in new_class_names:
                related_elements.append(
                    {
                        "type":  "class",
                        "value": class_name,
                        #"start_line": old_class['start_line'],
                        #"end_line": old_class['end_line']
                    }
                )
                continue
            same_methods = True
            for old_method in old_class['methods']:
                method_name = class_name + '.' + old_method['name']
                if method_name in new_methods:
                    exist = False
                    for new_method in new_methods[method_name]:
                        if old_method['text'] == new_method['text']:
                            exist = True
                            break
                    if exist: 
                        continue
                related_elements.append(
                    {
                        "type":  "function",
                        "value": method_name,
                        #"start_line": old_method['start_line'],
                        #"end_line": old_method['end_line']
                    }
                )
                same_methods = False
            if not same_methods:
                related_elements.append(
                    {
                        "type":  "class",
                        "value": class_name,
                        #"start_line": old_class['start_line'],
                        #"end_line": old_class['end_line']
                    }
                )
        else:
            old_function = old_top_element
            if old_function['name'] in new_functions:
                exist = False
                for new_function in new_functions[old_function['name']]:
                    if old_function['text'] == new_function['text']:
                        exist = True
                        break
                if exist: continue
            related_elements.append(
                {
                    "type":  "function",
                    "value": old_function['name'],
                    #"start_line": old_function['start_line'],
                    #"end_line": old_function['end_line']
                }
            )
    
        

    old_vars = get_var(old_file)
    new_vars = get_var(new_file)
    old_text = old_file['text']
    new_text = new_file['text']
    
    for old_var, old_var_lines in old_vars.items():
        modified_lines = []
        if old_var in new_vars:
            new_var_lines = set([new_text[line - 1] for line in new_vars[old_var]])
            for old_var_line in old_var_lines:
                if old_text[old_var_line - 1] not in new_var_lines:
                    modified_lines.append(old_var_line)
        else: 
            modified_lines = old_var_lines
        if len(modified_lines) == 0: continue
        related_elements.append(
            {
                "type":  "variable",
                "value": old_var,
               # "line":  modified_lines
            }
        )

    for old_class in old_file['classes']:
        class_name = old_class['name']
        if class_name not in new_class_names: continue
        new_class = new_class_names[class_name]

        old_vars = get_var(old_class, old_class['start_line'], False)
        new_vars = get_var(new_class, new_class['start_line'], False)
        old_text = old_class['text']
        new_text = new_class['text']
        for old_var, old_var_lines in old_vars.items():
            modified_lines = []
            if old_var in new_vars:
                # print(f'var = {old_var}')
                # for line in new_vars[old_var]: print(line, new_text[line - new_class['start_line']])
                # for line in old_var_lines: print(line, old_text[line - old_class['start_line']])
                new_var_lines = set([new_text[line - new_class['start_line']] for line in new_vars[old_var]])
                for old_var_line in old_var_lines:
                    if old_text[old_var_line - old_class['start_line']] not in new_var_lines:
                        modified_lines.append(old_var_line)
            else: 
                modified_lines = old_var_lines
            if len(modified_lines) == 0: continue
            related_elements.append(
                {
                    "type":  "variable",
                    "value": class_name + '.' + old_var,
                   #"line":  modified_lines
                }
            )

    return related_elements
    


def process_patch(args:       argparse.ArgumentParser, 
                  patch_json: dict):
    
    old_repo_path:              str  = args.old_repo + patch_json['instance_id'] + '.json'
    new_repo_path:              str  = args.new_repo + patch_json['instance_id'] + '.json'
    
    # 检查文件是否存在
    if not os.path.exists(old_repo_path) or not os.path.exists(new_repo_path):
        #print(f"文件不存在: {old_repo_path} 或 {new_repo_path}")
        return None
        
    old_repo_structure_json:    dict = json.load(open(old_repo_path, 'r', encoding='utf-8'))
    new_repo_structure_json:    dict = json.load(open(new_repo_path, 'r', encoding='utf-8'))
    old_repo_structure:         dict = old_repo_structure_json['structure']
    new_repo_structure:         dict = new_repo_structure_json['structure']

    related_elements:           dict[str, list[dict]]   = {}
    related_file_paths:         list[str]               = patch_json['pred0']
    # old_related_files:          list[dict] = []
    # new_related_files:          list[dict] = []
    for related_file_path in related_file_paths:
        dirs = related_file_path.split('/')
        old_file = old_repo_structure
        new_file = new_repo_structure
        for dir in dirs: 
            old_file = old_file[dir]
            new_file = new_file[dir]
        result = process_file(old_file, new_file)
        if len(result) != 0:
            related_elements[related_file_path] = process_file(old_file, new_file)
        else:
            continue

    if related_elements:
        result = {
                "instance_id": patch_json['instance_id'],
                "result":{
                    "code_elements": related_elements
                }
            }
    else:
        result = None
    return result

def process_line(args, line, idx, fout):
    """处理单行数据的函数，适用于多线程"""
    patch_json = json.loads(line)
    related_elements = process_patch(args, patch_json)
    if related_elements is None:
        return None
    
    # 使用锁确保线程安全地写入文件
    with write_lock:
        #print(idx + 1, patch_json['instance_id'])
        fout.write(json.dumps(related_elements) + '\n')
        fout.flush()  # 确保数据被写入磁盘
    return patch_json['instance_id']

def work(args: argparse.ArgumentParser):
    fout = open(args.fout, 'w', encoding='utf-8')
    with open(args.fin, 'r', encoding='utf-8') as fin:
        lines = fin.readlines()
        total_lines = len(lines)
        
        if args.threads > 1:
            # 多线程处理
            # 先计算有效行数（排除跳过的行）
            if args.skip_until:
                effective_lines = sum(1 for i in range(total_lines) if i+1 >= args.skip_until)
            else:
                effective_lines = total_lines
                
            with concurrent.futures.ThreadPoolExecutor(max_workers=args.threads) as executor:
                futures = []
                # 使用tqdm显示提交任务的进度
                for idx, line in enumerate(tqdm(lines, desc="提交任务", disable=args.quiet)):
                    actual_idx = idx + 1  # 从1开始计数，与用户期望一致
                    if args.skip_until and actual_idx < args.skip_until:
                        continue
                    futures.append(executor.submit(process_line, args, line, actual_idx, fout))
                
                # 显示完成任务的进度
                completed = 0
                with tqdm(total=len(futures), desc="处理文件", disable=args.quiet) as pbar:
                    for future in concurrent.futures.as_completed(futures):
                        result = future.result()
                        completed += 1
                        pbar.update(1)
                        if args.verbose and result:
                            with write_lock:
                                print(f"已完成: {completed}/{len(futures)} - {result}")
        else:
            # 单线程处理，准备处理的有效行
            process_lines = []
            for idx, line in enumerate(lines):
                actual_idx = idx + 1
                if args.skip_until and actual_idx < args.skip_until:
                    continue
                process_lines.append((actual_idx, line))
            
            # 使用tqdm显示单线程处理进度，仅针对需要处理的行
            for actual_idx, line in tqdm(process_lines, desc="处理文件", disable=args.quiet):
                result = process_line(args, line, actual_idx, fout)
                if args.verbose and result:
                    print(f"已完成: {actual_idx} - {result}")
    
    fout.close()

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--fin', type=str, default='data/py_files_tree_8k.jsonl')
    parser.add_argument('--fout', type=str, default='./element/results/new-ground-truth.jsonl')
    parser.add_argument('--old-repo', type=str, default='./repo_struct/old_repo_structure')
    parser.add_argument('--new-repo', type=str, default='./repo_struct/new_repo_structure')
    parser.add_argument('--threads', type=int, default=72, help='处理线程数，默认为72（多线程）')
    parser.add_argument('--skip-until', type=int, default=None, help='跳过处理直到指定行号（从1开始）')
    parser.add_argument('--quiet', action='store_true', help='不显示进度条')
    parser.add_argument('--verbose', action='store_true', help='显示详细处理信息')

    args = parser.parse_args()
    if not args.old_repo.endswith('/'): args.old_repo += '/'
    if not args.new_repo.endswith('/'): args.new_repo += '/'

    work(args)

if __name__ == '__main__':
    main()