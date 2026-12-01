# 数字陪伴 v3 (Digital Companion v3)

[![CI](https://github.com/yuanZhang7777777/digital-companion-v3/actions/workflows/ci.yml/badge.svg)](https://github.com/yuanZhang7777777/digital-companion-v3/actions/workflows/ci.yml)
[![Python 3.12](https://img.shields.io/badge/python-3.12+-blue.svg)](https://www.python.org/)
[![Vue 3 + TypeScript](https://img.shields.io/badge/Vue%203-TypeScript-42b883.svg)](https://vuejs.org/)
[![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)](LICENSE)

面向真实人物与定制角色的**本地优先（Local-First）长期陪伴型 AI 应用**：支持五层人物记忆建模、三档“不编造”防幻觉对话、可插拔语音/视觉多模态管线与合规前置设计。数据默认只存本机，零显卡即可通过云端或本地模型运行。

详细产品规格与工程决策见 [docs/DESIGN.md](docs/DESIGN.md)。

---

## 系统架构

```mermaid
flowchart TB
    subgraph Web["apps/web (Vue 3 + TypeScript + Pinia + Vite)"]
        UI["首次运行向导 · 人物档案 · 人生时间线 · 实时对话 · 形象展示"]
    end

    subgraph Server["apps/server (FastAPI + SQLModel + Alembic)"]
        API["REST / SSE / WebSocket 路由层"]
        Persona["persona/ 五层人物建模<br/>L1身份 · L2经历 · L3风格例句 · L4关系 · L5动态记忆"]
        Guard["不编造三档裁决<br/>事实 / 推断 / 空白反问 + Prompt 清洗"]
        Providers["providers/ 可插拔引擎<br/>LLM(OpenAI兼容/Ollama) · TTS · ASR · Embedding · Avatar"]
        Vec["vectorstore/ 向量检索抽象<br/>NumPy(默认) / LanceDB / pgvector"]
        Comp["compliance/ 合规前置<br/>AI生成标识 · 授权记录 · 危机干预 · 年龄声明"]
    end

    DB[("SQLite (本机默认) / PostgreSQL + pgvector")]

    UI <--> API
    API --> Persona --> Guard --> Providers
    Persona <--> Vec
    API --> Comp
    Persona <--> DB
```

---

## 核心工程特性

- **五层人物与记忆建模**：将身份卡（L1）、人生经历（L2）、行为风格与检索式 few-shot 例句（L3）、`persona × user` 关系记忆（L4）与对话动态事实（L5）严格分表管理，避免同角色跨用户串记忆。
- **最高优先级「不编造原则」**：每条记忆带 `source_type`、`confidence`、`confirmed`、`rejected`，对话按「事实 / 推断 / 空白反问」三档处理，并对注入 Prompt 的所有字段执行限长与标记清洗，附带空档案探针防幻觉自动化测试（`tests/test_honesty.py`）。
- **零配置门槛 & 本地优先**：内置演示模式与首次运行硬件检测向导，无需手动配置数据库或显卡即可体验；默认 SQLite 本机落盘，可平滑切至 PostgreSQL + pgvector。
- **全套测试与严格代码规范**：后端集成 12 套 pytest 自动化测试（API、记忆、防幻觉、合规、Prompt 拼装、向量检索、回归用例）+ `ruff` Lint/Format，前端 `vue-tsc` + `vite build` 零报错。

---

## 快速启动

需要安装 [uv](https://docs.astral.sh/uv/)（Python 3.12+）与 Node 22+。

```bash
# 1. 安装前后端依赖
uv sync --all-packages
cd apps/web && npm ci && cd ../..

# 2. 启动 FastAPI 后端（自动迁移 SQLite）
cd apps/server
uv run uvicorn companion.main:app --reload

# 3. 另开终端启动 Vue 3 前端
cd apps/web
npm run dev
# 浏览器打开 http://localhost:5173 按引导向导操作（可先选“演示模式”免 API Key）
```

---

## 开发与测试

```bash
# 后端检查与测试
cd apps/server
uv run ruff check .
uv run ruff format --check .
uv run pytest -v

# 前端类型检查与构建
cd apps/web
npm run build
```

---

## 重要说明

- 对话内容由 AI 生成，界面常驻“AI 生成”标识，并内置合规授权与危机干预策略（详见 [docs/DESIGN.md](docs/DESIGN.md) §9）。

## License

MIT License © 2026 Arvin Liu
