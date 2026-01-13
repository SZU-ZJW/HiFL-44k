import re
import os
import random
from utils.log import get_logger
from vllm import LLM,SamplingParams
from transformers import AutoTokenizer

logger = get_logger()
RUN_SEED = int(os.getenv("RUN_SEED", 773815))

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
        #logger.info(f"Parsed file names: {file_names}")
        return file_names
    else:
        logger.warning(f"No file names found in response format")
        return []
    
class MutilOfflinevLLMModel:
    def __init__(self, args, quantization: str = 'fp8', VLLM_TENSOR_PARALLEL_SIZE=4):
        random.seed(RUN_SEED)
        self.model_name = args.model_path
        self.llm = LLM(
            self.model_name,
            tensor_parallel_size=4,
            #quantization= quantization,
            trust_remote_code=True,
            enforce_eager=False,
            gpu_memory_utilization=0.95
        )
        self.tokenizer = self.llm.get_tokenizer()

    def reformat_prompt(self, msg):
        signal = False
        try:
            format_prompt = self.tokenizer.apply_chat_template(msg, tokenize=False, add_generation_prompt=True)
        except AttributeError as e:
            logger.error(f"{e}. Ensure that your tokenizer supports 'apply_chat_template")
            signal = True
        return format_prompt, signal
    
    def query(self, args, prompt):
        batch_response = []
        responses = self.llm.generate(
            prompt,
            SamplingParams(
                temperature=args.temperature,
                top_p = args.top_p,
                skip_special_tokens=True,
                stop=self.tokenizer.eos_token,
                max_tokens=2048,
                n=args.num_samples
            ),
            use_tqdm=False,
        )
        for response in responses:
            response_content = []
            final_response_content = []
            for i in range(len(response.outputs)):
                res = self.process_response(response.outputs[i].text)
                file_list = parse_response(res)
                response_content.append(file_list)
            for file in response_content:
                if file not in final_response_content:
                    final_response_content.append(file)
            batch_response.append(final_response_content if len(final_response_content) <= args.num_samples else final_response_content[:args.num_samples]) 
        return batch_response

    def process_response(self, generation):
        try:
            generation = generation.strip()
            generation = self.extract_content(generation).strip()
            return generation
        except Exception as e:
            logger.error(f"Error processing response: {str(e)}")
            return ""
    
    @staticmethod
    def extract_content(s: str) -> str:
        start_tag = "<answer>"
        start_index = s.find(start_tag)
        if start_index == -1:
            return s
        else:
            return s[start_index + len(start_tag):]