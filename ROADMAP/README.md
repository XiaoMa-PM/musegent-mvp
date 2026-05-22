# ROADMAP 开发路线图

> MuseGent 项目开发计划与里程碑

---

## 文档索引

| 文档 | 说明 |
|------|------|
| [01_MVP开发计划.md](./01_MVP开发计划.md) | 7 天 MVP 开发计划 |

---

## 里程碑总览

| 里程碑 | 目标 | 状态 |
|--------|------|------|
| M1: 空壳可运行 | Day 1 | ✅ 已完成 |
| M2: 数据可用 | Day 2 | ✅ 已完成 |
| M3: AI 可用 | Day 3-4 | ✅ 已完成 |
| M4: CLI 完整 | Day 5 | ✅ 已完成（Phase 4 全部命令落地） |
| M5: 飞书接入 | Day 6 | ⏳ 未开始 |
| M6: 微信接入 | Day 7 | ⏳ 未开始 |

---

## 开发原则

1. **MVP 优先**：先跑通闭环，不做多余功能
2. **快速验证**：每个阶段都要有可运行的产出
3. **文档同步**：代码改动后及时更新文档
4. **测试驱动**：关键逻辑必须有测试覆盖

---

## 更新记录

| 日期 | 更新内容 |
|------|----------|
| 2026-04-12 | 初始创建开发计划 |
| 2026-04-12 | 完成 Phase 0/1 工程对齐：统一数据库初始化、补齐环境变量别名、落地 `add/list/stats` 命令，并同步状态到路线图 |
| 2026-04-12 | 完成 Phase 2 最小可用闭环：6 个 provider 运行时 adapter、5 步结构化捕获、主备模型回退、健康检查，以及 `connect/config/healthcheck` 命令 |
| 2026-04-12 | 完成 Phase 4：recall 命令实现（commit `d0eec53`）、Gateway IntentClassifier 实现（commit `788c113`），Phase 4 全部完成 |
| 2026-04-12 | 完成 Phase 3：Core 层 orchestrator 建立、5 步 pipeline 串联（前两步并发）、CaptureResult frozen dataclass、Record.status → RecordStatus enum、LLMService 实例复用（commit `6ebf821`/`d91be87`/`e8c20ee`/`d299ca6`） |
