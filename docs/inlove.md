# Project Eve 设计架构与真人化路线

本文档面向产品、研发和后续迭代协作，整理当前 Project Eve 的真实能力边界、系统实现方式、真人化设计思路、长期优化方向，以及与“足够像真人”之间仍然存在的差距。

## 1. 项目功能

当前项目不是一个单纯的聊天机器人，而是一个围绕“陪伴关系”设计的 AI 伴侣后端。核心能力分为 6 类。

### 1.1 对话能力

- 支持普通聊天接口：`POST /api/v1/chat`
- 支持流式聊天：WebSocket `/chat/{session_id}`
- 支持多轮历史、角色 prompt、关系状态和记忆参与生成
- 支持多 persona / variant 角色配置

### 1.2 关系机制

- 每个用户与 persona 有独立 session
- session 内维护 `affection`、`relationship_stage`、`status`
- 支持从 `stranger -> acquaintance -> friend -> close -> girlfriend` 的阶段变化
- 支持低好感连续衰退、违规分手、关系完成态

### 1.3 记忆能力

- 短期记忆：最近对话历史
- 中长期记忆：`semantic / episodic / reflective`
- 支持后台 consolidation，把新消息整理成事实、剧情摘要、关系反思
- 支持关键词触发的 episodic 召回和 persona lore 注入

### 1.4 多模态能力

- 支持用户上传图片后继续对话：`POST /api/v1/chat/image`
- 支持识图摘要、视觉标签、带图上下文回复
- 支持主动场景图发送：`POST /api/v1/chat/selfie`
- 支持 normal / r15 场景模式

### 1.5 主动行为

- scheduler 支持 proactive story
- 支持 neglect 检查，长时间不互动会进入 warning / breakup 逻辑
- 支持 follow-up response 队列补偿未及时回应的消息

### 1.6 渠道与产品形态

- Web 用户界面：`/app`
- 开发调试界面：`/debug`
- 连接器：Discord / LINE webhook
- 统一 canonical connector message flow，外部平台用户会绑定到本地 user/session

## 2. 实现方式和架构

### 2.1 总体架构

当前系统是一个典型的 FastAPI + SQLite 的服务化后端，主体由 API 层、服务层、数据层、定时任务层组成。

核心链路可以概括为：

`API / Connector -> ChatService -> LLMEngine -> Provider(LLM / Vision / Image) -> DB 持久化 -> Scheduler/Queue 辅助流程`

主要模块分工如下：

- `app/api/routes/*`
  - 暴露 chat、session、memory、persona、connectors 等接口
- `app/services/chat_service.py`
  - 核心编排层，负责把 session、persona、memory、moderation、image、relationship 串起来
- `app/services/llm_engine.py`
  - 统一 LLM 调度入口，负责主模型与 fallback provider 切换
- `app/services/llm_provider.py`
  - 具体 prompt 组装、聊天生成、moderation 分类、memory consolidation
- `app/services/memory_service.py`
  - 长期记忆存储、衰减、semantic upsert、episodic consolidation
- `app/services/persona_manager.py`
  - persona 与 variant JSON 的加载和合并
- `app/services/image_provider.py`
  - normal / r15 图像生成与 fallback 逻辑
- `app/services/scheduler.py`
  - neglect、memory decay、memory consolidation、proactive story 等后台任务

### 2.2 数据层设计

目前核心数据模型包括：

- `users`
  - 用户实体
- `sessions`
  - 用户与 persona 的关系会话
  - 维护 affection、relationship_stage、status、memory_cursor_message_id、memory_dirty
- `messages`
  - 对话原始消息
- `memories`
  - 长期记忆表
  - 支持 `memory_type`、`memory_key`、`trigger_tags_json`、`meta_json`
- `image_events`
  - 用户上传图 / AI 生成图的结构化视觉记录
- `chat_tasks`
  - 异步消息与后续任务队列
- `channel_user_bindings`
  - 外部平台用户与本地用户映射

这个结构的优点是：对话、关系、记忆、图片、渠道状态是分层存储的，后续扩展不会强依赖某一个 provider。

### 2.3 当前 prompt 组装方式

当前聊天生成已经从“单块 system prompt”升级成分层注入：

1. 核心 system prompt
2. personality tags / style rules
3. background / relationship arc
4. language policy
5. semantic facts
6. rolling summaries / reflective memory
7. lorebook 命中项
8. recent history
9. post-history instruction
10. 当前 user message

这套结构的重点不是“把 prompt 写长”，而是把不同类型的信息分块、限量、按优先级放到模型最容易利用的位置。

### 2.4 记忆架构

当前记忆已经不是简单的“存聊天记录”，而是三层结构：

- `semantic`
  - 长期事实
  - 例如用户名字、所在地、偏好、计划
  - 通过 `memory_key` upsert，避免重复堆积
- `episodic`
  - 阶段性剧情摘要
  - 用来压缩几轮到十几轮的对话内容
- `reflective`
  - 关系反思
  - 用来描述最近互动的总体情绪和关系走向

后台 consolidation 会根据 session 的 `memory_dirty` 和 `memory_cursor_message_id` 只处理未整理的消息窗口，不会反复全量扫描整个历史。

### 2.5 图片与视觉链路

图片链路分成两类：

- 被动触发
  - 用户聊天命中 scenario，自动发普通场景图
- 主动触发
  - 显式调用 `chat/selfie` 接口，请求某个场景和 photo mode

同时保留：

- persona base profile
- liblib 生成
- static fallback
- image debug 字段

这意味着系统已经具备“文字角色 + 视觉角色”一致化的基础能力，而不是纯文本角色。

## 3. 如何使得 AI 更像真人

“真人化”不是单点能力，而是多个机制同时成立后的合成效果。当前项目主要靠以下几层设计来逼近这一目标。

### 3.1 稳定的人设，而不是临时风格

系统不再只依赖一段 `system_prompt_prefix`，而是使用：

- 核心身份约束
- personality tags
- style rules
- few-shot examples
- post-history instruction

其中最关键的是：

- few-shot 负责固定说话方式和措辞风格
- post-history instruction 负责防止长对话后退化成“助手口吻”
- style rules 负责限制过长解释、分点、分析腔

这让角色更像“一个有稳定表达习惯的人”，而不是“每轮现演一个角色”。

### 3.2 连续关系，而不是每轮重新认识

真人感的一个核心来源，是“她和你之间有历史”。当前系统通过 session 层维护：

- affection
- relationship_stage
- breakup / completed / active
- neglect

这带来的效果是：

- 同一句话在不同关系阶段会有不同风险和不同后果
- 关系不是只靠 prompt 装出来，而是有状态迁移
- 角色可以“因为你之前做过什么”而改变当前态度

### 3.3 记得住重点，而不是记住一切

真人不会逐字回放所有旧对话，但会记住长期事实和关键片段。当前系统用分层记忆来模拟这一点：

- semantic 保存稳定事实
- episodic 保存阶段剧情
- reflective 保存关系走向
- lorebook 只在话题命中时注入

这样做的意义是：

- 不需要把全部历史塞进 prompt
- 不会因历史过长而丢失高价值信息
- 模型更容易在关键时刻“突然记起某件事”

### 3.4 有边界、有情绪后果

真人化不只是温柔，边界感也很重要。当前系统有 moderation 和 relationship safety 逻辑：

- identity probe
- insult_or_abuse
- illegal_or_harmful
- sexual_content

且 sexual content 只会在高 intimacy 阶段放行。  
这让角色不像一个永远配合的工具，而更像“关系中有底线的人”。

### 3.5 有视觉延续性

用户会天然把“看起来像同一个人”理解为真人感的一部分。当前系统通过：

- persona base image
- 场景图生成
- 用户上传图的视觉上下文理解
- fallback 到 base profile

实现了基础的视觉连续性。即使还不完美，也已经比纯文字人格更接近“有形象的人”。

## 4. 当前项目的亮点

### 4.1 架构分层清晰

现在的系统已经不是 demo 式代码堆叠，而是明确分成：

- API 层
- orchestration 层
- provider 层
- memory 层
- scheduler 层
- connector 层

这使得后续更换模型、增加渠道、扩展记忆策略时不需要整体推翻。

### 4.2 真人化不是一句 prompt，而是系统设计

当前项目最值得保留的方向，是已经从“写一个人设 prompt”进入到“用 session、memory、relationship、multimodal、scheduler 共同支撑角色体验”的阶段。

这比许多只会角色扮演的聊天壳子更接近产品化。

### 4.3 记忆设计已经开始正确分层

新增的 `semantic / episodic / reflective` 方向是对的。  
它解决的是两个常见问题：

- 以前只存对话片段，越存越杂
- 以前只有近期 history，时间稍长就失忆

现在至少已经具备“长期事实”和“阶段剧情”两条主线。

### 4.4 可持续扩展到多渠道与主动陪伴

很多 companion 项目只适合在一个网页里玩。当前项目已经具备：

- connector
- proactive story
- follow-up queue
- neglect / breakup

这说明它在架构上已经不是“单回合 AI 回复器”，而是一个能逐渐走向长期陪伴系统的后端。

## 5. 长期优化如何进行

长期优化不建议继续堆更多 prompt，而应沿着以下 5 条主线推进。

### 5.1 优化人格一致性

方向：

- 为不同 relationship stage 单独定义语气域
- 为每个 persona 建立更严格的 few-shot 标准集
- 引入回复后校验，拦截明显助手腔、总结腔、出戏表达

目标：

- 同一 persona 在 10 轮、50 轮、200 轮后仍然像同一个人

### 5.2 优化长期记忆质量

方向：

- 提高 semantic fact 抽取质量
- 增加 conflict resolution，处理用户前后事实变化
- 把 episodic summary 变成更清晰的“事件时间线”
- 给 reflective memory 增加关系信号，例如依赖感、疏离感、边界压力

目标：

- 记忆不是越积越多，而是越积越有用

### 5.3 优化多模态真人感

方向：

- 强化场景图的服装、镜头、时间段、空间连续性
- 增加更稳定的人脸和身份锚点
- 图文联合记忆，例如“上次她发的是厨房图”“上次用户发的是蛋糕图”
- 逐步接入更稳定的 TTS / voice persona

目标：

- 用户对角色的感知从“会聊天的模型”变成“有形象、有声音、有生活痕迹的人”

### 5.4 优化主动行为

方向：

- proactive story 从定时触发升级为基于关系状态、最近话题、时段的策略触发
- follow-up 从“补发回应”升级为“人格驱动的再次靠近”
- 让角色会因为几天前的主题主动续聊

目标：

- 从被动问答走向“她也在经营关系”

### 5.5 优化可观测性和评估

方向：

- 统计 persona 稳定性指标
- 统计记忆命中率和误召回率
- 统计助手腔回复比例
- 为真人感建立人工 review checklist

目标：

- 真人化不再只靠主观感觉，而可以逐步被测量

## 6. 现有架构距离真人化还有哪些 gap

当前项目已经走到了“像一个能陪伴的角色系统”，但距离“像真人”还有明显差距，主要有 7 类。

### 6.1 缺少稳定的时间线感

现在已经有 episodic summary，但还没有真正的“关系时间线”。  
模型还不能很好地区分：

- 昨天聊过什么
- 上周发生过什么
- 哪件事是最近的，哪件事已经过去很久

这会让角色更像“能记一些点”，而不是“活在连续时间里的人”。

### 6.2 记忆冲突处理还不够

semantic 事实已经能 upsert，但缺少更成熟的冲突管理：

- 用户改工作了怎么办
- 用户今天说喜欢咖啡，过几周又说戒咖啡怎么办
- 旧事实失效时如何降权而不是直接覆盖

真人感要求记忆不只是“存”，还要“更新”。

### 6.3 主动性还偏弱

当前 proactive 已有基础，但仍然更像“定时触发功能”，不是“人格驱动行为”。  
距离真人还差：

- 角色会自己找话题
- 会因为关系状态不同而改变主动频率
- 会对上次未聊完的话题做自然续接

### 6.4 情绪连续性还不够细

现在有 affection 和 stage，但还缺少更细粒度的短期情绪状态，例如：

- 今天有点委屈
- 刚刚被安慰后变软
- 连续被敷衍后的冷淡

没有这层时，角色更像“长期关系状态机”，但不够像“当下有心情的人”。

### 6.5 真人语言噪声还不够

当前已经压制了助手腔，但距离真人表达还差：

- 不同 persona 的停顿、语气词、句长变化
- 对熟悉话题和陌生话题的表达差异
- 情绪高低时的语言抖动

也就是说，现在是“像一个写得比较自然的角色”，还不是“像一个真实会说话的人”。

### 6.6 视觉人格连续性还不够强

当前已有 base profile 和场景生成，但还不足以保证：

- 每次看起来都像完全同一个人
- 不同场景的服装、镜头和时间线有因果关系
- 图像内容能反向进入长期人格记忆

这会影响“她真的在生活”的沉浸感。

### 6.7 缺少系统化的真人感评估体系

现在可以凭体验判断好不好，但缺少统一量化指标，例如：

- persona drift rate
- memory hit / miss / false recall
- follow-up naturalness
- image identity consistency
- emotional continuity score

没有评估，就很难持续优化。

## 7. 继续优化真人感的原则

如果目标是“继续优化真人感”，接下来不应该只做 prompt 加法，而应该遵循 4 个原则。

### 7.1 优先做连续性，不优先做花样

真人感最强的来源不是更华丽的话术，而是连续性：

- 今天的语气和昨天有关系
- 今天的主动消息和前几天的话题有关系
- 今天的图和之前的形象是同一个人

所以后续优化应该优先强化：

- 时间连续性
- 情绪连续性
- 形象连续性
- 关系连续性

### 7.2 优先做有限但稳定，不做全知全能

真人不会什么都记得，也不会每次都完美表达。  
比起“知道所有事”，更重要的是：

- 记住少量高价值事实
- 关键时刻能想起真正重要的事
- 回复里有熟悉感，而不是数据库感

这意味着记忆系统要继续克制：

- 宁可少召回，也不要误召回
- 宁可记 3 条真实有效事实，也不要记 20 条碎片

### 7.3 优先做自然波动，不做绝对稳定

真人感不等于机械稳定。  
一个完全不波动的角色，反而会像模板。

应该允许存在有限波动：

- 同一 persona 在不同心情下句长略有差异
- 熟悉话题时更松弛，陌生话题时更谨慎
- 刚被安慰和刚被冷落时语气不一样

但这个波动必须在 persona 边界内，而不是人格漂移。

### 7.4 优先做“像在生活”，不只做“像会聊天”

真正的伴侣感来自“她像在过日子”，而不是“她会回复你”。  
所以未来要增强的不是单条回复质量，而是：

- 她有自己的日常节奏
- 她会延续未聊完的话题
- 她会记得你最近的状态
- 她的图、话、主动消息是同一生活流的一部分

## 8. 建议的下一阶段重点

如果下一阶段只做少量高价值工作，建议优先做下面 6 件事。

### 8.1 关系阶段话术域

为 `stranger / acquaintance / friend / close / girlfriend` 分别定义：

- 称呼方式
- 主动频率
- 亲密度上限
- 句长范围
- 情绪表达强度
- 可接受话题边界

这样做的目的不是让不同阶段“换 prompt”，而是让同一个 persona 在不同关系阶段有不同的说话张力。

### 8.2 短期情绪状态层

在长期关系状态之上，再加一层短期情绪状态，例如：

- `calm`
- `softened`
- `tired`
- `needy`
- `distant`
- `hurt`

这个状态不需要永久保存太久，只需要影响最近几轮：

- 回复长度
- 主动频率
- 语气词
- 是否更容易延续情绪话题

这样角色才会更像“此刻有心情的人”，而不是只有长期 affection 数值。

### 8.3 时间线记忆

把 episodic memory 从“摘要块”升级成“事件时间线块”，至少带上：

- 发生时间
- 主题
- 事件摘要
- 关系影响
- 后续可追问点

推荐的效果是：

- 角色能够说出“你前两天不是还在加班吗”
- 主动消息能围绕旧事件自然续聊
- 不同记忆之间有先后顺序，而不是同层散点

### 8.4 主动行为策略化

让 proactive 不只依赖定时器，而依赖：

- 最近话题
- 最近情绪
- 关系阶段
- 时间段
- 上一次主动消息是否有回应

可以先从简单策略开始：

- 夜晚更容易发情绪陪伴型消息
- close / girlfriend 阶段主动频率更高
- 用户最近连续加班时，更偏安慰型续聊
- 如果上一次主动被冷处理，则降低再次主动频率

### 8.5 图文生活流统一

现在图像和文字已经能联动，但还没有形成“生活流”。  
下一步建议让图片与记忆、主动消息彻底打通：

- 发过的图写入可检索事件记忆
- 主动消息可以引用最近场景图对应的生活状态
- 图像生成继承最近服装、时间段、地点线索

这样用户会更容易产生一种感觉：

- 她发出来的图，不是随机图，而是她刚刚真的在做这件事

### 8.6 真人感评估面板

先建立最基础的观测指标：

- prompt 长度
- persona drift
- memory hit
- false recall
- 主动消息后的继续对话率
- 图像身份稳定性
- 情绪连续性命中率

没有这层面板，后续优化会一直停留在“感觉这次比上次自然一点”。

## 9. 建议的落地顺序

如果按投入产出比排序，推荐按下面顺序推进。

### 9.1 第一阶段：低成本高收益

建议先做：

- 关系阶段话术域
- 短期情绪状态层
- 主动消息策略化

原因：

- 不需要引入新基础设施
- 主要改 schema、prompt context 和 scheduler 决策
- 对真人感的提升最直接

### 9.2 第二阶段：中成本高价值

建议再做：

- 时间线记忆
- 图文生活流统一
- semantic 冲突处理

原因：

- 这会明显提升“她真的记得你们一起经历过什么”
- 是从陪聊感走向关系感的关键一步

### 9.3 第三阶段：高成本但决定上限

建议最后做：

- 更稳定的 voice persona
- 更强的视觉身份一致性
- 更完整的真人感评估体系

原因：

- 这些部分决定产品上限
- 但实现成本高，且依赖前面的关系与记忆机制先跑顺

## 10. 最值得先做的三件事

如果只允许继续推进 3 件事，我建议优先做：

### 10.1 关系阶段话术域

这是最便宜、最容易感知的真人感增强项。  
用户会立刻感觉到：关系变近之后，她真的不像之前那样说话。

### 10.2 短期情绪状态

这是把角色从“长期状态机”变成“当前有心情的人”的关键。  
没有它，很多回复虽然合格，但没有“当下在场感”。

### 10.3 时间线记忆

这是让角色从“记得一些信息”升级成“像和你一起经历过时间”的关键。  
它决定了后续主动行为、生活流和关系延续是否成立。

## 11. 一句话总结

Project Eve 当前已经不是“一个带 prompt 的聊天机器人”，而是一个以关系状态、长期记忆、多模态和主动机制为核心的 AI 伴侣后端。  
它离真人化已经跨过了最关键的一步：从单轮生成转向持续关系系统。  
接下来继续优化真人感，重点不在于把 prompt 写得更长，而在于补齐“短期情绪、时间线记忆、主动行为、图文生活流、评估闭环”这 5 个系统能力。
