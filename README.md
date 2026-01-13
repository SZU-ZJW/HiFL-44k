# HiFL-44k-method

一个用于生成高质量偏好学习数据集的系统，基于大语言模型（LLM）在代码修复任务中的多层级交互轨迹。该系统从开源 GitHub 项目中提取漏洞报告，通过多个模型生成候选解决方案，最终生成结构化的偏好学习数据集。

## 目录

- [特性](#特性)
- [系统架构](#系统架构)
- [安装](#安装)
- [快速开始](#快速开始)
- [使用指南](#使用指南)
- [数据流程](#数据流程)
- [配置说明](#配置说明)
- [FAQ](#faq)

## 特性

- **多层级分析**: 支持文件级、元素级（类/函数/方法）、行级三个粒度的代码分析
- **智能候选生成**: 使用 vLLM 加速的 LLM 推理生成多个候选答案
- **自动质量评估**: 基于 F1 分数自动评估候选答案质量
- **GRPO 数据构建**: 自动生成用于 GRPO (Group Relative Policy Optimization) 等算法的训练数据
- **高性能处理**: 支持多线程/多进程并行处理，GPU 加速推理
- **代码结构解析**: 使用 tree-sitter 和 libcst 进行精确的代码语法分析

## 系统架构

```
输入数据 (GitHub Bug Reports)
    ↓
多层级处理
├── 文件级: 识别相关文件
├── 元素级: 定位类/函数/方法
├── 行级: 精确到具体代码行
└── 不相关文件级 (可选): 识别不相关文件作为负例
    ↓
LLM 候选答案生成 (每个问题生成多个候选)
    ↓
质量评分 (F1 Score)
    ↓
多候选答案数据构建 (GRPO格式)
    ↓
最终数据集 (HiFL-data.jsonl)
```

## 安装

### 环境要求

- Python 3.7+
- CUDA-capable GPU (推荐用于 vLLM)
- 至少 16GB RAM
- 建议 4+ GPU 用于最佳性能

### 从源码安装

```bash
# 克隆仓库
git clone https://github.com/yourusername/HiFL-44k-method.git
cd HiFL-44k-method

# 安装依赖
pip install -r requirements.txt

# 以开发模式安装包（推荐）
pip install -e .
```

### 使用 pip 安装

```bash
pip install -e .
```

## 快速开始

### 1. 准备输入数据及代码库

将你的 GitHub bug 修复数据准备为 JSONL 格式，每行一个 JSON 对象：

```json
{
  "instance_id": "repo_owner__repo_name-issue_number",
  "problem_statement": "Bug 描述...",
  "modified_files": ["src/file.py"],
  "patch": "--- a/file\n+++ b/file\n...",
  "gold_patch": "正确的补丁内容"
}
```

**关键：代码库结构解析**

代码库 AST 结构信息是系统运行的**必需数据**。可以使用内置工具自动生成：

```python
from utils.gen.get_repo_structure import get_project_structure_from_scratch

# 为每个实例生成代码库结构
repo_structure = get_project_structure_from_scratch(
    repo_name="django/django",           # GitHub 仓库名
    commit_id="abc123def456",             # 特定 commit ID
    instance_id="django__django-12345",   # 实例标识符
    repo_playground="/tmp/repos"          # 临时工作目录
)

# repo_structure 包含：
# - 完整目录树
# - 每个 Python 文件的 AST 解析结果
# - 类定义（名称、行号、方法列表）
# - 函数定义（名称、行号）
# - 完整文件内容（按行分割）
```

**重要：元素级分析需要新旧两个版本**

对于元素级处理（`element/1-get_gt.py`），需要生成**两个版本**的代码库结构用于对比：

1. **旧版本（old_repo_structure）**：对应 bug 所在的原始 commit
2. **新版本（new_repo_structure）**：在旧版本基础上应用补丁（patch）后的代码库

```bash
# 生成两个版本用于元素级分析
python element/1-get_gt.py \
    --fin data/py_files_tree_8k.jsonl \
    --old-repo ./repo_struct/old_repo_structure/ \
    --new-repo ./repo_struct/new_repo_structure/ \
    --fout ./element/results/ground-truth.jsonl
```

**为什么需要两个版本？**
- 通过 AST 对比新旧版本，提取真实的代码变化（ground truth）
- 识别被修改的类、函数、方法、变量
- 确定准确的修改位置和范围


**注意事项：**
- 系统会自动克隆仓库、切换到指定 commit、解析 AST、然后清理临时文件
- 支持的仓库列表见 `utils/gen/get_repo_structure.py:6-19`
- 如果使用其他仓库，需要在 `repo_to_top_folder` 字典中添加映射



### 2. 配置提示词模板

编辑 `prompt/` 目录下的 YAML 文件来自定义提示词：

```yaml
# prompt/line_level.yaml
obtain_relevant_code_combine_top_n_prompt: |
  ### GitHub Problem Description ###
  {problem_statement}

  ### File Contents ###
  {file_contents}

  Please identify the relevant code elements...
```

### 3. 运行处理流程

**文件级处理:**

```bash
cd file
python 1-ask_LM_for_predict.py --model_path /path/to/model --temperature 0.7
python 2-process-predict-enhanced.py
python 3-GRM_data_candidates.py
```

**不相关文件处理:**

```bash
cd irrelevant
python 1-ask_LLM_for_predict.py --model_path /path/to/model --temperature 0.7
python 2-fix_key.py
python 3-calculate_scores.py
python 4-GRM_data_candidates.py
```

**元素级处理:**

```bash
cd element

# 1. 提取真实标签（需要新旧两个版本的代码库结构）
python 1-get_gt.py \
    --fin ../data/py_files_tree_8k.jsonl \
    --old-repo ../repo_struct/old_repo_structure/ \
    --new-repo ../repo_struct/new_repo_structure/ \
    --fout ./results/ground-truth.jsonl \
    --threads 72

# 2-8. 后续处理步骤
python 2-process_result_elements.py
python 3-get_file_set.py
python 4-get-skeleton.py
python 5-method2function.py
python 6-skeleton_to_yaml.py
python 7-zuhe.py
python 8-GRM_data_candidates.py
```

**说明：**
- `1-get_gt.py` 通过对比新旧版本代码库的 AST 结构，提取真实的修改元素
- `old_repo_structure/` 包含原始 commit 的代码库结构
- `new_repo_structure/` 包含应用补丁后的代码库结构
- 支持多线程处理（`--threads`），默认 72 个线程

**行级处理:**

```bash
cd line
python 1-modified_line.py
python 2-reformat_json.py
python 3-obtain_set_fanli.py
python 4-GRM_data_candidates.py
```



**合并数据集:**

```bash
# 生成偏好数据
python final_data/merge.py
```


## 输出数据格式

**最终 GRPO 训练数据集** (final_data/HiFL-data.jsonl):

这是用于 GRPO 训练的数据格式，每条数据包含多候选答案选择任务：

```json
{
  "problem": "You are tasked with selecting the single best answer...\n\nTASK DEFINITION & CONTEXT:\n{问题描述和文件上下文}\n\nCANDIDATE ANSWERS:\ncandidate 1:\n```\nfile1.py\nfile2.py\n```\n\ncandidate 2:\n```\nfile3.py\n```\n...",
  "solution": "```json\n{\n  \"answer\": \"candidate 3\"\n}\n```",
  "messages": [
    {
      "content": "You are tasked with selecting...",
      "role": "user"
    },
    {
      "content": "```json\n{\n  \"answer\": \"candidate 3\"\n}\n```",
      "role": "assistant"
    }
  ]
}
```

**数据来源层级：**
- `file_level_candidates.jsonl`: 文件级候选数据
- `irrelevant_file_candidates.jsonl`: 不相关文件候选数据
- `element_level_candidates.jsonl`: 元素级候选数据
- `line_level_candidates.jsonl`: 行级候选数据

所有层级数据通过 `final_data/merge.py` 合并并随机打乱后生成最终数据集。

**数据特点：**
- 每个问题包含 2-7 个候选答案
- 候选答案已随机打乱顺序
- 最佳答案基于 F1 分数选择
- 包含正例（高分答案）和负例（低分/错误答案）

## 配置说明

### 模型配置

在 `utils/model.py` 中配置 vLLM 参数：

```python
llm = LLM(
    model_name,
    tensor_parallel_size=4,      # GPU 并行数
    gpu_memory_utilization=0.95, # GPU 显存利用率
    trust_remote_code=True,
    enforce_eager=False
)
```

### 提示词配置

提示词模板位于 `prompt/` 目录：

- `file_level.yaml`: 文件级识别提示词
- `element_level.yaml`: 元素级定位提示词
- `line_level.yaml`: 行级分析提示词
- `related_level.yaml`: 相关性判断提示词
- `irrelevant_files.yaml`: 不相关文件识别提示词（可选）

### API 配置

如果使用远程 API (api_request.py):

```python
client = OpenAI(
    api_key="your-api-key",
    base_url="http://your-api-server:8005/v1"
)
```

## 目录结构

```
HiFL-44k-method/
├── data/                      # 输入数据
│   └── py_files_tree_8k.jsonl
├── file/                      # 文件级处理脚本
│   ├── 1-ask_LM_for_predict.py
│   ├── 2-process-predict-enhanced.py
│   └── 3-GRM_data_candidates.py
├── element/                   # 元素级处理脚本
│   ├── 1-get_gt.py
│   ├── 2-process_result_elements.py
│   ├── 3-get_file_set.py
│   ├── 4-get-skeleton.py
│   ├── 5-method2function.py
│   ├── 6-skeleton_to_yaml.py
│   ├── 7-zuhe.py
│   └── 8-GRM_data_candidates.py
├── line/                      # 行级处理脚本
│   ├── 1-modified_line.py
│   ├── 2-reformat_json.py
│   ├── 3-obtain_set_fanli.py
│   └── 4-GRM_data_candidates.py
├── irrelevant/                # 不相关文件处理脚本
│   ├── 1-ask_LLM_for_predict.py  # 预测不相关文件
│   ├── 2-fix_key.py              # 修复键值
│   ├── 3-calculate_scores.py    # 计算分数
│   └── 4-GRM_data_candidates.py  # 生成候选数据
├── utils/                     # 工具库
│   ├── model.py              # LLM 模型封装
│   ├── utils.py              # 工具函数
│   ├── log.py                # 日志配置
│   └── gen/                  # 生成工具
│       ├── gen.py
│       ├── utils.py
│       ├── get_repo_structure.py
│       └── parse_global_var.py
├── prompt/                    # 提示词模板
│   ├── file_level.yaml
│   ├── element_level.yaml
│   ├── line_level.yaml
│   └── related_level.yaml
├── final_data/                # 最终输出数据
│   ├── GRPO/
│   ├── merge.py
│   └── HiFL-data.jsonl
├── setup.py                   # 安装配置
├── requirements.txt           # 依赖列表
└── README.md                  # 本文件
```

## 常见问题 (FAQ)

### 1. 如何处理 GPU 内存不足？

调整 `utils/model.py` 中的参数：

```python
llm = LLM(
    model_name,
    tensor_parallel_size=2,      # 减少并行 GPU 数
    gpu_memory_utilization=0.7,  # 降低显存利用率
)
```

### 2. 如何加速处理速度？

- 增加并行线程数：`--num-threads 16`
- 使用更多 GPU：`tensor_parallel_size=8`
- 启用批处理：调整 vLLM 的 `max_num_batched_tokens`

### 3. 如何自定义数据格式？

修改对应的处理脚本，主要关注：
- 输入解析部分（读取 JSONL）
- 提示词构建部分（使用 YAML 模板）
- 输出格式化部分（写入 JSONL）

### 4. 如何调整候选答案评分策略？

**GRPO 格式（主流程）：**
系统自动基于 F1 分数选择最佳候选答案，无需手动调整阈值。

**DPO 格式（可选）：**
如果使用 `gen_preference_dataset.py` 生成 DPO 偏好对，可以调整分数差异阈值：

```python
SCORE_DIFF_THRESHOLD = 3  # 改为你想要的阈值
```

### 5. 如何使用不同的 LLM 模型？

```bash
python file/1-ask_LM_for_predict.py \
    --model_path /path/to/your/model \
    --temperature 0.7 \
    --top_p 0.9
```

### 6. 数据处理失败如何调试？

检查日志文件：

```bash
# 查看处理日志
cat logs/instance_id.log

# 查看错误信息
grep -r "ERROR" logs/
```

### 7. 如何处理大规模数据集？

- 分批处理数据
- 使用多台机器分布式处理
- 定期保存中间结果（每 300 条）

### 8. 不相关文件处理是必须的吗？

不是必须的，这是一个可选的处理流程：

- **使用场景**：当你需要生成更丰富的负例数据时
- **作用**：识别与问题明确无关的文件，作为对比数据
- **效果**：帮助模型更好地学习相关性判断

如果你的数据集已经有足够的负例或对比数据，可以跳过这个步骤。

### 9. 如何生成新旧两个版本的代码库结构？

元素级分析需要对比新旧两个版本。生成步骤如下：

**步骤 1：生成旧版本结构（原始 commit）**

```python
from utils.gen.get_repo_structure import get_project_structure_from_scratch
import json

# 为每个实例生成旧版本结构
for entry in data:
    instance_id = entry['instance_id']
    repo_name = entry['repo']
    base_commit = entry['base_commit']  # bug 所在的原始 commit

    old_structure = get_project_structure_from_scratch(
        repo_name=repo_name,
        commit_id=base_commit,
        instance_id=instance_id,
        repo_playground="/tmp/old_repos"
    )

    # 保存到 old_repo_structure/
    with open(f'repo_struct/old_repo_structure/{instance_id}.json', 'w') as f:
        json.dump(old_structure, f)
```

**步骤 2：生成新版本结构（应用补丁后）**

```python
import subprocess
import tempfile
import os

# 克隆仓库并应用补丁
for entry in data:
    instance_id = entry['instance_id']
    repo_name = entry['repo']
    base_commit = entry['base_commit']
    patch = entry['patch']  # 或 gold_patch

    # 1. 克隆到临时目录并切换到 base_commit
    temp_dir = tempfile.mkdtemp()
    subprocess.run(['git', 'clone', f'https://github.com/{repo_name}.git', temp_dir])
    subprocess.run(['git', '-C', temp_dir, 'checkout', base_commit])

    # 2. 应用补丁
    patch_file = f'{temp_dir}/temp.patch'
    with open(patch_file, 'w') as f:
        f.write(patch)
    subprocess.run(['git', '-C', temp_dir, 'apply', patch_file])

    # 3. 解析新版本的 AST
    from utils.gen.get_repo_structure import create_structure
    new_structure = {
        'repo': repo_name,
        'base_commit': base_commit,
        'instance_id': instance_id,
        'structure': create_structure(temp_dir)
    }

    # 4. 保存到 new_repo_structure/
    with open(f'repo_struct/new_repo_structure/{instance_id}.json', 'w') as f:
        json.dump(new_structure, f)

    # 5. 清理临时目录
    subprocess.run(['rm', '-rf', temp_dir])
```

**注意：**
- 新旧版本必须使用相同的 `instance_id` 命名
- 两个目录结构应该一致：`{instance_id}.json`
- 这个过程可以并行处理以提高效率

### 10. 如何添加对新 GitHub 仓库的支持？

系统默认支持以下仓库（见 `utils/gen/get_repo_structure.py:6-19`）：
- django/django
- sphinx-doc/sphinx
- scikit-learn/scikit-learn
- sympy/sympy
- pytest-dev/pytest
- matplotlib/matplotlib
- astropy/astropy
- pydata/xarray
- mwaskom/seaborn
- psf/requests
- pylint-dev/pylint
- pallets/flask

**添加新仓库：**

编辑 `utils/gen/get_repo_structure.py`，在 `repo_to_top_folder` 字典中添加映射：

```python
repo_to_top_folder = {
    # ... 现有映射 ...
    "your-org/your-repo": "your-repo",  # 添加你的仓库
}
```

然后正常使用 `get_project_structure_from_scratch()` 生成结构。

## 引用

如果你在研究中使用了 HiFL-44k-method，请引用：

```bibtex
@inproceedings{zhang2025hierarchical,
  title={Hierarchical Reward Modeling for Fault Localization in Large Code Repositories},
  author={Zhang, Jiwei and Lian, Jianxun and Qin, Haiming and Zhou, Mingyang and Lu, KeZhong and Mao, Rui and Liao, Hao},
  booktitle={Findings of the Association for Computational Linguistics: EMNLP 2025},
  pages={17782--17796},
  year={2025}
}
```

## 许可证

本项目采用 MIT 许可证。详见 LICENSE 文件。

## 贡献

欢迎提交 Issue 和 Pull Request！

## 致谢

- 感谢 vLLM 团队提供的高性能推理引擎
- 感谢 tree-sitter 和 libcst 团队提供的代码解析工具
- 感谢所有开源贡献者
