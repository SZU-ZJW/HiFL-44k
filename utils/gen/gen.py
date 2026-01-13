import json
import yaml
from utils.gen.utils import construct_topn_file_context, get_repo_files, get_repo_structure

def load_yaml(file_path: str):
    with open(file_path,'r') as file:
        return yaml.safe_load(file)

def process_entry(entry):
    """处理单个数据条目"""
    instance_id = entry.get("instance_id")
    file_set = entry.get("file_set", [])
    found_related_locs = entry.get("found_related_locs", [])
    #found_related_locs = {}
    problem_statement = entry.get("problem_statement", "")
    if not instance_id or not file_set:
        return None, f"跳过条目：{instance_id} - 缺少必要信息"
    
    structure = get_repo_structure(instance_id)

    file_contents = get_repo_files(structure, file_set)

    topn_content, _ = construct_topn_file_context(
        found_related_locs,
        file_set,
        file_contents,
        structure,
        context_window=10,
        loc_interval=True,
        add_space=False,
        sticky_scroll=False,
        no_line_number=False,
    )
    template = load_yaml("./prompt/line_level.yaml")
    
    message = template["obtain_relevant_code_combine_top_n_prompt"].format(
        problem_statement=problem_statement, file_contents=topn_content
    )
    return message
