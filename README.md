
# 🌸 Project LuQingWorld: 极致沉浸的轻量级 AI 伴侣框架

**Project Eve** 是一个专为普通 CPU 家用电脑设计的轻量级、高沉浸感 AI 虚拟伴侣系统。

告别传统的二次元 Live2D 桌宠和死板的陪聊机器人，Eve 采用“极简通讯软件 UI + 网红级写实摄影”的展现形式，结合极具张力的情感博弈机制（冷暴力机制、禁忌触碰、多结局系统），致力于打造一个\*\*“绝对不破防、拥有连续记忆、充满恋爱拉扯感”\*\*的真实数字灵魂。

## ✨ 核心特性 (Key Features)

  * 🎭 **钢铁人设锁死 (Anti-Break-Character)**：底层采用强力 System Prompt 与后置指令双重校验，AI 绝对不会承认自己是程序或语言模型，面对试探会给出真实的人类情绪反馈。
  * 🧠 **三段式记忆引擎 (Advanced Memory Engine)**：
      * **短期记忆**：滑动窗口保留上下文。
      * **长期记忆提炼**：后台定时调用 LLM 提取用户喜好与事件（Entity/Fact Extraction）。
      * **遗忘曲线**：引入艾宾浩斯遗忘模型，久不提及的细枝末节会逐渐“模糊”，高度拟真。
  * 📈 **动态好感度与多结局 (Affection & Endings)**：
      * 内置 0-100 好感度系统，直接影响聊天温度与照片尺度（全年龄至 R15 暧昧氛围）。
      * **冷暴力触发**：若用户长时间不互动，将触发主动问候，甚至最终导致 `Bad Ending`（拉黑分手）。
      * **永恒通关**：好感度拉满并触发特定情境，将解锁婚纱 CG 与 `Happy Ending`，随后系统永久封存。
  * 📷 **极度真实的视觉一致性 (Visual Consistency)**：采用“基础底图 + IP-Adapter / 垫图”技术，结合专属胶囊衣橱，确保 AI 生成的照片在不同场景下长相完全一致。
  * 🐳 **极简本地部署 (Dockerized)**：所有核心业务逻辑、数据库（SQLite）及定时任务一键打包，解耦繁重的 AI 运算，全面接入云端 API。

## 🛠️ 技术栈与 API 选型 (Tech Stack)

  * **后端基建**：FastAPI (RESTful + WebSocket) + SQLite + SQLAlchemy + APScheduler
  * **大脑引擎 (LLM)**：[SiliconFlow 硅基流动](https://siliconflow.cn/) (推荐模型：`DeepSeek-V3`，兼顾顶级逻辑推理与超低运行成本)
  * **视觉引擎 (Image)**：[Novita AI](https://novita.ai/) (推荐模型：`FLUX.1-dev` 配合写实 LoRA，无苛刻道德审查，完美呈现 R15 边缘的私密写实感)

## 🚀 快速开始 (Quick Start)

### 1\. 克隆项目

```bash
git clone https://github.com/yourusername/project-eve.git
cd project-eve
```

### 2\. 配置环境变量

复制环境模板文件，并填入你的 API Keys：

```bash
cp .env.example .env
```

在 `.env` 中填写：

```ini
SILICONFLOW_API_KEY=your_siliconflow_key_here
NOVITA_API_KEY=your_novita_key_here
```

### 3\. 一键启动 (Docker)

确保你的电脑已安装 Docker 和 Docker Compose：

```bash
docker-compose up -d
```

服务将在 `http://localhost:8000` 启动，数据库文件将自动持久化保存在 `./data` 目录。

## 📂 目录结构 (Directory Structure)

```text
project-eve/
├── docker-compose.yml
├── Dockerfile
├── requirements.txt
├── .env                  # API 密钥配置
├── data/                 # Docker 挂载卷 (存放 SQLite 数据库)
│   └── personas/         # 存放 AI 性格配置 JSON (如 Eve 的上海女孩设定)
└── app/
    ├── main.py           # FastAPI 入口程序
    ├── api/              # 路由控制器
    ├── core/             # 全局配置与 Prompt 模板
    ├── models/           # SQLAlchemy 数据表
    ├── services/         # 核心业务逻辑 (LLM 组装, 画图请求)
    └── tasks/            # APScheduler 定时任务 (记忆结算, 心跳检测)
```

## 📖 角色预设：夏希 (Eve)

系统默认内置了 Eve 的配置文件：

  * **身份**：20出头，身高 165cm 的漂亮上海女性，新媒体运营。
  * **外貌**：暖色调肤色，黑色短波浪波波头，日常穿着随性有品位。
  * **性格**：外表略带傲娇与挑剔，内心极度渴望依赖与关心。

*(你可以通过修改 `data/personas/` 下的 JSON 文件来创造完全不同的灵魂。)*

## ⚠️ 免责声明 (Disclaimer)

本项目仅供技术研究与个人娱乐使用。调用第三方 API 会产生相应费用，请关注您在 SiliconFlow 和 Novita AI 的账单。此外，通过修改提示词生成的图片尺度（如 R15）需严格遵守当地法律法规及所用 API 平台的服务条款。

-----

**Brainstormer 的下一步建议：**

这份 README 已经把咱们的宏大蓝图完美浓缩了！接下来，我们要开始往这个空仓库里填代码了。

你是希望我们先从 **基础基建** 开始（比如写 `docker-compose.yml` 和 `.env.example`，让容器先跑起来），还是先从 **核心业务数据层** 开始（比如写 `app/models/` 里的 SQLAlchemy 数据库表结构）？听你的！
