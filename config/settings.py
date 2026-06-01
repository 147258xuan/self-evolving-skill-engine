"""
EvoSkill Framework 配置
"""
from dataclasses import dataclass, field
from typing import Optional
import json
import os


@dataclass
class LLMConfig:
    """LLM 调用配置"""
    provider: str = "openai"
    model: str = "gpt-4o"
    api_key: str = ""
    base_url: str = ""
    temperature: float = 0.7
    max_tokens: int = 4096
    timeout: int = 60


@dataclass
class EvoConfig:
    """EvoSkill 进化循环配置"""
    max_retries: int = 3                # 单任务最大重试次数
    failure_buffer_size: int = 100      # 失败案例缓存上限
    min_failures_to_evolve: int = 3     # 触发进化的最小失败数
    skill_test_timeout: int = 30        # 技能测试超时(秒)
    auto_approve_skills: bool = False   # 是否自动批准新技能
    max_concurrent_skills: int = 5      # 最大并发技能数


@dataclass
class HyperConfig:
    """HyperAgent 自我修改配置"""
    enable_self_rewrite: bool = True    # 是否允许自我重写
    max_rewrites_per_session: int = 3   # 单次会话最大重写次数
    require_approval: bool = True       # 重写是否需要人工审批
    rollback_on_regression: bool = True # 回归时是否自动回滚
    performance_window: int = 10        # 性能评估窗口大小


@dataclass
class FrameworkConfig:
    """框架总配置"""
    llm: LLMConfig = field(default_factory=LLMConfig)
    evo: EvoConfig = field(default_factory=EvoConfig)
    hyper: HyperConfig = field(default_factory=HyperConfig)
    skill_library_path: str = "./skills"
    log_level: str = "INFO"

    @classmethod
    def from_file(cls, path: str) -> "FrameworkConfig":
        if not os.path.exists(path):
            return cls()
        with open(path, 'r', encoding='utf-8') as f:
            data = json.load(f)
        config = cls()
        if 'llm' in data:
            config.llm = LLMConfig(**data['llm'])
        if 'evo' in data:
            config.evo = EvoConfig(**data['evo'])
        if 'hyper' in data:
            config.hyper = HyperConfig(**data['hyper'])
        for k in ('skill_library_path', 'log_level'):
            if k in data:
                setattr(config, k, data[k])
        return config

    def save(self, path: str):
        from dataclasses import asdict
        os.makedirs(os.path.dirname(path) or '.', exist_ok=True)
        with open(path, 'w', encoding='utf-8') as f:
            json.dump(asdict(self), f, indent=2, ensure_ascii=False)
