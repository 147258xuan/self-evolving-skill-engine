"""EvoSkill 进化引擎核心逻辑"""

import uuid
import copy
from pathlib import Path
from typing import Dict, List, Optional, Any
from .models import (
    Skill,
    FailureType,
    ErrorAppendixEntry,
    FixAttempt,
    AttemptOutcome,
    SkillSnapshot,
)
from .llm import call_llm, LLMError
from .skill_store import SkillStore
from .rules_guard import ClassificationRulesGuard


class SelfEvolvingSkillEngine:
    """
    自我进化技能引擎
    
    核心机制：
    - 固定核心规则保护
    - 动态错误附录学习
    - 快照+回滚机制
    - LLM 驱动修复
    """

    # 回归检测阈值：修复后错误数超过此倍数则触发回滚
    REGRESSION_MULTIPLIER = 1.5
    # 最少需要多少次错误才能触发回归检测（避免冷启动误判）
    MIN_ERRORS_FOR_REGRESSION = 1
    # 每个技能最多保留多少个快照
    MAX_SNAPSHOTS_PER_SKILL = 10
    # 附录最大条目数
    MAX_APPENDIX_SIZE = 1000

    def __init__(self, data_dir: Optional[Path] = None):
        """
        Args:
            data_dir: 数据存储目录
        """
        self.data_dir = Path(data_dir) if data_dir else Path("./data")
        self.store = SkillStore(self.data_dir)
        
        self.skill_registry: Dict[str, Skill] = {}
        self.appendix_vector_store: List[ErrorAppendixEntry] = []
        self.fix_history: List[FixAttempt] = []
        self._snapshots: Dict[str, List[SkillSnapshot]] = {}
        
        # 评估规则保护
        self.rules_guard = ClassificationRulesGuard(
            self.data_dir / "classification_rules.json"
        )
        
        # 启动时加载
        self._load_all()

    def _load_all(self):
        """从存储加载所有数据"""
        skills = self.store.list_skills()
        for skill in skills:
            self.skill_registry[skill.skill_id] = skill
            print(f"📂 加载技能: {skill.name} (v{skill.version})")

        self.appendix_vector_store = self.store.load_appendix()
        if self.appendix_vector_store:
            print(f"📂 加载附录: {len(self.appendix_vector_store)} 条记录")

        self.fix_history = self.store.load_fix_history()
        if self.fix_history:
            print(f"📂 加载修复历史: {len(self.fix_history)} 条记录")

        # 加载快照
        for skill_id in self.skill_registry.keys():
            snapshots = self.store.load_snapshots(skill_id)
            if snapshots:
                self._snapshots[skill_id] = snapshots
                print(f"📂 加载快照: {skill_id} ({len(snapshots)} 个)")

    # ========== 阶段1: 生成 ==========

    def generate_skill_draft(self, llm_output: Dict[str, Any]) -> Optional[Skill]:
        """
        生成技能草案
        
        Args:
            llm_output: 包含 name, fixed_core_rules, steps 的字典
        
        Returns:
            生成的技能对象
        """
        try:
            skill = Skill(
                skill_id=str(uuid.uuid4())[:8],
                name=llm_output["name"],
                version="v0.1",
                fixed_core_rules=llm_output["fixed_core_rules"],
                steps=llm_output.get("steps", []),
            )
            self.skill_registry[skill.skill_id] = skill
            self.store.save_skill(skill)
            print(f"✅ 技能草案 [{skill.name}] 生成成功")
            return skill
        except KeyError as e:
            print(f"❌ 技能生成失败: LLM输出缺失关键字段 {e}")
            return None

    # ========== 阶段2: 校验 ==========

    def validate_core_rules(self, skill: Skill) -> bool:
        """
        符号验证器校验（独立于 LLM 的确定性代码）
        
        Args:
            skill: 要校验的技能
        
        Returns:
            校验是否通过
        """
        rules = skill.fixed_core_rules

        # 通用校验
        if rules.get("max_retries", 0) < 0:
            print("🚫 符号验证拦截: max_retries 不能为负数")
            return False

        if rules.get("timeout", 0) < 0:
            print("🚫 符号验证拦截: timeout 不能为负数")
            return False

        if rules.get("budget_limit", float("inf")) < 0:
            print("🚫 符号验证拦截: 预算限制不能为负数")
            return False

        print("🛡️ 核心规则校验通过")
        return True

    # ========== 阶段3: 归类 ==========

    def classify_failure(self, error_signal: Dict[str, Any]) -> FailureType:
        """
        失败自动归类 — 使用受保护的规则
        
        Args:
            error_signal: 包含 code 和 message 的错误信号
        
        Returns:
            分类的失败类型
        """
        return self.rules_guard.classify(error_signal)

    # ========== 快照 & 回滚 ==========

    def _take_snapshot(self, skill: Skill) -> SkillSnapshot:
        """修复前对技能状态做深拷贝快照"""
        snap = SkillSnapshot(
            snapshot_id=str(uuid.uuid4())[:8],
            skill_id=skill.skill_id,
            skill_state=copy.deepcopy(skill.to_dict()),
            error_count_at_snapshot=skill.error_count,
        )
        
        if skill.skill_id not in self._snapshots:
            self._snapshots[skill.skill_id] = []
        
        self._snapshots[skill.skill_id].append(snap)
        
        # 只保留最近 MAX_SNAPSHOTS_PER_SKILL 个快照
        if len(self._snapshots[skill.skill_id]) > self.MAX_SNAPSHOTS_PER_SKILL:
            self._snapshots[skill.skill_id] = self._snapshots[skill.skill_id][-self.MAX_SNAPSHOTS_PER_SKILL:]
        
        self.store.save_snapshots(skill.skill_id, self._snapshots[skill.skill_id])
        print(f"📸 快照已保存: {snap.snapshot_id} (错误数={snap.error_count_at_snapshot})")
        return snap

    def _rollback(self, skill: Skill, snapshot: SkillSnapshot) -> Skill:
        """回滚技能到指定快照状态"""
        restored = Skill.from_dict(snapshot.skill_state)
        self.skill_registry[skill.skill_id] = restored
        self.store.save_skill(restored)
        print(f"⏪ 已回滚技能 [{skill.name}] 到快照 {snapshot.snapshot_id}")
        print(f"   错误数: {skill.error_count} → {snapshot.error_count_at_snapshot}")
        return restored

    def _detect_regression(self, skill: Skill, snapshot: SkillSnapshot) -> bool:
        """检测是否发生回归：修复后错误数显著增加"""
        before = snapshot.error_count_at_snapshot
        after = skill.error_count

        # 冷启动保护
        if before < self.MIN_ERRORS_FOR_REGRESSION:
            return False

        if after > before * self.REGRESSION_MULTIPLIER:
            print(f"🚨 回归检测: 错误数 {before} → {after} (>{self.REGRESSION_MULTIPLIER}x)")
            return True
        return False

    # ========== 执行 & 错误计数 ==========

    def execute_and_count_errors(self, skill: Skill, results: List[Dict[str, Any]]) -> int:
        """
        执行后统计错误数，自动更新 skill.error_count
        
        Args:
            skill: 目标技能
            results: 执行结果列表，每项包含 name, passed, error, severity
        
        Returns:
            错误总数
        """
        errors = [r for r in results if not r.get("passed", True)]
        warnings = [r for r in results if r.get("severity") == "warning" and not r.get("passed", True)]
        criticals = [r for r in results if r.get("severity") == "critical" and not r.get("passed", True)]

        # critical 算 2 分，error 算 1 分，warning 算 0.5 分
        error_count = len(criticals) * 2 + (len(errors) - len(criticals)) * 1 + len(warnings) * 0.5
        error_count = int(error_count)

        old_count = skill.error_count
        skill.error_count = error_count

        # 输出统计
        total = len(results)
        passed = total - len(errors)
        print(f"\n📊 执行结果统计 [{skill.name}]:")
        print(f"   总计: {total} | 通过: {passed} | 失败: {len(errors)}")
        if criticals:
            print(f"   🔴 严重: {len(criticals)} — {[r['name'] for r in criticals]}")
        if errors:
            normal_errors = [r for r in errors if r.get('severity', 'error') == 'error']
            if normal_errors:
                print(f"   ❌ 错误: {len(normal_errors)} — {[r['name'] for r in normal_errors]}")
        if warnings:
            print(f"   ⚠️ 警告: {len(warnings)} — {[r['name'] for r in warnings]}")
        print(f"   错误分数: {old_count} → {error_count}")

        self.store.save_skill(skill)
        return error_count

    # ========== 阶段4: 修复 ==========

    def auto_repair_and_update(
        self,
        skill: Skill,
        failure_type: FailureType,
        context: Dict[str, Any],
    ) -> str:
        """
        精准修复 & 动态附录更新
        
        Args:
            skill: 要修复的技能
            failure_type: 失败类型
            context: 失败上下文
        
        Returns:
            修复方案描述
        """
        # 4.0 修复前：拍快照
        snapshot = self._take_snapshot(skill)

        # 4.1 构造修复 Prompt
        system_prompt = (
            "你是一个自动化修复专家。根据以下失败类型和上下文，"
            "生成一段具体的修复补丁描述（1-3句话）。"
            "只输出修复方案，不要解释原因。"
        )
        user_prompt = (
            f"技能名称: {skill.name}\n"
            f"失败类型: {failure_type.value}\n"
            f"触发条件: {context}\n"
            f"当前步骤: {skill.steps}\n"
            f"核心规则: {skill.fixed_core_rules}\n\n"
            "请生成修复方案："
        )

        try:
            patch_strategy = call_llm(system_prompt, user_prompt)
            print(f"🔧 LLM 生成修复方案: {patch_strategy}")
        except LLMError as e:
            fallback = {
                FailureType.RULE_VIOLATION: "回溯符号约束，生成safe_fallback动作序列",
                FailureType.PERCEPTION_ERROR: "生成交互式探测动作以消除感知不确定性",
                FailureType.CONTEXT_HALLUCINATION: "执行环境接地检查，请求澄清或更新实体白名单",
                FailureType.INCOMPLETE_EXECUTION: "读取最近Checkpoint，生成断点续传指令",
            }
            patch_strategy = fallback[failure_type]
            print(f"⚠️ LLM 调用失败，降级为模板: {patch_strategy}")

        # 4.2 写入动态错误附录
        new_entry = ErrorAppendixEntry(
            entry_id=str(uuid.uuid4())[:6],
            failure_type=failure_type,
            trigger_condition=str(context),
            fix_patch=patch_strategy,
        )
        skill.dynamic_error_appendix.append(new_entry)
        self.appendix_vector_store.append(new_entry)

        # 只保留最近 MAX_APPENDIX_SIZE 条记录
        if len(self.appendix_vector_store) > self.MAX_APPENDIX_SIZE:
            self.appendix_vector_store = self.appendix_vector_store[-self.MAX_APPENDIX_SIZE:]

        # 4.3 记录修复尝试
        attempt = FixAttempt(
            attempt_id=str(uuid.uuid4())[:8],
            entry_id=new_entry.entry_id,
            skill_id=skill.skill_id,
            failure_type=failure_type.value,
            trigger_condition=str(context),
            fix_patch=patch_strategy,
            outcome=AttemptOutcome.SUCCESS,
            error_before=snapshot.error_count_at_snapshot,
            error_after=skill.error_count,
        )

        # 4.4 回归检测
        if self._detect_regression(skill, snapshot):
            attempt.outcome = AttemptOutcome.REGRESSION
            attempt.notes = f"回归! 错误数 {snapshot.error_count_at_snapshot} → {skill.error_count}，触发回滚"
            self.fix_history.append(attempt)
            self.store.save_fix_history(self.fix_history)

            # 自动回滚
            skill = self._rollback(skill, snapshot)
            attempt.outcome = AttemptOutcome.ROLLBACK
        else:
            self.fix_history.append(attempt)

        self.store.save_skill(skill)
        self.store.save_appendix(self.appendix_vector_store)
        self.store.save_fix_history(self.fix_history)
        print(f"💾 修复经验已写入动态附录 (ID: {new_entry.entry_id})")

        return patch_strategy

    # ========== 阶段5: 晋升 ==========

    def check_promotion_threshold(self, skill: Skill, threshold: int = 5):
        """
        晋升机制：动态经验 -> 固定规则的安全转化
        
        Args:
            skill: 要检查的技能
            threshold: 命中次数阈值
        """
        for entry in skill.dynamic_error_appendix:
            if entry.hit_count >= threshold:
                print(f"🚀 触发晋升提案: 附录 [{entry.entry_id}] 命中 {entry.hit_count} 次")
                print(f"   ➡️ 建议将 '{entry.fix_patch}' 固化为固定核心规则，请人工审核！")

    # ========== 诊断报告 ==========

    def get_report(self, skill_id: Optional[str] = None) -> Dict[str, Any]:
        """
        生成诊断报告
        
        Args:
            skill_id: 可选，指定技能ID
        
        Returns:
            包含统计信息的报告字典
        """
        attempts = self.fix_history
        if skill_id:
            attempts = [a for a in attempts if a.skill_id == skill_id]

        total = len(attempts)
        successes = sum(1 for a in attempts if a.outcome == AttemptOutcome.SUCCESS)
        rollbacks = sum(1 for a in attempts if a.outcome == AttemptOutcome.ROLLBACK)
        regressions = sum(1 for a in attempts if a.outcome == AttemptOutcome.REGRESSION)

        report = {
            "总尝试次数": total,
            "成功": successes,
            "回滚": rollbacks,
            "回归检测": regressions,
            "成功率": f"{successes/total*100:.1f}%" if total > 0 else "N/A",
            "最近5次尝试": [
                {
                    "时间": a.created_at,
                    "技能": a.skill_id,
                    "类型": a.failure_type,
                    "结果": a.outcome.value,
                    "修复方案": a.fix_patch[:50] + "..." if len(a.fix_patch) > 50 else a.fix_patch,
                }
                for a in attempts[-5:]
            ],
        }
        return report
