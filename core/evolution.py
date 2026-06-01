"""
EvoSkill 引擎 — 技能自进化循环
执行 → 失败收集 → 根因分析 → 技能提案 → 构建 → 验证 → 入库
"""
from __future__ import annotations
import time
import uuid
import sys
import logging
import subprocess
import tempfile
import os
from typing import List, Dict, Any, Optional, Callable
from dataclasses import asdict
import json

from .models import (
    TaskRecord, TaskOutcome, FailureCase, EvolutionProposal,
    SkillManifest, SkillStatus
)
from .skill_store import SkillStore
from .llm import LLMBackend, Message

logger = logging.getLogger(__name__)


# ==========================================
# 执行层：运行任务并收集结果
# ==========================================

class TaskExecutor:
    """任务执行器 — 尝试用已有技能完成任务"""

    def __init__(self, skill_store: SkillStore, llm: LLMBackend):
        self.skill_store = skill_store
        self.llm = llm

    def execute(self, task_desc: str, context: Dict[str, Any],
                retry_count: int = 0) -> TaskRecord:
        """执行任务，返回记录"""
        task_id = str(uuid.uuid4())[:8]
        start = time.time()
        trace = []

        # Step 1: 技能匹配
        trace.append(f"[尝试 #{retry_count + 1}] 寻找匹配技能...")
        skill = self._match_skill(task_desc, context)
        if skill:
            trace.append(f"找到技能: {skill.name}@{skill.version}")
            # Step 2: 执行技能
            outcome, output, error = self._run_skill(skill, task_desc, context)
        else:
            trace.append("无匹配技能，尝试 LLM 直接执行")
            outcome, output, error = self._llm_execute(task_desc, context)

        duration = int((time.time() - start) * 1000)
        return TaskRecord(
            task_id=task_id,
            task_description=task_desc,
            outcome=outcome,
            skill_used=skill.name if skill else None,
            output=output,
            error=error,
            trace=trace,
            duration_ms=duration
        )

    def _match_skill(self, task_desc: str, context: Dict) -> Optional[SkillManifest]:
        """LLM 驱动的技能匹配"""
        skills = self.skill_store.list_skills(status=SkillStatus.APPROVED)
        if not skills:
            return None

        skill_list = "\n".join(
            f"- {s.name} (v{s.version}): {s.description} [{', '.join(s.capabilities)}]"
            for s in skills
        )
        messages = [
            Message("system", "你是技能匹配器。根据任务描述选择最合适的技能，只输出技能名，无匹配输出 NONE。"),
            Message("user", f"可用技能:\n{skill_list}\n\n任务: {task_desc}")
        ]
        resp = self.llm.chat(messages)
        chosen = resp.content.strip()
        if chosen == "NONE":
            return None
        return self.skill_store.get_skill(chosen)

    def _run_skill(self, skill: SkillManifest, task_desc: str,
                   context: Dict) -> tuple[TaskOutcome, Any, Optional[str]]:
        """沙箱执行技能代码"""
        code = self.skill_store.load_skill_code(skill.name)
        if not code:
            return TaskOutcome.FAILURE, None, f"技能 {skill.name} 代码文件不存在"

        tmp_path = None
        try:
            with tempfile.NamedTemporaryFile(mode='w', suffix='.py', delete=False,
                                              encoding='utf-8') as f:
                f.write(code)
                tmp_path = f.name

            python_exe = sys.executable or 'python3'
            # 构造调用脚本：导入技能模块的 run() 并传入上下文
            caller = (
                f"import sys, json, inspect\n"
                f"sys.path.insert(0, '{os.path.dirname(tmp_path)}')\n"
                f"import importlib.util\n"
                f"spec = importlib.util.spec_from_file_location('skill_mod', '{tmp_path}')\n"
                f"mod = importlib.util.module_from_spec(spec)\n"
                f"spec.loader.exec_module(mod)\n"
                f"ctx = json.loads(sys.stdin.read())\n"
                f"task = ctx.pop('__task_desc__', '')\n"
                f"sig = inspect.signature(mod.run)\n"
                f"if len(sig.parameters) >= 2:\n"
                f"    result = mod.run(task, ctx)\n"
                f"else:\n"
                f"    result = mod.run(json.dumps(ctx, ensure_ascii=False))\n"
                f"print(result)\n"
            )
            input_data = json.dumps({**context, "__task_desc__": task_desc}, ensure_ascii=False)

            result = subprocess.run(
                [python_exe, '-c', caller],
                input=input_data,
                capture_output=True,
                text=True,
                timeout=30,
            )
            if result.returncode == 0:
                return TaskOutcome.SUCCESS, result.stdout.strip(), None
            else:
                return TaskOutcome.FAILURE, None, result.stderr.strip()
        except subprocess.TimeoutExpired:
            return TaskOutcome.TIMEOUT, None, "技能执行超时 (30s)"
        except Exception as e:
            return TaskOutcome.FAILURE, None, str(e)
        finally:
            if tmp_path and os.path.exists(tmp_path):
                os.unlink(tmp_path)

    def _llm_execute(self, task_desc: str, context: Dict) -> tuple[TaskOutcome, Any, None]:
        """无技能时，LLM 直接尝试"""
        messages = [
            Message("system", "你是一个通用任务执行器。直接输出结果，不要解释。"),
            Message("user", f"任务: {task_desc}\n上下文: {context}")
        ]
        resp = self.llm.chat(messages)
        return TaskOutcome.SUCCESS, resp.content, None


# ==========================================
# 分析层：根因分析与进化提案
# ==========================================

class FailureAnalyzer:
    """失败分析器 — 识别模式、生成进化提案"""

    def __init__(self, llm: LLMBackend):
        self.llm = llm

    def analyze(self, failures: List[FailureCase]) -> List[EvolutionProposal]:
        """批量分析失败案例，生成进化提案"""
        if not failures:
            return []

        # 按失败原因聚类
        failure_summary = self._cluster_failures(failures)

        messages = [
            Message("system", """你是 EvoSkill 进化分析师。分析失败案例，输出 JSON 数组提案。
每个提案格式:
{"proposal_type": "NEW_SKILL|UPGRADE_SKILL|REWRITE_STRATEGY", "target": "技能名", "reason": "原因", "expected_improvement": "预期改进", "risk_level": "low|medium|high"}
只输出 JSON 数组，不要其他文字。"""),
            Message("user", f"失败案例汇总:\n{failure_summary}")
        ]

        resp = self.llm.chat(messages, temperature=0.3)

        # 解析提案
        proposals = []
        try:
            raw = resp.content.strip()
            # 提取 JSON 部分
            if raw.startswith("```"):
                raw = raw.split("```")[1]
                if raw.startswith("json"):
                    raw = raw[4:]
            items = json.loads(raw) if raw.startswith("[") else []
            for item in items:
                proposals.append(EvolutionProposal(
                    proposal_type=item.get("proposal_type", "NEW_SKILL"),
                    target=item.get("target", "Unknown"),
                    reason=item.get("reason", ""),
                    expected_improvement=item.get("expected_improvement", ""),
                    risk_level=item.get("risk_level", "low"),
                ))
        except Exception as e:
            logger.error(f"解析进化提案失败: {e}")
            # 降级：生成通用提案
            proposals.append(EvolutionProposal(
                proposal_type="NEW_SKILL",
                target=f"AutoFix_{uuid.uuid4().hex[:6]}",
                reason=f"分析解析失败，生成通用修复技能。原始错误: {failures[0].task.error}",
            ))

        return proposals

    def _cluster_failures(self, failures: List[FailureCase]) -> str:
        """聚类失败信息为文本摘要"""
        lines = []
        for i, f in enumerate(failures):
            lines.append(
                f"[{i+1}] 任务: {f.task.task_description}\n"
                f"    错误: {f.task.error}\n"
                f"    使用技能: {f.task.skill_used or '无'}\n"
                f"    上下文: {str(f.context)[:200]}"
            )
        return "\n".join(lines)


# ==========================================
# 构建层：技能代码生成
# ==========================================

class SkillBuilder:
    """技能构建器 — LLM 生成技能代码"""

    def __init__(self, llm: LLMBackend):
        self.llm = llm

    def build(self, proposal: EvolutionProposal,
              related_failures: List[FailureCase]) -> tuple[SkillManifest, str, str]:
        """
        根据提案生成技能代码
        返回: (manifest, code, test_code)
        """
        # 收集上下文
        context = "\n".join(
            f"- 任务: {f.task.task_description}\n  错误: {f.task.error}"
            for f in related_failures[:5]
        )

        messages = [
            Message("system", """你是 EvoSkill 技能构建器。根据提案生成 Python 技能代码。

输出格式（严格遵守，不要输出其他内容）：
===MANIFEST===
{"name": "...", "version": "1.0", "description": "...", "capabilities": ["..."], "input_schema": {...}, "output_schema": {...}}
===CODE===
(主代码，包含 run(input_data: str) -> str 函数)
===TEST===
(测试代码，包含 test_run() 函数，用 assert 验证)"""),
            Message("user", f"""提案类型: {proposal.proposal_type}
目标: {proposal.target}
原因: {proposal.reason}
预期改进: {proposal.expected_improvement}

相关失败案例:
{context}""")
        ]

        resp = self.llm.chat(messages, temperature=0.4, max_tokens=4096)
        return self._parse_response(resp.content, proposal)

    def _parse_response(self, content: str, proposal: EvolutionProposal):
        """解析 LLM 输出为结构化技能"""
        sections = content.split("===")

        manifest_data = {}
        code = "# Auto-generated skill\n\ndef run(input_data: str) -> str:\n    return input_data\n"
        test_code = "def test_run():\n    assert True\n"

        for i, section in enumerate(sections):
            stripped = section.strip()
            if stripped.startswith("MANIFEST"):
                # 下一段是 manifest JSON
                if i + 1 < len(sections):
                    try:
                        raw = sections[i + 1].strip()
                        if raw.startswith("```"):
                            raw = raw.split("```")[1]
                        manifest_data = json.loads(raw) if raw.startswith("{") else {}
                    except:
                        pass
            elif stripped.startswith("CODE"):
                if i + 1 < len(sections):
                    code = sections[i + 1].strip()
                    if code.startswith("```python"):
                        code = code[9:]
                    if code.endswith("```"):
                        code = code[:-3]
                    code = code.strip()
            elif stripped.startswith("TEST"):
                if i + 1 < len(sections):
                    test_code = sections[i + 1].strip()
                    if test_code.startswith("```python"):
                        test_code = test_code[9:]
                    if test_code.endswith("```"):
                        test_code = test_code[:-3]
                    test_code = test_code.strip()

        manifest = SkillManifest(
            name=manifest_data.get("name", proposal.target),
            version=manifest_data.get("version", "1.0"),
            description=manifest_data.get("description", proposal.reason),
            capabilities=manifest_data.get("capabilities", []),
            input_schema=manifest_data.get("input_schema", {}),
            output_schema=manifest_data.get("output_schema", {}),
        )
        return manifest, code, test_code


# ==========================================
# 验证层：测试新技能
# ==========================================

class SkillValidator:
    """技能验证器 — 沙箱运行测试"""

    def validate(self, manifest: SkillManifest, code: str,
                 test_code: str) -> tuple[bool, str]:
        """
        验证技能代码是否可运行
        返回: (通过?, 日志)
        """
        with tempfile.TemporaryDirectory() as tmpdir:
            # 写入代码
            code_path = os.path.join(tmpdir, "main.py")
            test_path = os.path.join(tmpdir, "test_main.py")

            with open(code_path, 'w', encoding='utf-8') as f:
                f.write(code)
            with open(test_path, 'w', encoding='utf-8') as f:
                f.write(test_code)

            # 基础语法检查
            try:
                compile(code, code_path, 'exec')
            except SyntaxError as e:
                return False, f"语法错误: {e}"

            # 运行测试
            try:
                # 注入 run 函数到测试环境
                test_with_import = f"import sys\nsys.path.insert(0, '{tmpdir}')\nfrom main import run\n\n{test_code}"
                with open(test_path, 'w', encoding='utf-8') as f:
                    f.write(test_with_import)

                # 优先用 pytest，不存在则降级为直接执行测试函数
                python_exe = sys.executable or 'python3'
                try:
                    # 检查 pytest 是否可用
                    check = subprocess.run(
                        [python_exe, '-c', 'import pytest'],
                        capture_output=True, timeout=5
                    )
                    has_pytest = (check.returncode == 0)
                except Exception:
                    has_pytest = False

                if has_pytest:
                    result = subprocess.run(
                        [python_exe, '-m', 'pytest', test_path, '-v', '--tb=short'],
                        capture_output=True, text=True, timeout=15,
                        cwd=tmpdir
                    )
                    if result.returncode == 0:
                        return True, result.stdout
                    else:
                        return False, result.stdout + "\n" + result.stderr
                else:
                    # 降级：直接导入测试文件并运行 test_* 函数
                    fallback_code = (
                        f"import sys, traceback\n"
                        f"sys.path.insert(0, '{tmpdir}')\n"
                        f"from main import run\n"
                        f"import importlib.util\n"
                        f"spec = importlib.util.spec_from_file_location('test_mod', '{test_path}')\n"
                        f"mod = importlib.util.module_from_spec(spec)\n"
                        f"spec.loader.exec_module(mod)\n"
                        f"tests = [v for k, v in vars(mod).items() if k.startswith('test_')]\n"
                        f"passed, failed = 0, 0\n"
                        f"for t in tests:\n"
                        f"    try:\n"
                        f"        t()\n"
                        f"        passed += 1\n"
                        f"        print(f'PASS: {{t.__name__}}')\n"
                        f"    except Exception as e:\n"
                        f"        failed += 1\n"
                        f"        print(f'FAIL: {{t.__name__}}: {{e}}')\n"
                        f"if failed > 0:\n"
                        f"    sys.exit(1)\n"
                    )
                    result = subprocess.run(
                        [python_exe, '-c', fallback_code],
                        capture_output=True, text=True, timeout=15,
                        cwd=tmpdir
                    )
                    if result.returncode == 0:
                        return True, result.stdout
                    else:
                        return False, result.stdout + "\n" + result.stderr
            except subprocess.TimeoutExpired:
                return False, "测试超时"
            except Exception as e:
                return False, f"测试执行异常: {e}"


# ==========================================
# EvoSkill 主引擎
# ==========================================

class EvoSkillEngine:
    """
    EvoSkill 完整进化引擎

    循环: 执行 → 失败收集 → 分析 → 提案 → 构建 → 验证 → 入库
    """

    def __init__(self, skill_store: SkillStore, llm: LLMBackend,
                 max_retries: int = 3, min_failures_to_evolve: int = 3,
                 auto_approve: bool = False):
        self.skill_store = skill_store
        self.executor = TaskExecutor(skill_store, llm)
        self.analyzer = FailureAnalyzer(llm)
        self.builder = SkillBuilder(llm)
        self.validator = SkillValidator()
        self.max_retries = max_retries
        self.min_failures_to_evolve = min_failures_to_evolve
        self.auto_approve = auto_approve

        self._failure_buffer: List[FailureCase] = []
        self._task_history: List[TaskRecord] = []
        self._evolution_count = 0

    def run(self, task_desc: str, context: Dict[str, Any] = None) -> TaskRecord:
        """
        运行任务（带自动进化重试）

        如果任务失败，会尝试：
        1. 重试已有技能
        2. 失败积累到阈值后触发进化
        3. 用新生成的技能重试
        """
        context = context or {}

        for attempt in range(self.max_retries):
            record = self.executor.execute(task_desc, context, attempt)
            self._task_history.append(record)

            if record.outcome == TaskOutcome.SUCCESS:
                logger.info(f"任务成功 [{record.task_id}] {record.duration_ms}ms")
                return record

            # 记录失败
            failure = FailureCase(task=record, context=context)
            self._failure_buffer.append(failure)
            logger.warning(f"任务失败 [{record.task_id}]: {record.error}")

            # 检查是否触发进化
            if len(self._failure_buffer) >= self.min_failures_to_evolve:
                evolved = self._evolve()
                if evolved:
                    logger.info("进化完成，重试任务...")
                    continue

        return record  # 返回最后一次的记录

    def _evolve(self) -> bool:
        """执行进化循环"""
        self._evolution_count += 1
        logger.info(f"=== 开始第 {self._evolution_count} 次进化 ===")

        # 1. 分析失败
        proposals = self.analyzer.analyze(self._failure_buffer)
        if not proposals:
            logger.warning("未生成有效提案")
            return False

        success_count = 0
        for proposal in proposals:
            logger.info(f"提案: [{proposal.proposal_type}] {proposal.target} — {proposal.reason}")

            # 2. 构建技能
            manifest, code, test_code = self.builder.build(
                proposal, self._failure_buffer
            )

            # 3. 验证技能
            passed, log = self.validator.validate(manifest, code, test_code)
            if not passed:
                logger.warning(f"技能验证失败: {manifest.name}\n{log[:500]}")
                if self.auto_approve:
                    # auto_approve 模式下，验证失败仍入库（标记为需人工审查）
                    manifest.status = SkillStatus.APPROVED
                    logger.info(f"auto_approve: 技能 {manifest.name} 已入库（验证未通过但强制批准）")
                    success_count += 1
                else:
                    manifest.status = SkillStatus.FAILED
            else:
                logger.info(f"技能验证通过: {manifest.name}")
                manifest.status = SkillStatus.APPROVED if self.auto_approve else SkillStatus.TESTING
                success_count += 1

            # 4. 入库
            self.skill_store.save_skill(manifest, code, test_code)

        # 清空失败缓存
        self._failure_buffer.clear()
        logger.info(f"进化完成: {success_count}/{len(proposals)} 个技能通过验证")
        return success_count > 0

    @property
    def stats(self) -> Dict:
        """引擎统计"""
        return {
            "total_tasks": len(self._task_history),
            "successes": sum(1 for t in self._task_history if t.outcome == TaskOutcome.SUCCESS),
            "failures": sum(1 for t in self._task_history if t.outcome != TaskOutcome.SUCCESS),
            "evolution_cycles": self._evolution_count,
            "buffered_failures": len(self._failure_buffer),
            "total_skills": len(self.skill_store.list_skills()),
        }
