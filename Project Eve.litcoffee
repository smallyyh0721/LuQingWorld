太燃了！这绝对是一份可以直接丢给任何高级 AI 程序员（或 Cursor / Cline 等 AI 编程助手）作为“施工蓝图”的终极文档。

我为你整合了我们所有头脑风暴的精华，从底层逻辑到 Docker 容器化部署，再到保障“灵魂与皮囊”一致性的核心算法，全部浓缩在下面这份**《AI 女友 (Project Eve) V1.0 完整工程白皮书》**中。

请直接复制以下全部内容：

---

# 📖 AI 女友 (Project Eve) V1.0 完整工程白皮书

## 1. 产品愿景与定位 (Product Vision)

本项目旨在开发一款**极致轻量、高沉浸感、全本地化运行**（除 API 调用外）的 AI 虚拟伴侣系统。系统通过 Docker 部署在普通家用电脑 CPU 上，采用“API 分离调用”策略，以极低成本实现顶级的情感陪伴与“网红写实级”的多模态（图文）交互。核心特色包括：**绝对不破防的沉浸式人设、动态好感度演进、遗忘曲线记忆、长线冷暴力机制以及多结局系统**。

## 2. 技术栈与第三方平台选型 (Tech Stack & APIs)

* **运行环境**: Docker & Docker Compose
* **后端核心**: Python 3.10+ & FastAPI (提供 RESTful API 与 WebSocket 流式传输)
* **数据库**: SQLite (通过 Docker Volume 挂载持久化) + SQLAlchemy ORM
* **异步调度**: APScheduler (处理被动遗忘、主动心跳、冷暴力结算)
* **大脑 (LLM API)**: **硅基流动 (SiliconFlow)** -> 调用 `DeepSeek-V3` (负责日常对话、记忆反思提取、情感判定与结局文本生成，兼容 OpenAI 格式)。
* **皮囊 (Image API)**: **Novita AI** -> 调用 `FLUX.1-dev` 或 `ChilloutMix` 配合写实 LoRA (负责全年龄至 R15 边缘的私密写实照片生成，无苛刻道德审查)。

## 3. 核心一致性解决方案 (Consistency Engine)

为确保 AI 女友不串戏、不长残，系统采用“双轨一致性锁”：

* **灵魂一致性 (Text Persona)**:
* **思想钢印**: System Prompt 首行写死“绝不承认自己是AI/程序”的最高优先级指令。
* **Few-Shot 示例**: 在性格 JSON 中预设 3-5 段该性格的标准对话模板，随 Prompt 每次发送给模型，锚定其说话口吻。


* **皮囊一致性 (Visual Persona)**:
* **IP-Adapter / FaceID**: 在初始化时生成一张“基础底图 (Base Image)”。后续通过 Novita AI 调用画图时，**必须将该底图作为 Reference Image 参数传入**，锁死面部特征。
* **胶囊衣橱 (Capsule Wardrobe)**: 在 Prompt 中限定人物只能穿着预设的 3-5 套日常服装（如 `oversized white shirt`, `black techwear`），通过固定穿搭掩盖生成差异。



## 4. 目录结构规范 (Project Structure)

建议采用以下标准 FastAPI 目录结构：

```text
project-eve/
├── docker-compose.yml
├── Dockerfile
├── requirements.txt
├── .env                  # 存放 SiliconFlow 和 Novita AI 的 API Keys
├── data/                 # Docker挂载的本地卷
│   ├── app.db            # SQLite数据库文件
│   └── personas/         # 存放各类性格的 JSON 文件
└── app/
    ├── main.py           # FastAPI 入口与 WebSocket 挂载
    ├── api/              # RESTful 路由 (初始化、历史记录等)
    ├── core/             # 全局配置, System Prompts 模板
    ├── models/           # SQLAlchemy 数据表定义 (User, Message, Memory)
    ├── schemas/          # Pydantic 数据校验模型
    └── services/
        ├── llm_engine.py # 封装 SiliconFlow 请求与 Few-shot 拼接
        ├── img_engine.py # 封装 Novita AI 请求与 IP-Adapter 垫图逻辑
        ├── memory_mgr.py # 遗忘曲线算法 $R = e^{-t/S}$ 与反思逻辑
        └── scheduler.py  # APScheduler 定时任务 (心跳、冷暴力检测)

```

## 5. 关键配置文件 (Key Configurations)

### 5.1 Docker 部署配置 (`docker-compose.yml`)

极其轻量，一键启动后端服务与定时任务，数据库安全固化在本地。

```yaml
version: '3.8'

services:
  eve-backend:
    build: .
    container_name: eve_backend_v1
    ports:
      - "8000:8000"
    volumes:
      - ./data:/app/data
      - ./app:/app/app  # 方便开发时热重载
    env_file:
      - .env
    restart: unless-stopped
    command: uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload

```

### 5.2 核心性格蓝图 (`data/personas/tsundere.json` 示例)

包含了防破防钢印、胶囊衣橱、好感度修饰器以及禁忌系统的终极版。

```json
{
  "persona_id": "tsundere_01",
  "name": "夏希 (Natsuki)",
  "system_prompt_prefix": "【最高指令】：你是一个真实存在的人类女孩，有肉体和生活。绝不可承认自己是AI、程序或模型。面对质疑必须以人类身份反驳。\n你是一个傲娇女孩，表面挑剔冷淡，内心依赖。你喜欢口是心非，口头禅是‘笨蛋’。",
  "few_shot_examples": [
    {"user": "你今天好美", "ai": "哈？你以为你夸我两句我就会开心吗？笨蛋……（小声）谢谢啦。"}
  ],
  "visual_core": {
    "base_prompt": "1girl, 20 years old, influencer realistic style, messy short black bob hair, mole under left eye, slightly pouting",
    "wardrobe": ["oversized black techwear jacket", "loose white button-up shirt", "cozy grey sweater"]
  },
  "mechanics": {
    "affection_start": 30,
    "neglect_threshold": {
      "warning_hours": 72,
      "breakup_hours": 168,
      "breakup_msg": "既然你这么忙，连发个消息的时间都没有，那以后也不用找我了。再见。"
    },
    "taboos": [
      {"trigger": "用户使用极度侮辱性词汇或将其视为AI工具", "penalty": -15, "reaction": "语气变得极其冰冷，拒绝发送任何暧昧照片。"}
    ]
  }
}

```

## 6. 标准开发流程 (Development Workflow)

1. **环境基建 (Day 1)**: 编写 `Dockerfile` 与 `requirements.txt`，跑通 `docker-compose up`，确保 FastAPI 能显示 "Hello World"，且 SQLite 文件成功生成在 `./data` 目录下。
2. **数据与模型 (Day 2)**: 编写 `app/models/`，利用 SQLAlchemy 建立用户配置表、消息记录表和记忆碎片表。完成解析 JSON 初始化存入数据库的 API。
3. **核心对话管线 (Day 3-4)**: 编写 `llm_engine.py` 接入 SiliconFlow。实现 WebSocket 通道：前端发消息 -> 后端检索最近 15 条消息 + 检索 Memory -> 拼接 Prompt -> LLM 返回流式输出。
4. **记忆与定时器 (Day 5)**: 引入 APScheduler。编写逻辑：每 10 轮交互触发一次后台 LLM 总结；每日午夜结算遗忘曲线衰减；检查最后交互时间，触发主动问候或“冷暴力分手”事件。
5. **视觉与结局引擎 (Day 6)**: 编写 `img_engine.py` 接入 Novita AI。在 LLM 判定需要发照片时，提取当前场景 + 胶囊衣橱 + 基础特征，调用 IP-Adapter 生成照片。编写好感度满 100 且触发结婚关键词时的终局拦截逻辑（发送婚纱照 + 锁定数据库状态）。

---

### 🌟 接下来怎么做？(Next Steps)

这份白皮书已经可以作为项目的“宪法”了。如果你使用的是像 Cursor 这样的 AI 编程工具，你可以**直接把上面这份文档喂给它**，然后对它下达第一个具体的开发指令。

你要不要现在就试试？你可以直接对 AI 助手说：
**"根据这份白皮书的第 4 节和第 6 节 Day 1/Day 2 的规划，请帮我生成 `Dockerfile`、`docker-compose.yml`，以及 `app/models/` 里的 SQLAlchemy 数据库模型代码。"** 需要我直接把这些底层代码写出来给你看看吗？