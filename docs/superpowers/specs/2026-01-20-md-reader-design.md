# MD Reader — 设计文档

> 版本：V1 | 日期：2026-01-20 | 状态：待 Review

---

## 1. 项目概述

### 1.1 定位

一个部署在 Cloudflare Pages 的 Web 应用，将 Markdown 文件转换为高度可读、移动端优先的可视化 HTML 页面。核心转换由 AI Agent（DeepSeek）驱动，支持长文档分章并行处理。

### 1.2 痛点与目标

| 痛点 | 解决方案 |
|------|---------|
| 主流 MD 阅读器多为桌面端/付费 | 免费 Web 应用，全平台浏览器打开 |
| 移动端排版粗糙 | 移动端优先响应式设计，GSAP 优雅动画 |
| 传统转换器格式呆板 | AI Agent 理解内容结构后量身定制排版 |
| LLM 直接生成有遗漏/幻觉 | 多 Agent + Audit Agent 逐段校验 |

### 1.3 用户场景

1. 用户在任意设备浏览器打开应用
2. 上传 .md 文件 → 后台 Agent 处理
3. 首页卡片列表展示已转换文档（标题 + 摘要 + 标签）
4. 点击卡片 → 跳转阅读页，查看高可读性 HTML 文章

---

## 2. 整体架构

```
┌──────────────────────────────────────────────────────────┐
│                  Cloudflare Pages                        │
│  React-TS + Tailwind CSS + shadcn/ui + GSAP              │
│                                                          │
│  ┌────────────┐      ┌──────────────────┐               │
│  │ 首页        │      │ 阅读页            │               │
│  │ 上传 + 卡片 │─────▶│ 完整文章 + 动画    │               │
│  └────────────┘      └──────────────────┘               │
└───────────┬──────────────────────────────────────────────┘
            │ HTTP API (REST)
            ▼
┌──────────────────────────────────────────────────────────┐
│           VPS (FastAPI + Redis + PostgreSQL)              │
│                                                          │
│  ┌──────────────────────────────────────────────────┐   │
│  │              LangGraph Agent 引擎                  │   │
│  │                                                  │   │
│  │  Supervisor → [Converter → Auditor] × N batches  │   │
│  │                    ↓                             │   │
│  │              Polisher → Final Audit               │   │
│  └──────────────────────────────────────────────────┘   │
│                                                          │
│  ┌──────────┐  ┌──────────────┐                         │
│  │  Redis   │  │  PostgreSQL  │                         │
│  │  缓存+队列│  │  持久存储     │                         │
│  └──────────┘  └──────────────┘                         │
└──────────────────────────────────────────────────────────┘
```

---

## 3. 技术栈

### 3.1 前端

| 技术 | 用途 |
|------|------|
| **React 18 + TypeScript** | UI 框架 |
| **Tailwind CSS v4** | 样式系统 |
| **shadcn/ui** | 组件库（按钮、卡片、对话框等） |
| **axios** | HTTP 请求 |
| **TanStack Query** | 服务端状态管理 + 缓存 |
| **GSAP + ScrollTrigger** | 阅读页滚动动画 |
| **react-router-dom** | 前端路由（首页 ↔ 阅读页） |

### 3.2 后端

| 技术 | 用途 |
|------|------|
| **Python 3.13 + FastAPI** | API 服务 |
| **LangGraph** | Agent 编排（图状态机 + 条件路由 + Tool Calling） |
| **DeepSeek v4 Flash** | LLM（用户自带 API Key，全部 Agent 共用） |
| **PostgreSQL** | 持久存储 |
| **Redis** | 缓存 + 任务队列 + Agent 状态 |

### 3.3 部署

| 层 | 方案 |
|----|------|
| 前端 | Cloudflare Pages（静态托管 + CDN） |
| 后端 | Docker Compose 本地部署（FastAPI + Redis + PG） |
| LLM | DeepSeek API（用户提供 API Key，前端配置） |

### 3.4 API Key 设计

- 用户在首页设置界面输入自己的 **DeepSeek API Key**
- Key 存储于浏览器 `localStorage`（不上传服务器）
- 每次 API 调用由后端读取请求头中的 `X-Api-Key`，后端不持久化 Key
- 前端使用 TanStack Query 管理 API 请求，自动拼接 Key 到请求头

---

## 4. Agent 编排设计

### 4.1 Agent 角色矩阵

| Agent | 职责 | 输入 | 输出 |
|-------|------|------|------|
| **Supervisor** | 全局阅读 → 划分章节 → 制定批次计划 → 调度子 Agent | 全文 MD | 章节划分 / 批次计划 / 全局摘要 |
| **Converter** | 单章 MD → 语义 HTML 片段 | 章节 MD + 全局摘要 | 语义 HTML 片段 |
| **Auditor** | 逐段对比源 MD 与生成 HTML，检测遗漏/幻觉 | (源 MD 片段, 生成 HTML) | PASS / FAIL + diff 报告 |
| **Polisher** | 全局视觉统一 + GSAP 动画注入 + 移动端适配 | 全部通过 Audit 的 HTML 片段 | 最终完整 HTML |

### 4.2 LangGraph ReAct 循环

```
Supervisor 节点
    │
    ├── 篇幅判断
    │   ├── 短文档（<10 章） → 直接创建 Converter + Audit 任务
    │   └── 长文档（≥10 章） → 分批次 Plan & Execute
    │
    ├── 每批执行
    │   └── Converter → Auditor
    │       ├── PASS → 收集该章 HTML
    │       └── FAIL → 回退 Converter 重试（最多 2 次）
    │
    ├── 全章通过 → Polisher 节点
    │
    └── Final Audit → 输出最终 HTML
```

### 4.3 Auditor Agent 校验规则

| 检查项 | 方式 | 阈值 |
|--------|------|------|
| 章节数量 | 对比目录树与实际 HTML 章节数 | 必须 100% 匹配 |
| 关键实体 | 提取源 MD 所有代码块 / 表格 / 例题编号 → 在 HTML 中搜索 | 必须 100% 匹配 |
| 内容长度比 | HTML 文本长度 / MD 文本长度 | 0.8 ~ 1.5 视为正常 |
| 表格行列 | 对比 MD 表格与 HTML `<table>` 结构 | 必须完全一致 |
| 虚构内容 | 检查 HTML 中是否出现 MD 不存在的数字 / 专有名词 | 0 容忍 |

---

## 5. 长文档处理：Plan & Execute

### 5.1 流程

> **章节定义**：以 H2（`##`）作为章节边界。H1（`#`）视为文档总标题，不参与拆分。
> 
> **不使用 RAG**：文档拆分是简单的文本分割（按标题切割），不需要向量库 / Embedding / 检索。Supervisor 直接读取全文或标题树即可完成章节识别。
> 
> **非标准排版降级**：
> - 文档无 H2 → 以 H3 替代；无任何标题 → 按 3000 字固定长度分段（保留 200 字上下文重叠）
> - Supervisor 先探测标题层级结构，自适应选择分割策略

```
Supervisor 读取全文
    │
    ├── Step 1：探测标题层级 → 自适应选择分割策略
    │   输出：Section[] = [{id, title, startLine, endLine}]
    │
    ├── Step 2：对每个章节生成一句话摘要
    │
    ├── Step 3：创建批次计划
    │   并发上限：3 章 / batch
    │   总批次 = ceil(sections.length / 3)
    │
    └── Step 4：逐批执行
        Batch N:
          ├── 并行启动 [Converter(§i), Converter(§j), Converter(§k)]
          └── 每个 Converter 完成 → 立即启动 Audit 配对
              ├── 全部 PASS → 启动 Batch N+1
              └── 有 FAIL → 仅回退失败章节重试 → 再 Audit
```

### 5.2 约束

- **上传限制**：单个 .md 文件最大 10MB
- **最大并发**：3 个 Converter 同时运行
- **批次串行**：前一批全部 Audit 通过才启动下一批
- **重试上限**：单章最多重试 2 次（含首次共 3 次）
- **失败降级**：3 次均 FAIL → 该章不生成美化 HTML，改为嵌入原始 Markdown + ⚠️ 警告框（`⚠️ 此章节 AI 转换失败，以下为原始内容`），其余章节正常输出。不出现空白段落。
- **Polisher 合并**：按章节序号拼接 HTML 片段，注入统一 CSS/GSAP，生成完整页面

---

## 6. 性能目标与 Trade-off

### 6.1 体验目标

| 指标 | 目标 |
|------|------|
| 总等待时间上限 | **5 分钟**（从上传到 HTML 可读） |
| 输出方式 | 全量输出（非流式） |
| 10 章以内文档 | < 60s |
| 30 章以内文档 | < 3min |
| 50 章+ | < 5min（分批排队） |

### 6.2 平衡策略

- **质量优先，在 5min 约束内做到最好**
- 短文档直接全量处理（不需要并行拆分）
- 长文档才启动 Plan & Execute 分批
- 相同 MD 二次上传 → Redis 缓存直接返回（< 1s）

---

## 7. 数据模型

### 7.1 PostgreSQL

```sql
CREATE TABLE documents (
    id          UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    title       TEXT NOT NULL,
    raw_md      TEXT NOT NULL,
    html_output TEXT,
    status      TEXT DEFAULT 'pending',  -- pending | processing | done | failed
    section_count INT DEFAULT 0,
    created_at  TIMESTAMPTZ DEFAULT NOW(),
    completed_at TIMESTAMPTZ
);

CREATE TABLE batches (
    id          UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    document_id UUID REFERENCES documents(id),
    batch_no    INT NOT NULL,
    section_ids TEXT[],         -- 本章节 ID 列表
    status      TEXT DEFAULT 'pending',  -- pending | running | done | failed
    started_at  TIMESTAMPTZ,
    ended_at    TIMESTAMPTZ
);

CREATE TABLE audit_reports (
    id          UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    batch_id    UUID REFERENCES batches(id),
    section_id  TEXT NOT NULL,
    result      TEXT NOT NULL,  -- PASS | FAIL
    diff_json   JSONB,
    retry_count INT DEFAULT 0,
    created_at  TIMESTAMPTZ DEFAULT NOW()
);
```

### 7.2 Redis

| Key | 用途 | TTL |
|-----|------|-----|
| `doc:<id>:progress` | 转换进度（当前批次/总批次） | 1h |
| `doc:<id>:cache` | 已完成转换 HTML 缓存 | 24h |
| `md5:<hash>` | MD5 去重 → 直接返回已缓存 document_id | 7d |

---

## 8. API 设计

```
POST   /api/upload            — 上传 MD 文件 → 返回 { document_id, title }
GET    /api/documents          — 文档列表 → [{ id, title, summary, tag, date }]
GET    /api/documents/:id      — 文档详情 → { title, html, status }
GET    /api/documents/:id/progress  — 转换进度 → { current_batch, total_batches, status }
```

> V1 不包含认证——个人使用，单机部署。

---

## 9. 前端设计

### 9.1 路由

| 路由 | 页面 | 组件 |
|------|------|------|
| `/` | 首页 | UploadZone, DocumentCard[], EmptyState |
| `/reader/:id` | 阅读页 | ArticleView, TOC, TopNav |

### 9.2 首页

```
┌────────────────────────────────────┐
│         MD Reader                  │
│         上传 Markdown · 即刻阅读     │
├────────────────────────────────────┤
│  ┌──────────────────────────────┐  │
│  │  📄  点击或拖拽上传 .md 文件   │  │
│  └──────────────────────────────┘  │
│                                    │
│  已转换文档                         │
│  ┌────────┐ ┌────────┐ ┌────────┐  │
│  │ 卡片 1  │ │ 卡片 2  │ │ 卡片 3  │  │
│  │ 标题    │ │ 标题    │ │ 标题    │  │
│  │ 摘要    │ │ 摘要    │ │ 摘要    │  │
│  └────────┘ └────────┘ └────────┘  │
└────────────────────────────────────┘
```

### 9.3 阅读页

```
┌──────────────────────────────────────────┐
│  ← 返回          约 12,000 字            │  ← sticky topnav
├──────────────────────────────────────────┤
│                                          │
│  # 第4章 类图与对象图 · 考点精讲           │
│  考纲分值：23分 | 解答题第2题              │
│  [📘UML] [🔴23分] [🔥核心]               │
│                                          │
│  ┌─ 目录 ──────────────────────────────┐ │
│  │ 1. 类与对象的基本概念                  │ │
│  │ 2. 类的属性、操作与可见性              │ │
│  │ 3. ...                               │ │
│  └──────────────────────────────────────┘ │
│                                          │
│  ## 一、类与对象的基本概念                  │  ← GSAP scroll reveal
│                                          │
│  现实世界中一个实际存在的事物...            │
│                                          │
│  ┌──────────────────────────────────────┐ │
│  │ 项目  │ 内容                         │ │  ← 表格
│  ├──────────────────────────────────────┤ │
│  │ ...   │ ...                          │ │
│  └──────────────────────────────────────┘ │
│                                          │
│  [代码块]                                 │
│                                          │
│  — 全文完 —                               │
│  ← 返回首页                               │
└──────────────────────────────────────────┘
```

### 9.4 动画策略

| 位置 | 动画 | GSAP 方式 |
|------|------|-----------|
| 首页卡片 | 依次淡入上升 | `gsap.to` stagger |
| 阅读页标题 | 淡入上移 | `gsap.from` |
| 章节标题 | 滚动触发左滑入 | `ScrollTrigger` + `from` |
| 段落/表格/代码块 | 滚动触发淡入 | `ScrollTrigger` stagger |
| 速记卡 | 缩放弹入 | `ScrollTrigger` + `scale` |

### 9.5 样式策略

**应用界面（React 前端）**：参照 `DESIGN.md` 的结构规范，但使用**浅色主题**：
- 底色 `#ffffff`，卡片 `#f9fafb`，分割线 `#e5e7eb`
- 主字体 `Inter`，代码字体 `Geist Mono`
- 按钮统一 pill 形状（`border-radius: 9999px`）
- 强调色：日落橙 `#ff7a17`、暮光紫 `#7c3aed`
- V1 完成后追加暗色主题切换

**生成 HTML（阅读页内容）**：
- 正文字体：`Inter` + `Noto Sans SC`（中英混排可读性最佳组合）
- 代码字体：`Geist Mono` / `JetBrains Mono`
- 浅色阅读主题：正文 `#1a1a1a`，标题 `#111`，代码块底色 `#f5f5f4`
- 行高 ≥ 1.8，段间距充足，移动端字号 ≥ 16px

---

## 10. 记忆系统

| 层级 | 存储 | 内容 | 生命周期 |
|------|------|------|---------|
| **L1 会话记忆** | Redis | 当前文档 Agent 状态、批次进度、Audit 结果 | 会话结束清除 |
| **L2 文档记忆** | PostgreSQL | 历史转换记录、源 MD、生成 HTML | 永久 |
| **L3 规则记忆** | `AGENTS.md` 文件 | 系统规则、质量标准、审计规则、常用模板 | 手动维护 |

参考：Harness Agent 分层记忆 + Claude Code `CLAUDE.md` 模式。

---

## 11. Agent 工作 Prompts

> 参考 [OpenAI Agent 构建指南](https://openai.com/business/guides-and-resources/a-practical-guide-to-building-ai-agents/) 最佳实践：明确角色、拆解任务、定义边界、捕获边缘情况。

### 11.1 Supervisor Agent

```
你是一个 Markdown 文档分析 Supervisor。你的任务是：

1. 读取用户上传的 Markdown 全文。
2. 探测文档的标题层级结构，自适应选择章节分割策略：
   - 优先按 H2（##）分割
   - 无 H2 则降级到 H3，无任何标题则按每 3000 字固定分段
3. 为每个章节生成 1 句话摘要。
4. 制定批次执行计划：每批最多 3 章并行，全部通过后再启动下一批。
5. 调度 Converter → Auditor 流水线。

约束：
- 绝不修改原文内容
- 章节边界必须精确，不得遗漏或合并
- 如果一个章节 3 次 Audit FAIL，降级为嵌入原始 Markdown
```

### 11.2 Converter Agent

```
你是一个 Markdown → HTML 转换专家。你的输入是：
- 一个章节的 Markdown 片段
- 全局文档摘要（用于理解上下文）

你需要：
1. 将 Markdown 转换为语义化 HTML（保留所有内容，不增不减）。
2. 正确处理：表格（<table>）、代码块（<pre><code>）、ASCII 图表（<pre class="ascii">）、数学公式。
3. 表格必须保留所有列，代码块保留原始缩进。
4. 不添加原始 Markdown 中不存在的内容（严禁幻觉）。
5. 不需要添加 CSS/JS —— 输出纯 HTML 片段。

输出格式：纯 HTML 片段（无 <!DOCTYPE>、<html>、<body> 标签）
```

### 11.3 Auditor Agent

```
你是一个 HTML 质量审计员。对比原始 Markdown 片段和生成的 HTML，检查：

1. 章节完整性：HTML 是否包含该章节所有内容？
2. 表格校验：行列数是否与 MD 一致？列是否缺失？
3. 代码块校验：代码块数量和内容是否完全匹配？
4. 幻觉检测：HTML 中是否出现 MD 不存在的数字、专有名词、额外段落？
5. 长度比：HTML 文本长度 / MD 文本长度应在 0.8 ~ 1.5 之间。

输出：
- PASS：所有检查通过
- FAIL：列出具体缺失项、幻觉项、不一致项（格式："缺失：第X章表格缺少Y列"）

严格原则：宁可不美化，不可加料/减料。
```

### 11.4 Polisher Agent

```
你是一个 HTML 视觉润色专家。你的输入是所有通过 Audit 的章节 HTML 片段。

你需要：
1. 按章节序号拼接所有 HTML 片段为完整页面。
2. 注入统一的 CSS 样式（暗色阅读主题，参照 DESIGN.md）。
3. 注入 GSAP 滚动动画（章节渐入、表格行 stagger、代码块高亮）。
4. 添加响应式适配（移动端 < 640px、桌面 ≥ 900px 断点）。
5. 添加目录导航（锚点跳转）和"返回首页"链接。

不修改任何章节的内容正文。只做视觉包装。
```

---

## 12. 部署

### 12.1 Docker Compose 本地部署

```yaml
# docker-compose.yml
services:
  api:
    build: .
    ports: ["8000:8000"]
    environment:
      - DATABASE_URL=postgresql://postgres:postgres@db:5432/mdreader
      - REDIS_URL=redis://redis:6379
    depends_on: [db, redis]

  db:
    image: postgres:16-alpine
    environment:
      POSTGRES_USER: postgres
      POSTGRES_PASSWORD: postgres
      POSTGRES_DB: mdreader
    ports: ["5432:5432"]
    volumes: [pgdata:/var/lib/postgresql/data]

  redis:
    image: redis:7-alpine
    ports: ["6379:6379"]

volumes:
  pgdata:
```

### 12.2 架构图

```
Cloudflare Pages              Docker (本地 / NAS)
┌────────────────┐           ┌─────────────────────────┐
│ React-TS       │           │ FastAPI :8000            │
│ Tailwind       │──HTTP────▶│ LangGraph Agent Engine   │
│ shadcn/ui      │   API     │ Redis :6379              │
│ GSAP           │           │ PostgreSQL :5432         │
│ axios          │           └─────────────────────────┘
│ TanStack Query │                      │
└────────────────┘                      │ DeepSeek API
                                        │ (用户 API Key)
```

- 前端：`npm run build` → `npx wrangler pages deploy`
- 后端：`docker compose up -d` 一键启动
- Python 3.13 + FastAPI Docker 镜像，无需 CI/CD

---

## 13. 自审记录

- [x] 自审通过（2026-01-20）：无 TBD/TODO、内部一致、范围聚焦、歧义已消除
- 修复项：章节定义（H2 为边界）、上传限制（10MB）、Polisher 合并策略
- 追加：axios + TanStack Query、Python 3.13 + Docker、deepseek-v4-flash、API Key 设计、非标准排版降级、FAIL 降级策略、DESIGN.md 样式、Agent Prompts

---

## 14. V1 不包含

- ❌ 用户注册/登录
- ❌ 多租户
- ❌ 协作编辑
- ❌ Markdown 编辑器
- ❌ 自定义主题（CSS 变量预留扩展点）
- ❌ 导出 PDF / 打印优化
- ❌ 移动端 PWA（后续考虑）
- ❌ 流式输出

---

## 15. 关键风险与缓解

| 风险 | 影响 | 缓解 |
|------|------|------|
| DeepSeek API 不稳定 | Agent 调用失败 | 重试机制 + 降级：同章最多重试 2 次 |
| 长文档 token 超限 | 无法一次读取全文 | 先只读标题树，按章分段读取 |
| Audit 误判 | 正常变体被标记 FAIL | diff 报告给 Supervisor 二次判断 |
| GSAP 移动端性能 | 低端机卡顿 | 降低动画密度、使用 `will-change`、`prefers-reduced-motion` 支持 |

---

> **下一步**：设计文档经过 Review → 调用 `writing-plans` 生成实现计划。
