# MuseGent CLI 设计文档

> 参考 opencode TUI 设计，打造产品级交互体验

---

## 当前实现状态（2026-04-12）

- 已实现命令：`musegent`、`musegent repl`、`musegent add`、`musegent list`、`musegent list --today`、`musegent recall`、`musegent stats`、`musegent connect`、`musegent config`、`musegent healthcheck`。
- REPL 已接入本地 `RecordStore`，自然语言输入和 `/add` 都会直接写入 SQLite。
- `/recall` 单命令模式已实现（commit `d0eec53`），支持 `musegent recall <query> [--limit] [--json]`。
- 当前文档中的 `get / delete / undo / redo` 仍属于设计目标，不应视为已完成能力。
- 命令入口已统一到 `musegent/cli/` 包，`python -m musegent` 与安装后的 `musegent` 行为保持一致。
- Phase 2 的 `/config` / `/connect` 已不只是配置入口：当前 CLI / REPL 已可直接调用 Anthropic / OpenAI / Qwen / MiniMax / GLM / Local，并在 `add` 时完成 `summary / why_saved / context / topics / actions` 的 5 步结构化捕获。
- `/healthcheck` 已可用于检查主模型和备用模型的就绪状态与基础连通性。
- 备用模型定义为用户设置的第二模型，可来自任意厂商或本地部署，用于主模型异常时自动回退。
- Gateway IntentClassifier 已实现（commit `788c113`），支持 `capture_record / recall_query / search_existing / unsupported_command` 意图分类。

---

## 一、设计理念

### 1.1 核心目标

```
MVP 阶段：CLI 是唯一的产品入口，必须做到：
1. 快速验证 AI 能力（Prompt 效果）
2. 完整的 capture_record 闭环体验
3. 简洁优雅的交互界面
```

### 1.2 设计参考

参考 opencode 的设计原则：
- **TUI 优先**：终端界面为主，简洁高效
- **命令模式**：以 `/` 开头的命令系统
- **模糊交互**：支持 Tab 补全、上下箭头历史
- **即时反馈**：每个操作都有清晰的状态提示

---

## 二、交互模式

### 2.1 两种运行模式

| 模式 | 命令 | 适用场景 |
|------|------|----------|
| REPL 交互模式 | `musegent`（无参数） | 日常使用，沉浸式体验 |
| 单命令模式 | `musegent add "..."` | 脚本化、自动化 |
| 安静模式 | `musegent add "..." --json` | 无交互，直接返回 JSON |

### 2.2 REPL 交互设计

```bash
$ musegent

         ╔═══════════════════════════════╗
         ║      M u s e G e n t        ║
         ╚═══════════════════════════════╝

              ┌───────────────────┐
              │   ╭─╮  ◉    ◉   │    你的灵光碎片大脑
              │   ╰─╯    ω     │
              │     ╲  ___  ╱   │
              │      ╰─────╯    │
              └───────────────────┘

    ─────────────────────────────────────────────────
    CLI v1.0.0  ·  /help for commands  ·  API: ●
    ─────────────────────────────────────────────────

🎯 MuseGent > _
```

**主界面元素**：
- 标题栏：MUSEGENT 艺术字
- 猫头鹰：原创 ASCII Art（◉ 眼睛、ω 嘴巴、羽角 ╭─╮）
- 副标题：`你的灵光碎片大脑`
- 状态栏：版本 + 命令提示 + API 状态
- 提示符：`🎯 MuseGent >`
- 光标闪烁等待输入

**设计风格**：
- 原创猫头鹰形象：简洁线条勾勒呆萌神态
- TUI 框线风格简洁现代
- 整体风格：专业 + 呆萌 + 智慧感

---

## 三、命令系统

### 3.1 命令列表

| 命令 | 说明 | 示例 |
|------|------|------|
| `/add [text]` | 添加一条记录 | `/add 今天研究了一个很棒的 agent skill` |
| `/recall [query]` | 回温查询 | `/recall agent skill` |
| `/list` | 列出记录 | `/list --today` |
| `/stats` | 统计信息 | `/stats` |
| `/edit [id]` | 编辑记录 | `/edit abc123` |
| `/delete [id]` | 删除记录 | `/delete abc123` |
| `/config` | 配置管理 | `/config` |
| `/connect` | 连接 LLM | `/connect` |
| `/undo` | 撤销 | `/undo` |
| `/redo` | 重做 | `/redo` |
| `/help` | 帮助 | `/help` |
| `/exit` | 退出 | `/exit` |

### 3.2 快捷键

| 快捷键 | 功能 |
|--------|------|
| `↑` / `↓` | 浏览历史命令 |
| `Tab` | 补全命令 |
| `Ctrl+C` | 取消当前输入 |
| `Ctrl+L` | 清屏 |
| `Ctrl+D` | 退出（等同 `/exit`） |
| `Esc` | 退出当前模式 |

### 3.3 自然语言输入（无需命令）

```bash
🎯 MuseGent > 刚看到一个很棒的 agent skill 设计，用 task graph 做 planning
         > https://example.com/agent-skill

✅ 已记录 (ID: abc123)

💡 为什么记：学习新技术方案，可能用于当前项目参考
🔗 语境：你可能是在研究 Agent 架构，需要 planning 能力参考
📎 关联：agent skill / task graph / planning
🎯 下一步：研究 task graph 实现 / 评估用于当前项目可能性

🎯 MuseGent >
```

**判断逻辑**：
- 以 `/` 开头 → 命令模式
- 包含 URL → 自动提取 link
- 其他文字 → 当作 capture_record 处理

---

## 四、功能详解

### 4.1 /add — 添加记录

**交互流程**：

```bash
# 方式1：单行输入
🎯 MuseGent > /add 刚看到一个很棒的 agent skill 设计

✅ 已记录 (ID: x7k2m)

💡 为什么记：学习新技术方案
🔗 语境：正在研究 Agent 相关技术
📎 关联：agent skill / 学习
🎯 下一步：深入研究

# 方式2：多行输入（按 Enter 空行结束）
🎯 MuseGent > /add
> 输入内容：第一行
> 第二行
> 第三行（空行结束）
>
✅ 已记录
```

**参数**：

| 参数 | 说明 |
|------|------|
| `text` | 记录内容 |
| `-l, --link` | 添加链接 |
| `-q, --quiet` | 安静模式，只返回 ID |
| `-j, --json` | JSON 输出格式 |

**输出格式**：

```
✅ 已记录 (ID: abc123)

💡 为什么记：xxx
🔗 语境：xxx
📎 关联：xxx
🎯 下一步：xxx
```

### 4.2 /recall — 回温查询

**交互流程**：

```bash
🎯 MuseGent > /recall agent skill

🔍 搜索关键词：agent skill
找到 3 条相关记录：

┌─────────────────────────────────────────────────────────┐
│ 📅 今天 14:30                                           │
│ "刚看到一个很棒的 agent skill 设计..."                    │
│ ID: abc123                                             │
│ 💡 学习新技术方案                                        │
│ 🎯 下一步：研究 task graph 实现                          │
└─────────────────────────────────────────────────────────┘

┌─────────────────────────────────────────────────────────┐
│ 📅 昨天 16:45                                           │
│ "发现一个很好的 agent skill 库..."                       │
│ ID: def456                                             │
│ 💡 寻找现成方案避免重复造轮子                              │
│ 🎯 下一步：评估是否适合当前项目                            │
└─────────────────────────────────────────────────────────┘

输入记录ID查看详情，或继续搜索：
> _
```

**参数**：

| 参数 | 说明 |
|------|------|
| `query` | 搜索关键词 |
| `--json` | JSON 输出 |
| `--limit` | 返回数量限制（默认 5） |

### 4.3 /list — 记录列表

```bash
🎯 MuseGent > /list

📅 2024-01-15 今天
────────────────────────────────────
 14:30  abc123  刚看到一个很棒的 agent skill...
 11:20  ghi789  研究发现很有意思的...

📅 2024-01-14 昨天
────────────────────────────────────
 16:45  def456  发现一个很好的 agent skill...

🎯 MuseGent >
```

**参数**：

| 参数 | 说明 |
|------|------|
| `--today` | 只看今天 |
| `--yesterday` | 只看昨天 |
| `--json` | JSON 输出 |
| `--limit` | 返回数量 |

### 4.4 /stats — 统计信息

```bash
🎯 MuseGent > /stats

📊 MuseGent 统计

总记录数：42 条
本周新增：8 条
本月新增：23 条

🤖 AI 质量
  高置信（>0.8）：31 条 (74%)
  中置信（0.5-0.8）：10 条 (24%)
  低置信（<0.5）：1 条 (2%)

📈 最近7天记录趋势
  ████████░░  8 条

🎯 MuseGent >
```

### 4.5 /config — 配置管理

```bash
🎯 MuseGent > /config

⚙️ MuseGent 配置

1. 主提供商
   [x] Anthropic (Claude)
   [ ] OpenAI (GPT)
   [ ] Qwen
   [ ] MiniMax
   [ ] GLM
   [ ] 本地模型

2. 当前主模型
   claude-sonnet-4-20250514

3. 备用模型
   local / qwen2.5-14b-instruct

4. 数据库
   SQLite: data/musegent.db

5. 存储统计
   42 条记录
   占用 128 KB

请选择配置项（1-5），或输入 'q' 退出：
> _
```

---

## 五、单命令模式

### 5.1 命令行接口

```bash
# 添加记录（静默模式）
musegent add "刚看到一个很棒的 agent skill 设计" -l https://example.com

# 添加记录（JSON 输出）
musegent add "研究了一下 task graph" --json

# 回温查询
musegent recall "agent skill"

# 列出今天记录
musegent list --today

# 查看单条记录
musegent get abc123

# 删除记录
musegent delete abc123

# 查看统计
musegent stats

# 交互模式
musegent

# 交互模式（指定数据库路径）
musegent --db /path/to/database

# 显示帮助
musegent --help
```

### 5.2 退出码

| 退出码 | 含义 |
|--------|------|
| 0 | 成功 |
| 1 | 错误 |
| 2 | 无效参数 |
| 3 | LLM 调用失败 |
| 4 | 数据库错误 |

---

## 六、TUI 技术实现

### 6.1 推荐技术栈

| 组件 | 推荐方案 | 备选 |
|------|----------|------|
| TUI 框架 | Python `textual` | `prompt_toolkit` |
| 异步 | `asyncio` | `typer` |
| 丰富输出 | `rich` | 标准 print |

### 6.2 目录结构

```
musegent/
├── cli/
│   ├── __init__.py
│   ├── main.py              # 入口
│   ├── repl.py              # REPL 交互
│   ├── commands/
│   │   ├── __init__.py
│   │   ├── add.py
│   │   ├── recall.py
│   │   ├── list.py
│   │   ├── stats.py
│   │   ├── config.py
│   │   └── help.py
│   ├── tui/
│   │   ├── __init__.py
│   │   ├── app.py           # Textual App
│   │   ├── screens/
│   │   │   ├── main_screen.py
│   │   │   └── config_screen.py
│   │   └── widgets/
│   │       ├── input_box.py
│   │       ├── output_box.py
│   │       └── record_card.py
│   └── formatter/
│       ├── __init__.py
│       └── output_formatter.py  # 输出格式化
├── core/                    # 核心逻辑
├── storage/                 # 存储
├── llm/                     # LLM 调用
└── main.py                  # CLI 入口
```

### 6.3 REPL 核心实现

```python
# cli/repl.py

import asyncio
from textual.app import App, ComposeResult
from textual.widgets import Input, Log

class MuseGentREPL(App):
    """MuseGent 交互式 REPL"""

    CSS = """
    Screen {
        background: #1a1a2e;
    }
    Input {
        dock: bottom;
        height: 3;
    }
    Log {
        height: 100%;
    }
    """

    def compose(self) -> ComposeResult:
        yield Log()
        yield Input(placeholder="输入内容记录，或 /help 查看命令...")

    async def on_input_submitted(self, event: Input.Submitted):
        content = event.value.strip()
        if not content:
            return

        # 添加到日志
        self.query_one(Log).write_line(f"🎯 > {content}")

        # 处理命令
        if content.startswith("/"):
            await self.handle_command(content)
        else:
            await self.handle_capture(content)

        # 清空输入
        event.input.value = ""

    async def handle_command(self, command: str):
        """处理命令"""
        cmd = command.split()[0].lower()
        args = " ".join(command.split()[1:])

        if cmd == "/add":
            await self.cmd_add(args)
        elif cmd == "/recall":
            await self.cmd_recall(args)
        elif cmd == "/list":
            await self.cmd_list(args)
        elif cmd == "/stats":
            await self.cmd_stats()
        elif cmd == "/help":
            await self.cmd_help()
        elif cmd == "/exit":
            self.exit()

    async def handle_capture(self, content: str):
        """处理自然语言输入（capture_record）"""
        # 提取链接
        link = extract_link(content)
        text = remove_link(content)

        # 调用 Core 处理
        result = await self.app.capture_service.capture(text, link)

        # 格式化输出
        output = format_result(result)
        self.query_one(Log).write_line(output)

    def cmd_add(self, args: str):
        """添加记录"""
        pass

    def cmd_recall(self, args: str):
        """回温查询"""
        pass
```

### 6.4 格式化输出

```python
# cli/formatter/output_formatter.py

from rich.console import Console
from rich.panel import Panel
from rich.table import Table
from rich.markdown import Markdown

console = Console()

def format_record(result: dict) -> str:
    """格式化单条记录输出"""
    lines = []

    lines.append(f"[green]✅ 已记录 (ID: {result['id']})[/green]")
    lines.append("")
    lines.append(f"[yellow]💡 为什么记：[/yellow]{result['intent']}")
    lines.append(f"[blue]🔗 语境：[/blue]{result['context_hypothesis']}")
    lines.append(f"[magenta]📎 关联：[/magenta]{', '.join(result['related_topics'])}")

    actions = ', '.join(result['action_suggestions'])
    lines.append(f"[cyan]🎯 下一步：[/cyan]{actions}")

    return '\n'.join(lines)

def format_recall_results(records: list) -> str:
    """格式化回温结果"""
    table = Table(title="🔍 回温结果")

    table.add_column("时间", style="dim")
    table.add_column("摘要", no_wrap=False)
    table.add_column("意图", style="yellow")
    table.add_column("ID", style="dim")

    for record in records:
        table.add_row(
            format_time(record['created_at']),
            record['summary'][:50] + "...",
            record['intent'],
            record['id'][:8]
        )

    return table

def format_stats(stats: dict) -> str:
    """格式化统计信息"""
    lines = []
    lines.append("[bold]📊 MuseGent 统计[/bold]")
    lines.append("")
    lines.append(f"总记录数：{stats['total']} 条")
    lines.append(f"本周新增：{stats['week_new']} 条")

    # 置信度分布
    conf = stats['confidence_distribution']
    lines.append(f"\n🤖 AI 质量")
    lines.append(f"  高置信（>0.8）：{conf['high']} 条 ({conf['high_pct']}%)")

    return '\n'.join(lines)
```

---

## 七、配置管理

### 7.1 配置文件位置

| 环境 | 路径 |
|------|------|
| Linux/macOS | `~/.config/musegent/config.toml` |
| Windows | `%APPDATA%/musegent/config.toml` |
| 自定义 | `MUSEGENT_CONFIG` 环境变量 |

### 7.2 配置项

```toml
# ~/.config/musegent/config.toml

[llm]
provider = "anthropic"  # anthropic / openai / qwen / minimax / glm / local
model = "claude-sonnet-4-20250514"
fallback_provider = "openai"
fallback_model = "qwen2.5-14b-instruct"
api_key = "${ANTHROPIC_API_KEY}"  # 支持环境变量
base_url = ""

[llm.local]
base_url = "http://127.0.0.1:11434/v1"
api_key = "${LOCAL_LLM_API_KEY}"

[database]
path = "~/.local/share/musegent/musegent.db"

[storage]
blob_path = "~/.local/share/musegent/blobs"

[cli]
theme = "dark"  # dark / light
prompt = "🎯 MuseGent > "
history_size = 1000

[rate_limit]
requests_per_minute = 60
max_retries = 2
```

### 7.3 环境变量

| 变量 | 说明 |
|------|------|
| `ANTHROPIC_API_KEY` | Anthropic API Key |
| `OPENAI_API_KEY` | OpenAI API Key |
| `QWEN_API_KEY` | Qwen API Key |
| `MINIMAX_API_KEY` | MiniMax API Key |
| `GLM_API_KEY` | GLM API Key |
| `LOCAL_LLM_BASE_URL` | 本地模型服务地址 |
| `MUSEGENT_LLM_PROVIDER` | 主提供商 |
| `MUSEGENT_LLM_MODEL` | 主模型 |
| `MUSEGENT_LLM_FALLBACK_PROVIDER` | 备用提供商 |
| `MUSEGENT_LLM_FALLBACK_MODEL` | 备用模型 |
| `MUSEGENT_CONFIG` | 自定义配置路径 |
| `MUSEGENT_DB_PATH` | 自定义数据库路径 |
| `MUSEGENT_LOG_LEVEL` | 日志级别 |

---

## 八、快速开始

### 8.1 首次使用

```bash
# 1. 进入项目目录
cd /path/to/musegent

# 2. 运行模型接入向导
musegent connect

# 3. 如有需要，再设置对应 provider 的 API Key
# 例如：export OPENAI_API_KEY="sk-..."

# 4. 运行交互模式
musegent
```

### 8.2 日常使用

```bash
# 交互模式
musegent

# 单命令添加
musegent add "研究了一下 task graph" -l https://example.com

# 查询
musegent recall "agent skill"

# 查看今天记录
musegent list --today
```

---

## 九、错误处理

### 9.1 错误信息

| 错误 | 提示 | 解决建议 |
|------|------|----------|
| `API key not found` | 请检查当前 provider 对应的 API key | 配置环境变量或重新运行 `musegent connect` |
| `LLM timeout` | AI 处理超时 | 重试或检查网络 |
| `Database locked` | 数据库被占用 | 关闭其他进程 |
| `Invalid command` | 无效命令 | 输入 `/help` 查看命令 |

### 9.2 优雅降级

```python
async def capture_with_fallback(text: str, link: str = None):
    try:
        # 正常流程
        result = await llm.structure(text, link)
        return format_success(result)
    except RateLimitError:
        # 降级：记录原文
        record_original(text, link)
        return "✅ 已记录原始内容，AI 解析稍后重试"
    except TimeoutError:
        # 降级：稍后重试
        schedule_retry(text, link)
        return "✅ 已记录，将在后台处理"
```

---

## 十、技术约束

### 10.1 依赖

```
# requirements.txt
textual>=0.50.0      # TUI 框架
rich>=13.0.0         # 丰富输出
typer>=0.9.0         # CLI 参数解析
shellingham>=1.1.0   # 外部命令包装
```

### 10.2 性能目标

| 指标 | 目标 |
|------|------|
| 启动时间 | < 1s |
| 命令响应 | < 100ms（不含 LLM） |
| 历史浏览 | 即时 |
| 内存占用 | < 50MB |
