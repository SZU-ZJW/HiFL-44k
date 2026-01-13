from setuptools import setup, find_packages

setup(
    name="hifl-method",
    version="1.0.0",
    description="HiFL: Hierarchical Fine-grained Learning for Code Repair - A system for generating preference learning datasets",
    author="ZJW",
    packages=find_packages(),
    python_requires=">=3.7",
    install_requires=[
        "vllm>=0.3.0",
        "transformers>=4.30.0",
        "tree-sitter>=0.20.0",
        "libcst>=0.4.0",
        "pyyaml>=6.0",
        "tqdm>=4.65.0",
        "matplotlib>=3.5.0",
        "numpy>=1.21.0",
        "openai>=1.0.0",
    ],
    entry_points={
        "console_scripts": [
            "hifl-gen-preference=gen_preference_dataset:main",
            "hifl-convert-rm=convert_rm_to_preference:main",
        ],
    },
    classifiers=[
        "Development Status :: 4 - Beta",
        "Intended Audience :: Developers",
        "Intended Audience :: Science/Research",
        "Topic :: Scientific/Engineering :: Artificial Intelligence",
        "Programming Language :: Python :: 3",
        "Programming Language :: Python :: 3.7",
        "Programming Language :: Python :: 3.8",
        "Programming Language :: Python :: 3.9",
        "Programming Language :: Python :: 3.10",
    ],
)
