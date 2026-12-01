# 数字陪伴 v3 设计文档

> 状态：草案 v0.2（2026-11-06，已按 P0 审查结果同步）。这是重构的唯一规格，代码与本文冲突时先改本文再改代码。
> 来源说明：选型部分来自 2026-11-05 的调研与审查；"人物建模"部分是设计判断，未经评测，标注【待实测】的项必须用真实人设对话集验证。

## 1. 产品定位

把一个具体的人（亲人、爱人、朋友，或虚构角色）做成长期陪伴用户的虚拟形象：文字对话、语音对话（克隆音色）、可视形象、长期记忆。

- 目标市场：**中国大陆**。
- **不做**：面试、简历、求职辅导（旧项目功能全部移除）；不做面向逝者的专门功能与宣传，也不针对逝者做特殊逻辑。
- 只要有这个人的一段录音，就能得到音色；同一份录音还用来提取说话风格和人生经历候选。
- 本地优先：默认数据只存本机；调用云端 LLM/TTS/ASR 须逐项告知并取得同意。

## 2. 非目标与硬约束

1. 许可证：所有代码依赖与模型权重必须允许闭源商用。禁用清单见 §10。
2. 新手友好：从零到第一次对话不得要求用户改数据库、写路径、开多个终端。
3. 无显卡必须能用：云 API 模式 + 零 GPU 形象动画。
4. 合规前置（见 §9），不是上线前补。

## 3. 总体架构

```
┌──────────── apps/web (Vue3 + Vite) ────────────┐
│ 设置向导 · 人物档案 · 时间线 · 对话 · 形象      │
│ 浏览器端 VAD(Silero) · AudioWorklet · 形象动画  │
└───────────────┬─────────────────────────────────┘
                │ HTTP / SSE / WebSocket
┌───────────────▼──────── apps/server (FastAPI) ──┐
│ api/        路由层                              │
│ persona/    人物建模：档案、经历、风格、提示拼装 │
│ memory/     动态记忆：抽取、检索、遗忘、纠错     │
│ providers/  llm tts asr embedding avatar 可插拔  │
│ vectorstore/ VectorStore 接口（numpy 默认）      │
│ db/         SQLModel + Alembic                   │
│ compliance/ 授权记录、AI 标识、危机干预、未成年人 │
└───────────────┬─────────────────────────────────┘
        SQLite(本地) / PostgreSQL+pgvector(云端)
```

### 技术选型（已定）

| 层 | 选择 | 备注 |
|---|---|---|
| 后端 | FastAPI + uv + SQLModel + Alembic | 单体 + 模块边界，暂不拆服务 |
| 库 | 本地 SQLite；云端 PostgreSQL + pgvector | MongoDB 移除；业务只用两端通用 SQL 子集 |
| 向量 | `VectorStore` 接口；默认 numpy 暴力检索；可选 LanceDB / pgvector | sqlite-vec 半年未更新，仅作可选实现 |
| LLM | OpenAI 兼容接口（`openai_compat`） | 云：DeepSeek / GLM / 通义；本地：Ollama |
| TTS | 默认 VoxCPM2（Apache-2.0）；备选 CosyVoice3、Qwen3-TTS、GPT-SoVITS；云 API 兜底 | Windows 原生未验证→引擎包独立进程 |
| ASR | 浏览器 Silero VAD + 服务端 SenseVoiceSmall（sherpa-onnx）；云 ASR 兜底 | SenseVoice 同时输出情绪/事件标签 |
| 实时管线 | 级联 VAD→ASR→LLM→TTS；MVP 用 WebSocket；后续评估 Pipecat/WebRTC | 不用端到端语音模型（不支持克隆音色） |
| 形象 | MVP：照片+微动画+音频振幅；之后 VRM；进阶 LiveTalking 或云端异步 | 禁用 Wav2Lip/Sonic/LAM 权重；LivePortrait 的 InsightFace 非商用 |
| 前端 | Vue3 + Vite + TypeScript + Pinia | 保留 Vue 以复用经验 |
| 桌面 | Tauri 2 + Python sidecar（后期） | 安装包只带云模式，本地引擎作"引擎包"按需下载 |

## 4. 人物建模（核心）

### 4.1 五层模型

| 层 | 内容 | 来源 | 进 prompt 的方式 |
|---|---|---|---|
| L1 身份卡 | 名字、与用户关系、**对用户的称呼**、年龄、籍贯、职业、方言 | 用户填写 | 常驻 |
| L2 人生经历 | 带时间/地点/人物/情绪的事件 | 用户讲述、录音转写、聊天记录、照片 | 按话题检索，每轮 ≤ N 条 |
| L3 人格与风格 | 行为描述、口头禅、语气词、句长、绝不会说的话、真实例句 | 用户设定、聊天记录/转写提取 | 常驻规则 + 检索式例句 |
| L4 关系层 | 共同回忆、昵称、内部玩笑、安慰方式（**按 persona×user 存**） | 用户讲述、对话积累 | 检索 |
| L5 动态记忆 | 日常对话新产生的事实 | 对话抽取 | 检索 |

L2 与 L4 必须分表：同一个人对不同用户有不同的关系记忆。

### 4.2 不编造原则（最高优先级）

每条信息带 `source_type`、`confidence`、`confirmed`。对话时按三档处理：

| 档位 | 判定 | 行为 |
|---|---|---|
| 事实 | 有来源，且 `confirmed` 或来源为 `user_told` | 可直接陈述 |
| 推断 | `llm_inferred`，或 `confidence` 低 | 用不确定语气（"好像是……吧"），且不写入事实 |
| 空白 | 检索无命中、或问题涉及该人物的具体经历 | 以人物口吻回避并反问用户（"这个我记不清了，你再讲讲？"） |

- 用户在反问后讲出的内容，生成 `life_event` 候选（`confirmed=false`），经用户确认后入库。确认只走 `/confirm`，客户端不能通过改 `source_type` 绕过。
- 判定只认 `confirmed`：未确认且未被否定的条目最多是"推断"；被用户标"记错了"的条目置 `rejected=true`，检索阶段直接排除。
- 问个人经历时，只有 L2 事实档命中且相似度高于严格阈值才走"事实"；关系记忆（L4）与动态事实（L5）不参与这一判定。阈值需用真实嵌入模型和人设对话集校准【待实测】。
- 问句分类不能只靠关键词：没有任何事实档命中时，即使分类为否，也追加"不要提供该人物的具体经历细节"的弱约束。
- 渲染进 prompt 的所有字段（`when_text`、`place`、`people`、`emotion`）都要折叠空白、限长、去掉【】标记，防止未确认内容伪造"事实"区块。
- 抽取候选必须带归属 `subject`（persona|user）；抽不出归属或归属于用户本人的一律丢弃。
- 提示词中必须明文约束：不得捏造人物的个人经历、日期、人名、地点；检索未给出的具体经历一律视为"不记得"。
- 该规则要有自动化测试：构造空档案，用探针问题（"你二十岁那年在哪？"）断言回答不含具体捏造信息（用规则 + 判别 LLM 双重检查；CI 中用 stub LLM 只测提示拼装）。

### 4.3 数据结构（SQLModel，字段为最小集合）

```text
persona
  id, name, relation_to_user, call_user_as, birth_year?, hometown?, occupation?, dialect?
  avatar_path?, voice_id?, status(draft|active|archived), version, created_at, updated_at

persona_trait            -- L3 行为描述条目
  id, persona_id, kind(behavior|value|preference|boundary|never_say|catchphrase), text, source_type, confirmed

style_profile            -- L3 自动提取的统计特征
  persona_id(PK), avg_sentence_len?, particles(json), punctuation_habits(json), emoji_rate?, updated_at

style_exemplar           -- L3 真实例句，用于检索式 few-shot
  id, persona_id, context?, text, source_type, source_ref?, confirmed(bool, 默认 true; 推断/转写/聊天记录来源须显式置 false, 检索只取 confirmed), embedding(blob)

life_event               -- L2
  id, persona_id, when_text?, year_from?, year_to?, place?, people(json), summary,
  emotion?, importance(1-5), source_type, source_ref?, confidence(0-1), confirmed(bool),
  rejected(bool, 用户否定后检索排除), embedding(blob)

relationship_memory      -- L4
  id, persona_id, user_id, text, kind(shared_memory|nickname|inside_joke|comfort_style), source_type, confirmed, embedding(blob)

memory_fact              -- L5
  id, persona_id, user_id, text, category, source_message_id?, confidence, confirmed, rejected,
  valid_from?, valid_to?, embedding(blob), created_at

message / conversation   -- 对话记录
  conversation: id, persona_id, user_id, title?, summary?, created_at
  message: id, conversation_id, role(user|assistant|system), content, emotion?, events(json), created_at

consent_record           -- 合规：授权留存（服务端固定文案 + 版本号，不接受任意一个字符的"声明"）
  id, persona_id, subject_type(self|living_other|authorized_representative), statement_text,
  statement_version, not_public_figure_confirmed, evidence_path?(同意语音存档), recorded_at, revoked_at?

consent_archive          -- 无外键，不随人物删除；撤销/删除人物时写入授权快照
  id, persona_id, persona_name, consent_snapshot(json), reason(revoked|persona_deleted), archived_at

declaration_record       -- 年龄声明历史，最新一条为当前状态，只追加不删除
  id, age_group(adult|minor), agreed, is_downgrade_confirmation, emergency_contact?, note?, created_at

cloud_consent            -- 云端处理同意：对哪个服务商域名、哪几类数据
  id, provider_kind(llm|embedding|tts|asr), host, data_categories(json), granted_at, revoked_at?

persona_version          -- 人设版本快照，支持回滚
  id, persona_id, version, snapshot(json), created_at, reason?
```

`source_type` 枚举：`user_told | chat_log | audio_transcript | photo | llm_inferred | conversation`。
模糊时间用 `when_text` 保留原话，`year_from/year_to` 供排序。

### 4.4 提示词拼装（`persona/prompt.py`）

顺序固定，**检索块紧贴末尾**，让前面的稳定部分能命中厂商前缀缓存：

1. **系统前缀（稳定）**：角色扮演框架 + 不编造原则 + 护栏（§9）。
2. **身份卡 L1** + **人格规则 L3**（trait 按 kind 分组，查询带稳定排序）。
3. **会话摘要**。
4. **最近 K 轮消息**（被用户标"记错了"的助手消息不再喂回模型）。
5. **（每轮动态）检索块**：L2 经历（≤ 5）、L4 关系记忆（≤ 3）、L5 事实（≤ 5）、已确认的风格例句（≤ 6）。
6. **回复模式指令**（事实 / 推断 / 空白）。
7. **当前输入** + 用户当前情绪（来自 SenseVoice 标签或文本情绪，一行提示）。

动态部分设 token 预算，超出时按 `importance`、相似度、时间衰减裁剪；"禁止捏造"类约束在系统前缀里，预算裁剪永不触及。`used` 记录的是实际渲染进 prompt 的条目，而不是裁剪前的候选。

### 4.5 创建路径

1. **快速创建**（≈2 分钟）：关系、名字、对用户的称呼、5–8 个性格标签、一句口头禅 → 生成草稿 → 立刻试聊。
2. **深度档案**（"人物档案向导"，不要叫"采访"）：音频上传、聊天记录导入（txt/csv/json）、带说明的照片、约 30 题引导问答（可语音作答）。
3. **持续修正**：回复旁"他不会这样说"（→ 更新 never_say/例句）、"记错了"（→ 修正事实）。人设有版本，可回滚。

### 4.6 一份音频的三种产出

- **音色**：零样本克隆，需 10–30 秒干净参考音频；预处理：降噪 → VAD 切段 → ASR 转写出提示文本 → 质量打分 → 选最佳片段；来源为视频/通话时先做说话人分离。素材 > 约 30 分钟且干净才考虑微调。
- **风格**：转写文本 → 提取口头禅、语气词、句长 → 作为例句候选。
- **经历**：转写中的叙述 → 抽取 `life_event` 候选（`confirmed=false`）。

### 4.7 微调策略

第一版不做 LoRA。检索 + few-shot 先行。微调仅作为后期"专业版"功能，且只在本地运行。聊天记录训练类开源项目中有 AGPL 许可（如 WeClone），不得嵌入，只借鉴思路。

## 5. Provider 抽象

每类能力一个 Protocol + 注册表 + 健康检查，配置里按名字切换，不写死路径。

```text
providers/
  base.py        LLMProvider / TTSProvider / ASRProvider / EmbeddingProvider / AvatarProvider (Protocol)
  registry.py    register(kind, name, factory) / get(kind, name) / list(kind)
  health.py      check_all() -> {kind: {name, ok, detail, latency_ms}}
  llm/openai_compat.py
  tts/stub.py            -- 测试与离线用（生成静音 WAV）
  tts/cloud_placeholder.py
  asr/stub.py
  embedding/hash.py      -- 确定性哈希向量，仅测试/离线
```

- 每个 Provider 声明 `requires: {gpu: bool, network: bool}` 和 `license_note`，供设置向导展示。
- 配置错误必须给出可操作的错误信息（缺 Key、端口不通、模型未下载），而不是堆栈。

## 6. 首次运行向导（`/api/setup`）

1. 检测硬件（GPU/显存/CPU/内存）与网络。
2. 推荐模式：**云模式**（无显卡）或**本地模式**（显存 ≥ 8GB）。
3. 填写/测试各 Provider 的 Key 与地址，调用 `health.check_all()`。
4. 数据目录选择（默认 `./data`），写入配置，不改任何数据库。
5. 年龄声明与用户协议（见 §9）。

## 7. 仓库结构

```
digital_company/
  README.md  pyproject.toml(uv workspace)  uv.lock  .gitignore  .env.example
  docs/DESIGN.md
  .github/workflows/ci.yml
  apps/
    server/
      pyproject.toml  alembic.ini  alembic/
      src/companion/
        main.py config.py deps.py
        api/        setup.py personas.py life_events.py chat.py consent.py health.py
        db/         engine.py models/*.py
        persona/    prompt.py honesty.py builder.py
        memory/     extract.py retrieve.py
        vectorstore/ base.py numpy_store.py
        providers/  (见 §5)
        compliance/ consent.py labels.py safety.py
      tests/
    web/
      package.json vite.config.ts tsconfig.json index.html
      src/ main.ts App.vue router/ stores/ api/ views/ components/
```

## 8. 分阶段路线

| 阶段 | 内容 | 验收 |
|---|---|---|
| P0 骨架 | monorepo、配置、DB、Provider 抽象、人物与经历 CRUD、提示拼装、不编造规则及测试、云模式文字对话、设置向导 | `uv run pytest` 通过；`npm run build` 通过；从零到对话无需手改文件 |
| P1 语音 | 音频上传与预处理、VoxCPM2 引擎包、SenseVoice、WebSocket 语音管线、授权留存 | 克隆音色对话 |
| P2 形象 | 照片微动画、VRM | 无 GPU 可用 |
| P3 导入 | 聊天记录导入、风格提取、修正按钮 | 例句库自动构建 |
| P4 分发 | Tauri 桌面、引擎包下载、授权/备案材料 | 安装包 |
| 后期 | LiveTalking 实时口型、LoRA 专业版 | — |

## 9. 合规与护栏（P0 就要有的部分）

依据：《人工智能拟人化互动服务管理暂行办法》（令第 21 号，2026-07-15 施行）、《互联网信息服务深度合成管理规定》、《人工智能生成合成内容标识办法》。条款编号来自调研审查，**上线前须由律师复核，尤其"纯本地软件是否适用"未验证**。

1. **授权链**：创建人物必须带授权（服务端固定文案 + 版本号 + 勾选"非公众人物"）并写 `consent_record`；撤销后重新授权需显式再确认；撤销与删除人物时快照写入 `consent_archive`，证据不随人物消失。对在世者建议留存同意语音（P1 上传时落地）。
2. **AI 标识**：对话界面常驻"AI 生成"提示；合成语音/视频带显式标识与元数据标识；不提供去除标识的功能。
3. **未成年人**：所有写接口要求先完成年龄声明；声明 minor 须填紧急联系人；minor 下关系字段为白名单制（朋友、老师、同学、虚构角色），自由文本先做 NFKC 归一化、去空白和零宽字符、繁转简后再匹配；创建、修改、回滚、**对话时**都会对存量人物重新校验；minor 改回 adult 需额外确认并留痕。未成年人模式的其余行为（时长限制等）尚未实现。
4. **危机干预**：危机检测排在**所有**门禁之前——授权被撤回、声明缺失或云端未同意时，说出自伤意图的用户也只会拿到预设安抚模板，而不是 403；命中后绝不调用 LLM；`events.crisis` 写入消息，刷新后仍可渲染求助卡片。连续使用满 2 小时提醒（起点存 sessionStorage）；退出不得被角色台词阻拦。热线号码"上线前需人工核对"。
5. **数据**：默认本地存储；llm/embedding 指向非回环地址时必须有未撤销且 host 匹配的 `cloud_consent`，否则拒绝对话；`GET /api/data/export` 导出全部数据（不含密钥与向量索引），`DELETE /api/data` 需确认短语清空；默认不用于训练。
6. **密钥与本机服务**：API Key 用 `SecretStr`，响应、`/api/health`、对话 502、日志统一清洗；`test-provider` 覆盖地址时不沿用已保存的密钥，并拒绝内网与链路本地地址；服务只接受 `localhost`/`127.0.0.1` 的 Host，**仅限本机监听，不要 `--host 0.0.0.0`**。

## 10. 禁用与慎用清单

| 项 | 原因 |
|---|---|
| Wav2Lip、Sonic、LAM 权重 | 非商用 |
| LivePortrait（含 InsightFace 检测模型） | InsightFace 非商用 |
| Fish Speech | 社区许可限制托管服务与收入 |
| IndexTTS | 自定义协议，需逐条审阅 |
| MiniMax 开放权重 | 默认非商用 |
| MinIO、Grafana、SillyTavern、WeClone | AGPL（MinIO 另已归档） |
| Arq | 仅维护模式 |
| TEN VAD、Open-LLM-VTuber | 许可证未读原文，暂不用 |
| Live2D Cubism | 商用需单独授权，评估后再定 |

## 11. 待实测 / 未验证

**P0 审查后已知但推迟的项：**
- 本地访问令牌：所有 `/api` 目前无鉴权，仅靠 Host 校验与本机监听；前端取令牌的受控入口尚未设计。
- 多用户归属：`life-events`、`traits` 等按 id 的写接口不校验归属，P0 单用户（`user_id="local"`）下是设计取舍；上云多用户前必须先做账号体系。
- 嵌入模型切换后的整库重算（旧向量维度不匹配时当前会被静默忽略）。
- 通用 SSRF 防护（目前只覆盖 test-provider）；Windows DPAPI/Keychain 存密钥；`psycopg3` 通常 LGPL-3.0，上云打包前需法务确认。
- 未成年人模式的时长限制等其余行为；同意语音上传；"禁止克隆公众人物"目前只靠用户勾选。

**调研阶段遗留：**

- VoxCPM2 在目标人声上的效果（难句弱于 Qwen3-TTS）与 Windows 原生安装路径。
- 8GB 显存或纯 CPU 的小 LLM 档位（调研未覆盖）。
- "像不像"的评测方法：建立人设对话集，👍/👎 与自动检查（禁用词、与档案矛盾）。
- 端到端延迟预算（调研给的是估算，非实测）。
- MuseTalk 已 13 个月无功能更新，形象进阶路线保留可替换接口。
