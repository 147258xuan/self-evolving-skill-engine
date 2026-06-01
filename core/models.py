"""
核心数据结构
"""
from __future__ import annotations
from dataclasses import dataclass, field, asdict
from enum import Enum
from typing import Dict, List, Any, Optional
from datetime import datetime
import hashlib
import json


class SkillStatus(Enum):
    DRAFT = "draft"
    TESTING = "testing"
    APPROVED = "approved"
    DEPRECATED = "deprecated"
    FAILED = "failed"


class TaskOutcome(Enum):
    SUCCESS = "success"
    FAILURE = "failure"
    PARTIAL = "partial"
    TIMEOUT = "timeout"


@dataclass
class SkillSignature:
    """技能签名 — 用于去重和检索"""
    name: str
    version: str
    capabilities: List[str]  # 能力标签，如 ["parse_csv", "financial_data"]
    hash: str = ""

    def __post_init__(self):
        raw = f"{self.name}:{self.version}:{','.join(sorted(self.capabilities))}"
        self.hash = hashlib.sha256(raw.encode()).hexdigest()[:12]


@dataclass
class SkillManifest:
    """技能清单"""
    name: str
    version: str
    description: str
    author: str = "evoskill"
    capabilities: List[str] = field(default_factory=list)
    input_schema: Dict[str, str] = field(default_factory=dict)
    output_schema: Dict[str, str] = field(default_factory=dict)
    dependencies: List[str] = field(default_factory=list)
    status: SkillStatus = SkillStatus.DRAFT
    created_at: str = ""
    tested_at: str = ""
    success_rate: float = 0.0
    call_count: int = 0

    def __post_init__(self):
        if not self.created_at:
            self.created_at = datetime.now().isoformat()


@dataclass
class TaskRecord:
    """任务执行记录"""
    task_id: str
    task_description: str
    outcome: TaskOutcome
    skill_used: Optional[str] = None
    output: Any = None
    error: Optional[str] = None
    trace: List[str] = field(default_factory=list)
    duration_ms: int = 0
    timestamp: str = ""

    def __post_init__(self):
        if not self.timestamp:
            self.timestamp = datetime.now().isoformat()


@dataclass
class FailureCase:
    """失败案例 — 用于进化分析"""
    task: TaskRecord
    context: Dict[str, Any]
    root_cause: Optional[str] = None
    suggested_fix: Optional[str] = None
    analyzed: bool = False


@dataclass
class EvolutionProposal:
    """进化提案 — 由分析 Agent 生成"""
    proposal_type: str          # NEW_SKILL | UPGRADE_SKILL | REWRITE_STRATEGY
    target: str                 # 目标技能名或策略名
    reason: str                 # 提案理由
    code_draft: Optional[str] = None
    expected_improvement: str = ""
    risk_level: str = "low"     # low | medium | high
    requires_approval: bool = True


@dataclass
class RewritePatch:
    """自我重写补丁"""
    target_module: str          # 要修改的模块
    old_code: str               # 原始代码片段
    new_code: str               # 新代码片段
    reason: str                 # 修改理由
    rollback_hash: str = ""     # 回滚用的哈希
    applied: bool = False
    timestamp: str = ""

    def __post_init__(self):
        if not self.timestamp:
            self.timestamp = datetime.now().isoformat()
        if not self.rollback_hash:
            self.rollback_hash = hashlib.sha256(self.old_code.encode()).hexdigest()[:16]
