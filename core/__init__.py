"""Self-Evolving Skill Engine - Core Modules"""

from .models import (
    FailureType,
    ErrorAppendixEntry,
    AttemptOutcome,
    FixAttempt,
    SkillSnapshot,
    Skill,
)
from .llm import call_llm, LLM_ENDPOINT, LLM_API_KEY, LLM_MODEL
from .evolution import SelfEvolvingSkillEngine
from .skill_store import SkillStore
from .benchmark import BenchmarkScorer, BenchmarkDataset, BenchmarkRunner
from .hyper_agent import HyperAgent
from .rules_guard import ClassificationRulesGuard, SecurityError

__version__ = "2.0"
__all__ = [
    "FailureType",
    "ErrorAppendixEntry",
    "AttemptOutcome",
    "FixAttempt",
    "SkillSnapshot",
    "Skill",
    "call_llm",
    "SelfEvolvingSkillEngine",
    "SkillStore",
    "BenchmarkScorer",
    "BenchmarkDataset",
    "BenchmarkRunner",
    "HyperAgent",
    "ClassificationRulesGuard",
    "SecurityError",
]
