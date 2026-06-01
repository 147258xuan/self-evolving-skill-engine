"""
Orchestrator — 组合 EvoSkill + HyperAgent 的顶层编排器
"""
from __future__ import annotations
import logging
from typing import Dict, Any, Optional

from .models import TaskRecord
from .skill_store import SkillStore
from .llm import LLMBackend, create_backend
from .evolution import EvoSkillEngine
from .hyper_agent import HyperAgent
from config.settings import FrameworkConfig

logger = logging.getLogger(__name__)


class Agent:
    """
    顶层 Agent — 编排 EvoSkill 进化 + HyperAgent 自我修改

    工作流:
    1. 接收任务
    2. EvoSkill 引擎尝试执行（含自动进化重试）
    3. HyperAgent 监控性能，必要时重写策略
    4. 输出结果
    """

    def __init__(self, config: FrameworkConfig = None):
        config = config or FrameworkConfig()

        # 初始化 LLM
        self.llm = create_backend(config.llm)

        # 初始化技能仓库
        self.skill_store = SkillStore(config.skill_library_path)

        # 初始化 EvoSkill 引擎
        self.evo_engine = EvoSkillEngine(
            skill_store=self.skill_store,
            llm=self.llm,
            max_retries=config.evo.max_retries,
            min_failures_to_evolve=config.evo.min_failures_to_evolve,
            auto_approve=config.evo.auto_approve_skills,
        )

        # 初始化 HyperAgent
        self.hyper = HyperAgent(
            llm=self.llm,
            max_rewrites=config.hyper.max_rewrites_per_session,
            require_approval=config.hyper.require_approval,
            rollback_on_regression=config.hyper.rollback_on_regression,
        )

        # 注册默认策略
        self._register_default_strategies()

        self._task_count = 0

    def _register_default_strategies(self):
        """注册可被 HyperAgent 重写的默认策略"""
        self.hyper.register_strategy(
            "task_routing",
            code=self._default_routing_strategy(),
            path=""
        )

    def _default_routing_strategy(self) -> str:
        return '''# Task Routing Strategy
# 负责决定任务应该走哪条执行路径

def route(task_description: str, context: dict) -> str:
    """
    路由策略:
    - "skill"  → 优先使用已有技能
    - "llm"    → 直接用 LLM 处理
    - "hybrid" → 混合模式
    """
    # 默认策略: 优先技能，降级到 LLM
    return "skill"
'''

    def run(self, task: str, context: Dict[str, Any] = None) -> TaskRecord:
        """
        执行任务

        完整流程:
        1. 路由决策
        2. EvoSkill 执行（含进化重试）
        3. 性能追踪
        4. 元认知反思（可选）
        """
        context = context or {}
        self._task_count += 1
        logger.info(f"=== 任务 #{self._task_count}: {task[:80]} ===")

        # Step 1: 路由
        route_result = self._apply_routing(task, context)
        logger.info(f"路由决策: {route_result}")

        # Step 2: EvoSkill 执行
        record = self.evo_engine.run(task, context)

        # Step 3: 通知 HyperAgent
        self.hyper.on_task_complete(record)

        # Step 4: 检查是否需要元认知反思
        if self.hyper.should_reflect():
            logger.info("启动元认知反思...")
            patch = self.hyper.reflect()
            if patch:
                self.hyper.apply_patch(patch)

        # 检查回归
        if self.hyper.check_regression():
            logger.warning("检测到性能回滚，执行回滚...")
            self.hyper.rollback_all()

        return record

    def _apply_routing(self, task: str, context: Dict) -> str:
        """应用路由策略（受限执行环境）"""
        strategy = self.hyper.strategies.get("task_routing")
        if not strategy:
            return "skill"

        # 受限执行环境：只暴露安全的 builtins
        safe_builtins = {
            "len": len, "str": str, "int": int, "float": float,
            "bool": bool, "list": list, "dict": dict, "tuple": tuple,
            "set": set, "min": min, "max": max, "sum": sum,
            "sorted": sorted, "reversed": reversed, "enumerate": enumerate,
            "zip": zip, "map": map, "filter": filter, "any": any, "all": all,
            "isinstance": isinstance, "hasattr": hasattr, "getattr": getattr,
            "print": print, "range": range, "type": type,
        }
        restricted_globals = {"__builtins__": safe_builtins}
        local_vars = {}
        try:
            exec(strategy.code, restricted_globals, local_vars)
            if "route" in local_vars:
                result = local_vars["route"](task, context)
                if result not in ("skill", "llm", "hybrid"):
                    logger.warning(f"路由策略返回非法值 '{result}'，回退到 skill")
                    return "skill"
                return result
        except Exception as e:
            logger.warning(f"路由策略执行失败: {e}")

        return "skill"

    @property
    def stats(self) -> Dict:
        """综合统计"""
        return {
            "tasks_completed": self._task_count,
            "evo": self.evo_engine.stats,
            "hyper": self.hyper.stats,
            "skills": len(self.skill_store.list_skills()),
        }

    def report(self) -> str:
        """生成状态报告"""
        s = self.stats
        return f"""
╔══════════════════════════════════════╗
║         EvoSkill Agent Report        ║
╠══════════════════════════════════════╣
║ Tasks Completed:  {s['tasks_completed']:>6}             ║
║ Skills Available: {s['skills']:>6}             ║
╠══════════ Evolution ════════════════╣
║ Total Tasks:   {s['evo']['total_tasks']:>6}             ║
║ Successes:     {s['evo']['successes']:>6}             ║
║ Failures:      {s['evo']['failures']:>6}             ║
║ Evo Cycles:    {s['evo']['evolution_cycles']:>6}             ║
╠══════════ HyperAgent ══════════════╣
║ Rewrites:      {s['hyper']['rewrite_count']:>6}             ║
║ Success Rate:  {s['hyper']['recent_success_rate']:>5.0%}             ║
║ Avg Duration:  {s['hyper']['recent_avg_duration']:>6.0f}ms           ║
╚══════════════════════════════════════╝"""
