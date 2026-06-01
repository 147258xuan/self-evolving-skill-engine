# EvoSkill Framework

**技能自进化 + 元认知自我修改的 Agent 框架**

基于两篇前沿论文的核心思想：
- **EvoSkill**: Agent 执行 → 失败收集 → 根因分析 → 技能构建 → 验证 → 入库
- **HyperAgents (Darwin Godel Machine)**: 元认知监控 → 瓶颈识别 → 策略代码重写 → 回归保护

## 架构

```
┌─────────────────────────────────────────┐
│              Orchestrator               │
│  ┌───────────────┐  ┌────────────────┐  │
│  │  EvoSkill     │  │  HyperAgent    │  │
│  │  Engine       │  │  (元认知)       │  │
│  │               │  │                │  │
│  │ ┌───────────┐ │  │ ┌────────────┐ │  │
│  │ │ Executor  │ │  │ │ Performance│ │  │
│  │ │ Analyzer  │ │  │ │ Tracker    │ │  │
│  │ │ Builder   │ │  │ │ Rewriter   │ │  │
│  │ │ Validator │ │  │ │ Safety     │ │  │
│  │ └───────────┘ │  │ └────────────┘ │  │
│  └───────┬───────┘  └───────┬────────┘  │
│          │                  │           │
│  ┌───────▼──────────────────▼────────┐  │
│  │         Skill Store (文件系统)      │  │
│  └───────────────────────────────────┘  │
│  ┌───────────────────────────────────┐  │
│  │         LLM Backend (抽象层)       │  │
│  │  OpenAI | DeepSeek | vLLM | Mock  │  │
│  └───────────────────────────────────┘  │
└─────────────────────────────────────────┘
```

## 快速开始

```bash
# 运行演示
python demo.py

# 使用配置文件
cp config/config.example.json config.json
# 编辑 config.json 填入 API Key
python -c "from core.orchestrator import Agent; from config.settings import FrameworkConfig; agent = Agent(FrameworkConfig.from_file('config.json')); print(agent.run('解析这个JSON', {'data': '{}'}).outcome)"
```

## 核心概念

### EvoSkill 进化循环

```
任务 → 执行(有技能?) → 成功 → 返回
         │
         └→ 失败 → 收集到 buffer
                      │
                      └→ buffer >= 阈值 → LLM分析根因
                                              │
                                              └→ 生成提案 → LLM构建代码
                                                              │
                                                              └→ 沙箱验证 → 入库 → 重试
```

### HyperAgent 自我修改

```
任务完成 → 性能追踪 → 检测瓶颈?
                          │
                          └→ 是 → LLM分析策略 → 生成补丁
                                                    │
                                                    └→ 安全检查 → 应用 → 监控回归
                                                                           │
                                                                           └→ 回归 → 自动回滚
```

## 项目结构

```
evoskill-framework/
├── config/
│   └── settings.py        # 配置管理
├── core/
│   ├── models.py          # 数据结构
│   ├── llm.py             # LLM 抽象层
│   ├── skill_store.py     # 技能仓库
│   ├── evolution.py       # EvoSkill 引擎
│   ├── hyper_agent.py     # HyperAgent 元认知
│   └── orchestrator.py    # 顶层编排
├── demo.py                # 演示脚本
└── README.md
```

## 扩展

- 接入真实 LLM: 修改 `config.json` 中的 `llm` 配置
- 添加新策略: `agent.hyper.register_strategy("name", code)`
- 批量任务: 循环调用 `agent.run()`
- 异步支持: 所有 LLM 调用已有 `achat()` 异步接口
