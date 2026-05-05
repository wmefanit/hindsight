# HS V2 方案设计：Pi 会话侧车文件 + Hindsight 事实引擎 + 3 个最小接口

> 基线仓库：`/mnt/data/code/hindsight`
> 基线版本：`tools/self-driving-agents/v0.0.6`
> 工作分支：`init-line`
> 文档日期：2026-05-05

## 1. 目标

做一个最小但正确的 V2：

- **Pi 扩展** 负责拿真实会话历史
- **HS 服务** 负责把会话历史喂给 Hindsight，并提供最小存取接口
- **Hindsight** 负责从完整上下文里抽 facts、建时间关系、做 recall、支持回源

这版先不做：

- doc-view 表
- title / summary 稳定封面层
- dream / reflect 主链路
- 复杂 topic 管理

先把最核心链路跑通：

1. **存**：保存一段真实会话历史
2. **读**：用户发新消息时，用最近几轮去 recall 相关 facts
3. **show**：按出处 id 回原始会话块

---

## 2. 关键设计决策

## 2.1 存的是 transcript block，不是单 fact

外部保存单位是：

- 一段会话历史
- 一次设计讨论
- 一次 debug 结论段
- 一次 review 结果段

Hindsight 内部再把这段 transcript 拆成 facts。

**原因**：

- Hindsight 本来就擅长从 rich context 里抽事实
- 保留时间点、前因后果、说话人角色
- facts 才能可靠指回 source document

## 2.2 读时不能只用用户一句话

如果只拿用户当前一句话去查，容易漂。像：

- “这不对”
- “那存呢”
- “是不是走文档更好”

单句信息太少。

所以 recall 的输入必须是：

- **最近几轮消息窗口**
- 保留 `user` / `assistant` 区别
- 工具调用压成 `"[工具调用]"`

## 2.3 不维护额外文档层数据

这版先不做：

- `doc_view_id`
- `title/summary`
- 额外产品层数据库

原因：

- 先验证主链路
- 避免把产品层和 Hindsight 真相层搅混
- 先让 facts → source document 这条链路跑顺

## 2.4 需要 checkpoint，但只做最小持久化

不能每次都把整个会话发过去，太重。
所以要有 checkpoint。

但 checkpoint 不放到 HS 服务，也不放 Hindsight 里。

**checkpoint 放在 Pi 会话文件旁边的 sidecar 文件里。**

文件名规则：

```text
2026-05-05T00-54-39-760Z_xxx.jsonl
2026-05-05T00-54-39-760Z_xxx.hs.jsonl
```

这个 `.hs.jsonl` 以后专门存 HS 相关状态。

---

## 3. 为什么 sidecar `.hs.jsonl` 最合适

Pi 已经有自己的 session jsonl。再单独造一套 checkpoint 数据库，没必要。

sidecar 文件方案优点：

1. **和原会话文件天然绑定**
2. **恢复会话时容易找到**
3. **实现简单**
4. **后续能继续追加更多 HS 事件**
5. **不会污染原 Pi session 文件格式**

所以这版采用：

- 原始 Pi 会话：`xxx.jsonl`
- HS 侧车状态：`xxx.hs.jsonl`

---

## 4. Pi 会话文件现实约束

基于实际文件格式，Pi session 不是简单数组，而是：

- `jsonl`
- 节点有 `id`
- 节点有 `parentId`
- 存在 `message`
- 存在 `compaction`
- `compaction` 节点带：
  - `summary`
  - `firstKeptEntryId`
  - `tokensBefore`

这意味着：

### 4.1 不该用“第几轮”做 checkpoint 主锚点

因为：

- 会话有分支
- 有 compaction
- 轮数只是推导值，不稳定

### 4.2 checkpoint 应该存 entry id

也就是存：

- `last_saved_entry_id`

而不是：

- `last_saved_turn_index`

---

## 5. `.hs.jsonl` 文件格式

最小先支持一种事件：保存 checkpoint。

示例：

```json
{"type":"hs_checkpoint","version":1,"last_saved_entry_id":"982ecabb","saved_at":"2026-05-05T03:10:00Z"}
```

后面如果要扩展，也继续往这个文件 append：

- `hs_checkpoint`
- `hs_save_result`
- `hs_recall_trace`（可选）

但 V2 当前只需要 `hs_checkpoint`。

参考实现说明同步放在：

- `hs/sidecar-format.md`

### 读取规则

- 读取 `.hs.jsonl`
- 取最后一条 `type=hs_checkpoint`
- 作为当前 checkpoint

### 写入规则

每次 `/save` 成功后 append 一条新的 `hs_checkpoint`

这样做比“覆盖一个 json 文件”更稳：

- 可审计
- 容易排错
- 追加写更简单

---

## 6. checkpoint 如何工作

## 6.1 保存时

Pi 扩展：

1. 找当前 session 文件 `xxx.jsonl`
2. 找 sidecar 文件 `xxx.hs.jsonl`
3. 读取最新 `last_saved_entry_id`
4. 解析当前活动主线
5. 从 `last_saved_entry_id` 之后取新增消息
6. 发给 HS `/save`
7. 成功后把当前最后一个 message entry id 写入 `.hs.jsonl`

## 6.2 如果 checkpoint 丢了

降级：

- 取最近固定轮数窗口
- 作为一次新的会话块发送

V2 先只做**轮数限制**，不做 `max_tokens` 限制。

## 6.3 如果 checkpoint 对应节点被 compaction 吃掉了

因为 Pi 有 compaction，老 entry 可能消失。
这时不能强求精确恢复。

降级顺序：

1. 如果能从 compaction 的 `firstKeptEntryId` 往后接，就从那里开始
2. 接不上，就退化成最近窗口

原则：

> checkpoint 是优化，不是硬依赖。

---

## 7. 主线提取规则

Pi session 是树，不一定是线。
V2 推荐规则：

1. 找 **最新叶子节点**
2. 沿 `parentId` 回溯到 root
3. 反转得到当前活动主线

不要用“最长路径”做默认主线。
因为用户当前真正所在分支，通常是**最新分支**，不一定是最长分支。

---

## 8. 消息归一化规则

在调用 HS 前，Pi 扩展要把原始节点整理成最小 transcript 结构。

统一输出：

```json
{
  "ts": "2026-05-05T10:12:03Z",
  "role": "user",
  "content": "..."
}
```

### 保留规则

- `user`：保留原文
- `assistant`：保留文本内容
- `tool`：统一压成 `"[工具调用]"`

### 为什么工具调用只留占位符

因为读时我们关心的是：

- 这轮发生过工具行为
- 当前语义需要知道这里有过工具动作

而不是把大段工具输出再塞回 query。

大工具输出应该存进 Hindsight 的 source transcript，由 Hindsight 负责事实提取；
不是每次 recall 都重新灌给模型。

---

## 9. 三个最小接口

## 9.1 `POST /save`

### 作用
保存一段会话历史到 Hindsight。

### 输入

```json
{
  "context": "learnings",
  "messages": [
    {"ts":"2026-05-05T10:12:03Z","role":"user","content":"..."},
    {"ts":"2026-05-05T10:12:45Z","role":"assistant","content":"..."},
    {"ts":"2026-05-05T10:13:10Z","role":"tool","content":"[工具调用]"},
    {"ts":"2026-05-05T10:13:30Z","role":"assistant","content":"..."}
  ]
}
```

### HS 内部处理

1. 把 `messages` 拼成 transcript
2. 调 Hindsight `retain`
3. 让 Hindsight 从 transcript 中抽 facts

### 输出

```json
{
  "source_id": "doc_xxx"
}
```

### 说明

- `source_id` 就是后面 recall / show 用的出处 id
- 这版不生成 title/summary
- 这版不维护额外文档表

---

## 9.2 `POST /recall`

### 作用
用户发新消息时，用最近几轮上下文去找相关 facts。

### 输入

```json
{
  "messages": [
    {"role":"user","content":"..."},
    {"role":"assistant","content":"..."},
    {"role":"tool","content":"[工具调用]"},
    {"role":"user","content":"当前最新一句"}
  ],
  "limit": 8
}
```

### 最近窗口建议

默认：

- 最近 `6` 轮

不要整个会话。

这里的“1 轮”定义为：

- **1 个 user + 1 个 assistant = 1 轮**

工具调用不单独算轮，视为附着在最近 assistant 那一轮里。

### HS 内部处理

1. 把这几轮拼成 query context
2. 调 Hindsight `recall`
3. 返回 facts 和出处 id
4. 同时拼一段简短文本，方便直接注入当前 agent

### 输出

```json
{
  "text": "- fact 1 ... [source: doc_a]\n- fact 2 ... [source: doc_b]",
  "facts": [
    {
      "text": "fact 1 ...",
      "source_id": "doc_a"
    },
    {
      "text": "fact 2 ...",
      "source_id": "doc_b"
    }
  ]
}
```

### 说明

- `text` 给当前 agent 直接注入上下文
- `facts` 给程序侧继续点开 show
- 这版返回的是“事实注入包”，不是稳定文档目录

---

## 9.3 `POST /show`

### 作用
按出处 id 回原始会话历史。

### 输入

```json
{
  "source_ids": ["doc_a", "doc_b"]
}
```

### HS 内部处理

- 通过 `source_id` 回 Hindsight source document
- 取原始 transcript

### 输出

```json
{
  "text": "[doc_a]\nuser: ...\nassistant: ...",
  "items": [
    {
      "source_id": "doc_a",
      "messages": [
        {"ts":"...","role":"user","content":"..."},
        {"ts":"...","role":"assistant","content":"..."}
      ]
    }
  ]
}
```

### 说明

- facts 不是最终详情
- 最终详情永远回源到原始 transcript
- 这符合“fact 指向文档，再 show”

---

## 10. 三条交互流程

## 10.1 存

1. 用户明确说“记一下”或 agent 提醒值得记
2. Pi 扩展读取当前 session + `.hs.jsonl`
3. 用 checkpoint 切出“上次保存之后的新会话段”
4. 归一化成 `messages`
5. 调 HS `/save`
6. 成功后 append 一条新的 `hs_checkpoint`

## 10.2 读

1. 用户发新消息
2. Pi 扩展取最近窗口 `messages`
3. 调 HS `/recall`
4. 把返回的 `text` 注入当前 agent
5. 当前 agent 决定是否还要 `/show`

## 10.3 show

1. 当前 agent 看到某条 fact 需要细读
2. 用 `source_id` 调 `/show`
3. 回原始 transcript

---

## 11. 开发配置

当前实现目录：

- `hs/app.py`：FastAPI 三接口
- `hs/.env` / `hs/.env.example`：环境配置
- `hs/sidecar-format.md`：sidecar 说明
- `hs/runbook.md`：启动与 smoke 示例


V2 当前已知目标环境：

```env
HINDSIGHT_API_DATABASE_URL=postgresql://mefan:mefanpass@pgvector16.pod.dpanel.local:5432/hs
HINDSIGHT_API_DATABASE_SCHEMA=public

HINDSIGHT_API_LLM_PROVIDER=openai
HINDSIGHT_API_LLM_BASE_URL=http://127.0.0.1:7003/pi/v1
HINDSIGHT_API_LLM_API_KEY=hs
HINDSIGHT_API_LLM_MODEL=tl_g3f

HINDSIGHT_API_EMBEDDINGS_PROVIDER=openai
HINDSIGHT_API_EMBEDDINGS_OPENAI_BASE_URL=http://127.0.0.1:7003/Embedding/v1
HINDSIGHT_API_EMBEDDINGS_OPENAI_API_KEY=hs
HINDSIGHT_API_EMBEDDINGS_OPENAI_MODEL=emb2
HINDSIGHT_API_EMBEDDINGS_OPENAI_OUTPUT_DIMENSIONS=1536
HINDSIGHT_API_RERANKER_PROVIDER=rrf
```

说明：

- 数据库 `hs` 由 HS/Hindsight 使用，独立于别的系统。
- HS 不是跑 Docker 镜像，而是**直接用 Hindsight 代码**。
- 这版文档不要求配置 reranker；先跑通 retain / recall / show 主链路。

---

## 12. 这一版的价值与边界

## 12.1 价值

这版已经能提供：

- 完整上下文保存
- 时间点保留
- 用户/AI 角色保留
- 事实检索
- 事实回源
- 最小 checkpoint 持久化
- 不用整个会话反复发给模型

## 12.2 暂时没有的东西

这版还没有：

- 稳定标题
- 稳定概要
- 文档视图对象
- 工作文档版本化
- dream 产物层

这些都可以后加，但不应阻塞当前主链路。

---

## 13. 最终判断

V2 当前最合适的形态是：

- **Pi 扩展**：读 session jsonl、维护 `xxx.hs.jsonl`、切窗口、切保存段
- **HS 服务**：提供 `/save /recall /show`
- **Hindsight**：retain / recall / source 回源

最重要的 4 条原则：

1. **存 transcript block，不存单 fact**
2. **recall 用最近窗口，不用整段会话**
3. **checkpoint 存 entry id，不存轮数**
4. **HS 相关本地状态统一放在 `xxx.hs.jsonl` sidecar 文件里**

这版比先做 doc-view/title/summary 更稳，也更接近 Hindsight 的本性。