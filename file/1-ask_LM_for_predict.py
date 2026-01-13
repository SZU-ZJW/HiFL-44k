import re
import os
import yaml
import json
import argparse
from tqdm import tqdm  # 添加tqdm导入

from typing import List
from utils.model import MutilOfflinevLLMModel
from utils.log import get_logger

logger = get_logger()

def load_yaml(file_path: str):
    with open(file_path,'r') as file:
        return yaml.safe_load(file)

def generate_prompt(prompt_name: str, problem_statement: str, structure: str):
    prompt = load_yaml(prompt_name)
    prompt = prompt["obtain_relevant_files_prompt"].format(
            problem_statement=problem_statement, 
            structure=structure
        )
    return prompt

def transfer_format(model, history_batch):
    format_content: List[str]=[]

    for batch in history_batch:
        content,signal = model.reformat_prompt(batch)
        format_content.append(content)
        if signal:
            logger.error(f"Worng application in Template")
            break
    
    return format_content

def parse_response(response):
    """
    解析响应中的文件名，提取引号内的内容
    
    Args:
        response: LLM的原始响应文本
        
    Returns:
        list: 解析出的文件名列表
    """
    # 使用正则表达式匹配 ``` 和 ``` 之间的内容
    pattern = r'```(.*?)```'
    match = re.search(pattern, response, re.DOTALL)
    
    if match:
        # 提取引号内的内容并按行分割
        content = match.group(1).strip()
        file_names = [line.strip() for line in content.split('\n') if line.strip()]
        logger.info(f"Parsed file names: {file_names}")
        return file_names
    else:
        logger.warning(f"No file names found in response format")
        return []

def query_model(model, args, format_content, num_samples=1):
    """
    查询模型并获取多次采样结果
    
    Args:
        model: 使用的模型
        format_content: 格式化后的提示内容
        num_samples: 采样次数
        
    Returns:
        list: 每个输入的多次采样结果列表
    """
    all_samples = []
    for sample_idx in range(num_samples):
        logger.info(f"Getting sample {sample_idx + 1}/{num_samples}...")
        response = model.query(args, format_content)
        all_samples.append([res for res in response])
        # 记录每个响应
        for idx, res in enumerate(response):
            logger.info(f"Sample {sample_idx + 1}, Input {idx + 1} response:")
            logger.info("-" * 50)
            logger.info(f"{res}")
            logger.info("-" * 50)
    
    # 重组结果，使每个元素包含一个输入的所有采样
    results = []
    for i in range(len(format_content)):
        samples_for_input = []
        for sample_batch in all_samples:
            if i < len(sample_batch):  # 防止索引错误
                samples_for_input.append(sample_batch[i])
        results.append(samples_for_input)
    
    return results

def main(args):
    prompt_file = "./prompt/file_level.yaml"
    data_path = "./data/py_files_tree_8k.jsonl"
    save_path = "./file/resuts/py_files_tree_8k_file_loc.jsonl"
    num_samples = 5  # 采样次数
    
    logger.info(f"Starting processing with:")
    logger.info(f"- Prompt file: {prompt_file}")
    logger.info(f"- Data path: {data_path}")
    logger.info(f"- Save path: {save_path}")
    logger.info(f"- Number of samples: {num_samples}")
    
    model = MutilOfflinevLLMModel(args)
    batch_list = []
    data_list = []
    
    # 首先计算总实例数
    total_instances = sum(1 for _ in open(data_path, 'r', encoding='utf-8'))
    logger.info(f"Total instances to process: {total_instances}")
    
    total_processed = 0
    # 使用tqdm创建进度条
    with tqdm(total=total_instances, desc="Processing instances") as pbar:
        with open(save_path, 'w') as f_out:
            with open(data_path, 'r', encoding='utf-8') as f_in:
                for line in f_in:
                    data = json.loads(line)
                    problem_statement = data['problem_statement']
                    structure = data['structure']
                    prompt = generate_prompt(prompt_file, problem_statement, structure)
                    instance_list = [
                        {
                            "role": "user",
                            "content": prompt
                        }
                    ]
                    batch_list.append(instance_list)
                    data_list.append(data)
                    
                    # 处理每10个样本的批次
                    if len(batch_list) == 10:
                        logger.info(f"Processing batch of {len(batch_list)} samples...")
                        format_content = transfer_format(model, batch_list)
                        multi_responses = query_model(model, args, format_content, num_samples)
                        
                        # 将响应添加到原始数据并写入文件
                        for i, responses in enumerate(multi_responses):
                            # 为每次采样结果添加独立的键
                            for j, response in enumerate(responses):
                                file_names = parse_response(response)
                                data_list[i][f'file_loc{j+1}'] = file_names
                                logger.debug(f"Sample {j+1} for input {i}: Found {len(file_names)} file names")
                            
                            f_out.write(json.dumps(data_list[i]) + '\n')
                        
                        total_processed += len(batch_list)
                        pbar.update(len(batch_list))  # 更新进度条
                        logger.info(f"Processed {total_processed}/{total_instances} samples in total")
                        
                        # 清空当前批次和数据列表，准备下一批
                        batch_list = []
                        data_list = []
                
                # 处理最后一个不满10条的批次
                if batch_list:
                    logger.info(f"Processing final batch of {len(batch_list)} samples...")
                    format_content = transfer_format(model, batch_list)
                    multi_responses = query_model(model, args, format_content, num_samples)
                    
                    # 将响应添加到原始数据并写入文件
                    for i, responses in enumerate(multi_responses):
                        # 为每次采样结果添加独立的键
                        for j, response in enumerate(responses):
                            file_names = parse_response(response)
                            data_list[i][f'file_loc{j+1}'] = file_names
                            logger.debug(f"Sample {j+1} for input {i}: Found {len(file_names)} file names")
                        
                        f_out.write(json.dumps(data_list[i]) + '\n')
                    
                    total_processed += len(batch_list)
                    pbar.update(len(batch_list))  # 更新最后批次的进度
        
    logger.info(f"Processing completed. Total samples processed: {total_processed}/{total_instances}")
    logger.info(f"Results saved to {save_path}")

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description='Process some integers.')

    parser.add_argument('--model_path', type=str, default="/data/zjw/models/Qwen2.5-Coder-32B-Instruct", help='model path')
    parser.add_argument('--temperature', type=float, default=0.6, help='temperature')
    parser.add_argument('--top_p', type=float, default=0.95, help='top_p')

    args = parser.parse_args()

    main(args)
    