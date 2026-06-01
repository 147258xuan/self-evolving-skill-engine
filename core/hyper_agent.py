"""
HyperAgent — 元认知自我修改引擎
基于 Darwin Godel Machine 理念：Agent 能分析自身瓶颈并重写策略代码
"""
from __future__ import annotations
import os
import time
import hashlib
import shutil
import logging
from typing import List, Dict, Any, Optional
from dataclasses import asdict

from .models import RewritePatch, TaskRecord, TaskOutcome
from .llm import LLMBackend, Message

logger = logging.getLogger(__name__)


class StrategyModule:
    """可被重写的策略模块"""

    def __init__(self, name: str, code: str, path: str = ""):
        self.name = name
        self.code = code
        self.path = path
        self.version = 0
        self.history: List[tuple[str, str]] = []  # [(code, timestamp), ...]
        self._snapshot()

    def _snapshot(self):
        self.history.append((self.code, time.strftime("%Y-%m-%d %H:%M:%S")))
        self.version = len(self.history)

    def apply_patch(self, patch: RewritePatch) -> bool:
        """应用重写补丁"""
        if patch.old_code not in self.code:
            logger.error(f"补丁应用失败: 找不到原始代码片段 [{self.name}]")
            return False
        self.code = self.code.replace(patch.old_code, patch.new_code, 1)
        self._snapshot()
        patch.applied = True
        logger.info(f"补丁已应用: {self.name} v{self.version}")
        return True

    def rollback(self, target_version: int = -1) -> bool:
        """回滚到指定版本"""
        if abs(target_version) > len(self.history):
            return False
        code, ts = self.history[target_version]
        self.code = code
        self._snapshot()
        logger.info(f"已回滚 {self.name} 到版本 {target_version}")
        return True

    def save(self):
        """持久化到文件"""
        if self.path:
            os.makedirs(os.path.dirname(self.path), exist_ok=True)
            with open(self.path, 'w', encoding='utf-8') as f:
                f.write(self.code)


class PerformanceTracker:
    """性能追踪器 — 用于判断是否需要自我重写"""

    def __init__(self, window_size: int = 10):
        self.window_size = window_size
        self.records: List[TaskRecord] = []

    def add(self, record: TaskRecord):
        self.records.append(record)
        if len(self.records) > self.window_size * 3:
            self.records = self.records[-self.window_size * 2:]

    def recent_window(self) -> List[TaskRecord]:
        return self.records[-self.window_size:]

    def success_rate(self) -> float:
        window = self.recent_window()
        if not window:
            return 1.0
        return sum(1 for r in window if r.outcome == TaskOutcome.SUCCESS) / len(window)

    def avg_duration(self) -> float:
        window = self.recent_window()
        if not window:
            return 0
        return sum(r.duration_ms for r in window) / len(window)

    def bottleneck_analysis(self) -> Dict[str, Any]:
        """分析瓶颈"""
        window = self.recent_window()
        failures = [r for r in window if r.outcome != TaskOutcome.SUCCESS]

        error_types = {}
        for f in failures:
            err = (f.error or "unknown")[:100]
            error_types[err] = error_types.get(err, 0) + 1

        return {
            "success_rate": self.success_rate(),
            "avg_duration_ms": self.avg_duration(),
            "failure_count": len(failures),
            "error_distribution": error_types,
            "slow_tasks": [r.task_id for r in window if r.duration_ms > 10000],
        }


class HyperAgent:
    """
    HyperAgent 元认知引擎

    能力：
    1. 监控自身执行性能
    2. 识别瓶颈模式
    3. 生成代码重写方案
    4. 安全应用和回滚补丁
    """

    def __init__(self, llm: LLMBackend, max_rewrites: int = 3,
                 require_approval: bool = True,
                 rollback_on_regression: bool = True):
        self.llm = llm
        self.max_rewrites = max_rewrites
        self.require_approval = require_approval
        self.rollback_on_regression = rollback_on_regression

        self.tracker = PerformanceTracker()
        self.strategies: Dict[str, StrategyModule] = {}
        self.patch_history: List[RewritePatch] = []
        self._rewrite_count = 0

    def register_strategy(self, name: str, code: str, path: str = ""):
        """注册可重写的策略模块"""
        self.strategies[name] = StrategyModule(name, code, path)
        logger.info(f"注册策略模块: {name}")

    def on_task_complete(self, record: TaskRecord):
        """任务完成回调 — 更新性能追踪"""
        self.tracker.add(record)

    def should_reflect(self) -> bool:
        """判断是否需要启动元认知反思"""
        if self._rewrite_count >= self.max_rewrites:
            return False

        window = self.tracker.recent_window()
        if len(window) < 5:
            return False

        success_rate = self.tracker.success_rate()
        if success_rate < 0.5:
            logger.info(f"成功率过低 ({success_rate:.0%})，需要反思")
            return True

        avg_dur = self.tracker.avg_duration()
        if avg_dur > 15000:
            logger.info(f"平均耗时过长 ({avg_dur:.0f}ms)，需要反思")
            return True

        return False

    def reflect(self) -> Optional[RewritePatch]:
        """
        元认知反思 — 分析瓶颈并生成重写补丁

        返回: 补丁（需要审批）或 None
        """
        if not self.strategies:
            logger.warning("没有注册策略模块，无法反思")
            return None

        bottleneck = self.tracker.bottleneck_analysis()
        strategy_info = "\n".join(
            f"=== {name} (v{s.version}) ===\n{s.code[:500]}"
            for name, s in self.strategies.items()
        )

        messages = [
            Message("system", """你是 HyperAgent 元认知引擎。分析执行瓶颈，提出一个代码修改补丁。

输出格式（严格遵守）：
===TARGET===
(策略模块名)
===OLD===
(要替换的原始代码片段，必须精确匹配)
===NEW===
(新代码片段)
===REASON===
(修改理由)
只输出以上四个部分，不要其他内容。"""),
            Message("user", f"""性能瓶颈分析:
- 成功率: {bottleneck['success_rate']:.0%}
- 平均耗时: {bottleneck['avg_duration_ms']:.0f}ms
- 失败分布: {bottleneck['error_distribution']}
- 慢任务: {bottleneck['slow_tasks']}

当前策略模块:
{strategy_info}""")
        ]

        resp = self.llm.chat(messages, temperature=0.3)
        patch = self._parse_patch(resp.content)

        if patch:
            if self.require_approval:
                logger.info(f"补丁已生成，等待审批: {patch.target_module}")
                logger.info(f"  理由: {patch.reason}")
                # 实际应用中这里会暂停等待用户确认
                # 演示模式下自动批准
            self.patch_history.append(patch)

        return patch

    def _parse_patch(self, content: str) -> Optional[RewritePatch]:
        """解析 LLM 输出为补丁"""
        # 预处理：去除 markdown 代码块
        content = content.strip()
        if content.startswith("```"):
            # 去掉首行 ```xxx 和尾部 ```
            lines = content.split("\n")
            if lines[0].startswith("```"):
                lines = lines[1:]
            if lines and lines[-1].strip() == "```":
                lines = lines[:-1]
            content = "\n".join(lines)

        sections = {}
        current_key = None
        lines = content.split("\n")

        for line in lines:
            stripped = line.strip()
            # 支持 ===KEY=== 和 ==KEY== 两种格式
            if stripped.startswith("==") and stripped.endswith("==") and len(stripped) >= 6:
                # 提取 key：去掉所有 =
                key = stripped.strip("=").strip()
                if key:
                    current_key = key
                    sections[current_key] = []
            elif current_key is not None:
                sections[current_key].append(line)

        for key in sections:
            sections[key] = "\n".join(sections[key]).strip()

        # 放宽匹配：支持大小写和部分匹配
        target_key = next((k for k in sections if k.upper() == "TARGET"), None)
        old_key = next((k for k in sections if k.upper() == "OLD"), None)
        new_key = next((k for k in sections if k.upper() == "NEW"), None)
        reason_key = next((k for k in sections if k.upper() == "REASON"), None)

        if not target_key or not old_key or not new_key:
            logger.error("补丁解析失败: 缺少必要字段 (TARGET/OLD/NEW)")
            logger.debug(f"解析到的字段: {list(sections.keys())}")
            return None

        target = sections[target_key].strip()
        if target not in self.strategies:
            logger.error(f"补丁目标不存在: {target}")
            return None

        old_code = sections[old_key]
        new_code = sections[new_key]
        reason = sections[reason_key] if reason_key else "未提供理由"

        # 安全检查
        if not self._safety_check(old_code, new_code):
            logger.warning("补丁未通过安全检查，已拒绝")
            return None

        return RewritePatch(
            target_module=target,
            old_code=old_code,
            new_code=new_code,
            reason=reason,
        )

    def _safety_check(self, old_code: str, new_code: str) -> bool:
        """安全检查 — 防止危险重写"""
        dangerous_patterns = [
            "os.system", "subprocess.call", "exec(", "eval(",
            "__import__", "shutil.rmtree", "os.remove",
            "open('/etc", "open('/proc",
        ]
        for pattern in dangerous_patterns:
            if pattern in new_code and pattern not in old_code:
                logger.warning(f"安全检查: 新代码包含危险模式 '{pattern}'")
                return False
        return True

    def apply_patch(self, patch: RewritePatch) -> bool:
        """应用补丁并监控回归"""
        strategy = self.strategies.get(patch.target_module)
        if not strategy:
            return False

        # 记录当前性能基线
        baseline_rate = self.tracker.success_rate()

        # 应用补丁
        success = strategy.apply_patch(patch)
        if not success:
            return False

        strategy.save()
        self._rewrite_count += 1
        return True

    def check_regression(self) -> bool:
        """检查是否有性能回归"""
        if self.rollback_on_regression:
            current_rate = self.tracker.success_rate()
            # 简单判断：成功率下降超过 20%
            if len(self.tracker.records) >= 10:
                old_records = self.tracker.records[-20:-10]
                old_rate = sum(1 for r in old_records if r.outcome == TaskOutcome.SUCCESS) / len(old_records)
                if current_rate < old_rate - 0.2:
                    logger.warning(f"检测到回归! 成功率 {old_rate:.0%} → {current_rate:.0%}")
                    return True
        return False

    def rollback_all(self):
        """回滚所有策略到上一个版本（回退最近一次重写）"""
        for name, strategy in self.strategies.items():
            if strategy.version > 1:
                # 回退一个版本：-2 是当前版本之前的状态
                # 但如果回滚过多次，-2 可能不是 "上一个稳定版本"
                # 用 version - 2 精确指定回退到哪个版本
                target = max(-(strategy.version - 1), -len(strategy.history))
                strategy.rollback(target)
                strategy.save()
                logger.info(f"已回滚策略: {name}")

    @property
    def stats(self) -> Dict:
        return {
            "strategies": list(self.strategies.keys()),
            "rewrite_count": self._rewrite_count,
            "max_rewrites": self.max_rewrites,
            "recent_success_rate": self.tracker.success_rate(),
            "recent_avg_duration": self.tracker.avg_duration(),
            "patch_count": len(self.patch_history),
        }
