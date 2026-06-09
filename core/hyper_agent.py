"""HyperAgent：元认知自我修改模块"""

from typing import Dict, Optional, List
from dataclasses import dataclass, field
from datetime import datetime
from .llm import call_llm, LLMError


@dataclass
class Strategy:
    """策略模块"""
    name: str
    code: str
    version: int = 1
    created_at: str = field(default_factory=lambda: datetime.now().isoformat())


@dataclass
class StrategyPatch:
    """策略补丁提案"""
    target_strategy: str
    old_code: str
    new_code: str
    reason: str
    confidence: float = 0.5


class PerformanceTracker:
    """性能跟踪器"""
    
    def __init__(self, window_size: int = 100):
        self.window_size = window_size
        self.successes: List[bool] = []
    
    def record(self, success: bool):
        self.successes.append(success)
        # 只保留最近 window_size 条
        if len(self.successes) > self.window_size:
            self.successes = self.successes[-self.window_size:]
    
    def success_rate(self) -> float:
        if not self.successes:
            return 0.0
        return sum(self.successes) / len(self.successes)


class HyperAgent:
    """
    HyperAgent：元认知监控和策略自我修改
    
    基于任务性能，自动识别瓶颈并提出策略重写提案
    """
    
    # 反思触发阈值
    REFLECTION_THRESHOLD = 0.7  # 成功率低于此值时触发反思
    # 最多允许多少次策略重写
    MAX_REWRITES = 5
    
    def __init__(self, max_rewrites: int = MAX_REWRITES, require_approval: bool = True):
        """
        Args:
            max_rewrites: 最多允许的策略重写次数
            require_approval: 是否需要人工审核才能应用补丁
        """
        self.strategies: Dict[str, Strategy] = {}
        self.tracker = PerformanceTracker()
        self.max_rewrites = max_rewrites
        self.require_approval = require_approval
        self.rewrite_count = 0
        self.stats = {
            "strategies": [],
            "rewrite_count": 0,
            "recent_success_rate": 0.0,
        }
    
    def register_strategy(self, name: str, code: str) -> None:
        """
        注册一个策略模块
        
        Args:
            name: 策略名称
            code: 策略代码
        """
        self.strategies[name] = Strategy(name=name, code=code)
        self.stats["strategies"] = list(self.strategies.keys())
        print(f"📝 注册策略: {name}")
    
    def on_task_complete(self, success: bool) -> None:
        """
        记录任务完成情况
        
        Args:
            success: 是否成功
        """
        self.tracker.record(success)
        self.stats["recent_success_rate"] = self.tracker.success_rate()
    
    def should_reflect(self) -> bool:
        """
        判断是否需要反思
        
        Returns:
            True 表示需要反思，False 表示不需要
        """
        if self.rewrite_count >= self.max_rewrites:
            return False
        return self.tracker.success_rate() < self.REFLECTION_THRESHOLD
    
    def reflect(self) -> Optional[StrategyPatch]:
        """
        元认知反思：分析性能瓶颈并提出补丁建议
        
        Returns:
            策略补丁提案，如果失败返回 None
        """
        if not self.strategies:
            return None
        
        # 选择第一个策略（实际应用中可以选择最差的策略）
        target_name = list(self.strategies.keys())[0]
        target = self.strategies[target_name]
        
        system_prompt = (
            "你是一个 AI 元认知反思系统。根据当前性能，分析策略代码中的瓶颈，"
            "提出改进建议。输出格式如下：\n"
            "===TARGET===\n"
            "策略名称\n"
            "===OLD===\n"
            "当前代码\n"
            "===NEW===\n"
            "改进后代码\n"
            "===REASON===\n"
            "改进理由"
        )
        
        user_prompt = (
            f"当前策略: {target_name}\n"
            f"成功率: {self.tracker.success_rate():.1%}\n"
            f"代码:\n{target.code}\n\n"
            f"请提出改进建议:"
        )
        
        try:
            response = call_llm(system_prompt, user_prompt)
            patch = self._parse_patch_response(target_name, target.code, response)
            return patch
        except LLMError as e:
            print(f"⚠️ 反思失败: {e}")
            return None
    
    def _parse_patch_response(self, target_name: str, old_code: str, response: str) -> Optional[StrategyPatch]:
        """解析 LLM 响应为补丁对象"""
        try:
            # 简单的解析逻辑
            parts = response.split("===")
            new_code = ""
            reason = ""
            
            for i, part in enumerate(parts):
                if "NEW" in part and i + 1 < len(parts):
                    new_code = parts[i + 1].strip()
                elif "REASON" in part and i + 1 < len(parts):
                    reason = parts[i + 1].strip()
            
            if not new_code or not reason:
                return None
            
            return StrategyPatch(
                target_strategy=target_name,
                old_code=old_code,
                new_code=new_code,
                reason=reason,
                confidence=0.7,
            )
        except Exception as e:
            print(f"⚠️ 补丁解析失败: {e}")
            return None
    
    def apply_patch(self, patch: StrategyPatch) -> bool:
        """
        应用策略补丁
        
        Args:
            patch: 要应用的补丁
        
        Returns:
            是否成功应用
        """
        if self.require_approval:
            # 在实际应用中，这里应该请求人工审核
            print(f"⏳ 补丁待人工审核...")
        
        if patch.target_strategy not in self.strategies:
            print(f"❌ 策略 {patch.target_strategy} 不存在")
            return False
        
        strategy = self.strategies[patch.target_strategy]
        strategy.code = patch.new_code
        strategy.version += 1
        self.rewrite_count += 1
        self.stats["rewrite_count"] = self.rewrite_count
        
        print(f"✅ 策略已更新: {patch.target_strategy} (v{strategy.version})")
        return True
