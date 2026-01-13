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
SEPARATOR_LENGTH = 15

def load_yaml(file_path: str):
    with open(file_path,'r') as file:
        return yaml.safe_load(file)

def generate_prompt(prompt_name: str, problem_statement: str, structure: str):
    prompt = load_yaml(prompt_name)
    prompt = prompt["obtain_irrelevant_files_prompt"].format(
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

def query_model(model, args, format_content):
    """
    查询模型并获取多次采样结果
    
    Args:
        model: 使用的模型
        format_content: 格式化后的提示内容
        num_samples: 采样次数
        
    Returns:
        list: 每个输入的多次采样结果列表
    """

    results = model.query(args, format_content)
    # 记录每个响应
    youxiao = []
    for idx, res in enumerate(results):
        count = 0
        logger.info(f"⌛️ No.{idx} in BATCH Sampling Response:\n")
        logger.info("=" * 50)
        for ids, content in enumerate(res, start=1):
            logger.info(f"{'-' * SEPARATOR_LENGTH}{ids}{'-' * SEPARATOR_LENGTH}")
            logger.info(f"{content}\n")
            count += 1
        logger.info("=" * 50)
        youxiao.append(count)
    logger.info(f"🤠 有效结果：{youxiao}\n")

    return results

def main(args):
    prompt_file = "./prompt/irrelevant_files.yaml"
    data_path = "./data/py_files_tree_8k.jsonl"
    save_path = "./irrelevant/results/py_files_tree_8k_irrelevant_file_loc.jsonl"
    
    logger.info(f"Starting processing with:")
    logger.info(f"- Prompt file: {prompt_file}")
    logger.info(f"- Data path: {data_path}")
    logger.info(f"- Save path: {save_path}")
    logger.info(f"- Number of samples: {args.num_samples}")
    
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
                        multi_responses = query_model(model, args, format_content)
                        
                        # 将响应添加到原始数据并写入文件
                        for i, responses in enumerate(multi_responses):
                            # 为每次采样结果添加独立的键
                            for j, response in enumerate(responses):
                                #file_names = parse_response(response)
                                data_list[i][f'irrelevant{j+1}'] = response
                            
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
                    multi_responses = query_model(model, args, format_content)
                    
                    # 将响应添加到原始数据并写入文件
                    for i, responses in enumerate(multi_responses):
                        # 为每次采样结果添加独立的键
                        for j, response in enumerate(responses):
                            file_names = parse_response(response)
                            data_list[i][f'irrelevant{j+1}'] = file_names
                            logger.debug(f"Sample {j+1} for input {i}: Found {len(file_names)} file names")
                        
                        f_out.write(json.dumps(data_list[i]) + '\n')
                    
                    total_processed += len(batch_list)
                    pbar.update(len(batch_list))  # 更新最后批次的进度
        
    logger.info(f"Processing completed. Total samples processed: {total_processed}/{total_instances}")
    logger.info(f"Results saved to {save_path}")

if __name__ == "__main__":
    os.environ["CUDA_VISIBLE_DEVICES"] = "3,4,5,7"
    parser = argparse.ArgumentParser(description='Process some integers.')

    parser.add_argument('--model_path', type=str, default="/data/share/models/Qwen2.5-Coder-7B-Instruct", help='model path')
    parser.add_argument('--temperature', type=float, default=1.0, help='temperature')
    parser.add_argument('--top_p', type=float, default=0.9, help='top_p')
    parser.add_argument('--num_samples', type=int, default=10, help='number of samples')
    args = parser.parse_args()

    main(args)
    