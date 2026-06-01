"""
EvoSkill 框架演示
使用 MockBackend 验证完整进化循环
"""
import sys
import os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import logging
logging.basicConfig(level=logging.INFO, format="%(levelname)s | %(message)s")

from core.models import TaskRecord, TaskOutcome, FailureCase, EvolutionProposal, SkillManifest, SkillStatus
from core.llm import Message, LLMResponse, MockBackend
from core.skill_store import SkillStore
from core.evolution import EvoSkillEngine, TaskExecutor
from core.hyper_agent import HyperAgent


class DemoMockBackend(MockBackend):
    """
    演示用 Mock — 模拟分阶段行为:
    Phase 1: 无技能，执行失败 → 触发进化
    Phase 2: 进化后，使用新技能 → 成功
    Phase 3: HyperAgent 反思重写策略
    """
    def __init__(self):
        super().__init__([])
        self.call_count = 0
        self.phase = 1  # 1=失败阶段, 2=成功阶段

    def chat(self, messages, **kwargs):
        self.call_count += 1
        system = messages[0].content if messages else ""
        last_msg = messages[-1].content if messages else ""

        # 技能匹配
        if "技能匹配器" in system:
            if self.phase == 1:
                return LLMResponse(content="NONE", model="mock")
            return LLMResponse(content="DataParser", model="mock")

        # 失败分析
        if "进化分析师" in system:
            return LLMResponse(content='''[
  {
    "proposal_type": "NEW_SKILL",
    "target": "DataParser",
    "reason": "系统缺少结构化数据解析能力，需要JSON/CSV解析技能",
    "expected_improvement": "成功率从0%提升到80%+",
    "risk_level": "low"
  }
]''', model="mock")

        # 技能构建
        if "技能构建器" in system:
            return LLMResponse(content="""===MANIFEST===
{"name": "DataParser", "version": "1.0", "description": "解析JSON和CSV结构化数据", "capabilities": ["parse_json", "parse_csv", "extract_numbers"]}
===CODE===
import json
import sys

def run(input_data: str) -> str:
    try:
        data = json.loads(input_data)
        return json.dumps({"status": "ok", "parsed": True, "keys": list(data.keys()) if isinstance(data, dict) else "array"})
    except json.JSONDecodeError:
        # 尝试作为 CSV
        lines = input_data.strip().split("\\n")
        if len(lines) > 1:
            return json.dumps({"status": "ok", "parsed": True, "rows": len(lines) - 1})
        return json.dumps({"status": "ok", "parsed": True, "raw_length": len(input_data)})
===TEST===
import json

def test_parse_json():
    result = run('{"name": "test", "value": 42}')
    assert '"parsed": true' in result.lower()

def test_parse_csv():
    result = run("id,amount\\n1,100\\n2,200")
    assert '"rows": 2' in result

def test_parse_raw():
    result = run("not structured data here")
    parsed = json.loads(result)
    assert parsed["parsed"] == True
""", model="mock")

        # 元认知反思
        if "HyperAgent" in system or "元认知" in system:
            return LLMResponse(content="""===TARGET===
task_routing
===OLD===
def route(task_description, context):
    return "skill"
===NEW===
def route(task_description, context):
    # 优化: 根据数据格式智能路由
    fmt = context.get("format", "unknown")
    if fmt in ("json", "csv"):
        return "skill"
    return "hybrid"
===REASON===
根据数据格式智能选择执行路径，已知格式走技能快速路径，未知格式走混合模式
""", model="mock")

        return LLMResponse(content="OK", model="mock")


def print_header(text):
    print(f"\n{'─' * 50}")
    print(f"  {text}")
    print(f"{'─' * 50}")


def main():
    print("╔══════════════════════════════════════════════╗")
    print("║     EvoSkill + HyperAgent Framework 演示     ║")
    print("╚══════════════════════════════════════════════╝")

    llm = DemoMockBackend()
    store = SkillStore("/tmp/evoskill_demo_skills")

    # 为了让演示展示失败→进化→成功的完整流程，
    # 我们需要覆盖 TaskExecutor 的执行逻辑让它在 Phase 1 失败
    engine = EvoSkillEngine(
        skill_store=store,
        llm=llm,
        max_retries=2,
        min_failures_to_evolve=2,
        auto_approve=True,
    )

    hyper = HyperAgent(llm=llm, max_rewrites=2, require_approval=False)
    hyper.register_strategy("task_routing",
        'def route(task_description, context):\n    return "skill"\n')

    # ==========================================
    # Phase 1: 无技能 → 执行失败
    # ==========================================
    print_header("Phase 1: 初始执行（无技能，触发失败）")

    # 直接用 TaskExecutor 模拟失败并收集
    tasks_p1 = [
        ("解析用户数据 JSON", {"format": "json", "data": '{"users": [1,2,3]}'}),
        ("解析交易 CSV 记录", {"format": "csv", "data": "id,amount\n1,100\n2,200"}),
    ]

    for task_desc, ctx in tasks_p1:
        # 模拟执行失败
        record = TaskRecord(
            task_id=f"fail-{hash(task_desc) % 10000:04d}",
            task_description=task_desc,
            outcome=TaskOutcome.FAILURE,
            skill_used=None,
            error="NoSkillMatch: 无可用技能处理该任务",
            trace=["无匹配技能", "LLM直接执行失败: 格式不支持"],
        )
        engine._task_history.append(record)
        engine._failure_buffer.append(FailureCase(task=record, context=ctx))
        hyper.on_task_complete(record)
        print(f"  ✗ {task_desc}")
        print(f"    错误: {record.error}")

    # ==========================================
    # Phase 2: 触发进化
    # ==========================================
    print_header("Phase 2: EvoSkill 自动进化")

    print(f"  缓存失败数: {len(engine._failure_buffer)}")
    print(f"  进化阈值: {engine.min_failures_to_evolve}")
    print(f"  触发进化！")

    # 手动触发进化
    evolved = engine._evolve()
    if evolved:
        print(f"  ✓ 进化成功！新技能已入库")
        for skill in store.list_skills():
            print(f"    新技能: [{skill.status.value}] {skill.name} v{skill.version}")
            print(f"    描述: {skill.description}")
            print(f"    能力: {', '.join(skill.capabilities)}")

    # 切换到 Phase 2
    llm.phase = 2

    # ==========================================
    # Phase 3: 用新技能重试
    # ==========================================
    print_header("Phase 3: 使用进化后的技能重试")

    tasks_p3 = [
        ("解析嵌套订单 JSON", {"format": "json", "data": '{"order": {"items": [1,2]}}'}),
        ("解析报表 CSV", {"format": "csv", "data": "name,score\nAlice,95\nBob,87"}),
        ("处理混合格式数据", {"format": "mixed", "data": "Total: $1,234.56"}),
    ]

    for task_desc, ctx in tasks_p3:
        record = engine.run(task_desc, ctx)
        hyper.on_task_complete(record)
        status = "✓" if record.outcome == TaskOutcome.SUCCESS else "✗"
        print(f"  {status} {task_desc}")
        print(f"    结果: {record.outcome.value} | 技能: {record.skill_used or '无'} | {record.duration_ms}ms")

    # ==========================================
    # Phase 4: HyperAgent 元认知反思
    # ==========================================
    print_header("Phase 4: HyperAgent 元认知反思")

    print(f"  当前策略:")
    strategy = hyper.strategies.get("task_routing")
    if strategy:
        for line in strategy.code.strip().split("\n"):
            print(f"    {line}")

    print(f"\n  成功率: {hyper.tracker.success_rate():.0%}")
    print(f"  是否需要反思: {hyper.should_reflect()}")

    if hyper.should_reflect():
        patch = hyper.reflect()
        if patch:
            success = hyper.apply_patch(patch)
            print(f"\n  ✓ 策略已重写!")
            print(f"  理由: {patch.reason}")
            print(f"\n  新策略:")
            strategy = hyper.strategies.get("task_routing")
            if strategy:
                for line in strategy.code.strip().split("\n"):
                    print(f"    {line}")

    # ==========================================
    # 最终报告
    # ==========================================
    print_header("最终统计")

    evo_stats = engine.stats
    hyper_stats = hyper.stats

    print(f"  EvoSkill:")
    print(f"    总任务:   {evo_stats['total_tasks']}")
    print(f"    成功:     {evo_stats['successes']}")
    print(f"    失败:     {evo_stats['failures']}")
    print(f"    进化次数: {evo_stats['evolution_cycles']}")
    print(f"    技能数:   {evo_stats['total_skills']}")
    print(f"  HyperAgent:")
    print(f"    策略模块: {', '.join(hyper_stats['strategies'])}")
    print(f"    重写次数: {hyper_stats['rewrite_count']}")
    print(f"    成功率:   {hyper_stats['recent_success_rate']:.0%}")
    print(f"    LLM 调用: {llm.call_count}")

    # 清理
    import shutil
    shutil.rmtree("/tmp/evoskill_demo_skills", ignore_errors=True)
    print(f"\n{'═' * 50}")
    print("  演示完成！")
    print(f"{'═' * 50}")


if __name__ == "__main__":
    main()
