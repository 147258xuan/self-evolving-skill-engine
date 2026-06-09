"""数据结构定义：技能、错误、修复尝试等"""

import uuid
from enum import Enum
from typing import Dict, List, Any, Optional
from dataclasses import dataclass, field, asdict
from datetime import datetime


class FailureType(Enum):
    """四类失败精准归类枚举"""
    RULE_VIOLATION = "领域规则违反"
    PERCEPTION_ERROR = "感知输出提取错误"
    CONTEXT_HALLUCINATION = "上下文误解/幻觉"
    INCOMPLETE_EXECUTION = "不完整执行"


class AttemptOutcome(Enum):
    """修复尝试的结果"""
    SUCCESS = "成功"
    FAILED = "失败"
    REGRESSION = "回归退化"
    ROLLBACK = "已回滚"


@dataclass
class ErrorAppendixEntry:
    """动态错误附录条目"""
    entry_id: str
    failure_type: FailureType
    trigger_condition: str
    fix_patch: str
    hit_count: int = 0
    created_at: str = field(default_factory=lambda: datetime.now().isoformat())

    def to_dict(self) -> Dict[str, Any]:
        d = asdict(self)
        d["failure_type"] = self.failure_type.value
        return d

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "ErrorAppendixEntry":
        d["failure_type"] = FailureType(d["failure_type"])
        return cls(**d)


@dataclass
class FixAttempt:
    """每次修复尝试的完整记录，无论成功失败"""
    attempt_id: str
    entry_id: str  # 关联的附录条目
    skill_id: str
    failure_type: str
    trigger_condition: str
    fix_patch: str
    outcome: AttemptOutcome
    error_before: int  # 修复前错误数
    error_after: int   # 修复后错误数
    notes: str = ""
    created_at: str = field(default_factory=lambda: datetime.now().isoformat())

    def to_dict(self) -> Dict[str, Any]:
        d = asdict(self)
        d["outcome"] = self.outcome.value
        return d

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "FixAttempt":
        d["outcome"] = AttemptOutcome(d["outcome"])
        return cls(**d)


@dataclass
class SkillSnapshot:
    """技能在某次修复前的完整状态快照"""
    snapshot_id: str
    skill_id: str
    skill_state: Dict[str, Any]  # Skill.to_dict() 的深拷贝
    error_count_at_snapshot: int
    created_at: str = field(default_factory=lambda: datetime.now().isoformat())


@dataclass
class Skill:
    """可复用技能手册结构"""
    skill_id: str
    name: str
    version: str
    fixed_core_rules: Dict[str, Any]
    dynamic_error_appendix: List[ErrorAppendixEntry] = field(default_factory=list)
    steps: List[str] = field(default_factory=list)
    error_count: int = 0  # 累计错误计数，用于回归检测

    def to_dict(self) -> Dict[str, Any]:
        return {
            "skill_id": self.skill_id,
            "name": self.name,
            "version": self.version,
            "fixed_core_rules": self.fixed_core_rules,
            "dynamic_error_appendix": [e.to_dict() for e in self.dynamic_error_appendix],
            "steps": self.steps,
            "error_count": self.error_count,
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "Skill":
        return cls(
            skill_id=d["skill_id"],
            name=d["name"],
            version=d["version"],
            fixed_core_rules=d["fixed_core_rules"],
            dynamic_error_appendix=[ErrorAppendixEntry.from_dict(e) for e in d.get("dynamic_error_appendix", [])],
            steps=d.get("steps", []),
            error_count=d.get("error_count", 0),
        )
