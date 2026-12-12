<div align="center">

# 伴学空间 · Companion Space

**把自己的教材和课件带进一对一 AI 课堂，从没看懂的那一页开始。**

[**在线试课**](https://johnson-durui.github.io/Companion-Space/demo/)　·　[看 86 秒双语短片](https://johnson-durui.github.io/Companion-Space/film/?play=1)　·　[下载可编辑课件](docs/demo/assets/lesson.pptx)　·　[本地运行](#本地运行)　·　[English](README.en.md)

[![播放《光的另一端》。两人站在云海之上的山脊，望向天文台和星空。](docs/film/light-zh.webp)](https://johnson-durui.github.io/Companion-Space/film/?play=1)

</div>

## 光的另一端

水里的铅笔为什么看起来像折断了？跟着这个问题，从书桌走到显微镜、星空和海底光缆。86 秒短片提供中英文版本，片尾与 19 位导师见面。**不管你想学什么，我们都陪着你。**

[动手试折射与光谱](https://johnson-durui.github.io/Companion-Space/film/#experiment) · [短片制作与素材署名](https://johnson-durui.github.io/Companion-Space/film/#credits)

## 一杯水里的物理课

[重看原版 38 秒热学短片《一杯水里的物理课》](https://johnson-durui.github.io/Companion-Space/film/one-cup.html)

**水温没变，热量还在流动吗？** 加热板一直开着，杯口还在冒热气。假设水每秒吸收 60 焦耳的热量，又散出 60 焦耳，温度计的读数就能保持不变。把散热风阀再开大一点，曲线会怎么走？

先听导师讲解，再接手控温实验。配套的六页 PowerPoint 可以直接修改问题、公式和讲者备注。

## 试试示范课里的控温实验

[打开互动示范课](https://johnson-durui.github.io/Companion-Space/demo/)，无需安装或 API Key。课程内容已预先生成，白板、实验和答题都可以自己操作。

1. **看课件。** 点「请老师讲这一页」，从杯底的热源看到杯口的散热。切换到「卡片精讲」，可以逐条回看。
2. **改参数。** 打开[函数白板](https://johnson-durui.github.io/Companion-Space/demo/#board)，把「阻尼比」从 0.30 调至 1.00，观察摆锤还会不会越过中点。
3. **接手控温。** [控温实验](https://johnson-durui.github.io/Companion-Space/demo/#game-world)从 76°C 开始。试着让它连续三步保持在 42–62°C 之间。

<details>
<summary>看看怎样把水温从 76°C 降到 56°C</summary>

在「热负荷动态平衡台」的导学关，点两次「微调散热风阀」，接着点两次「开启恒温补偿」。温度依次为 **76 → 68 → 60 → 58 → 56°C**，最后三步都在绿色区域内。

风阀标着 −12°C，为什么第一步只降了 8°C？因为这一关的热源每步还会让温度上升 4°C。下一关的热源更强，试试同样的操作还管不管用。

</details>

示范课可在 7 位导师之间切换，也能浏览 [19 位原创导师](docs/images/all-19-tutors-roster.jpg)。切换到[机器人启蒙课](https://johnson-durui.github.io/Companion-Space/demo/#robotics)，还可以用 40 分钟完成[15 个互动环节](content/courses/robotics-intro-40min/README.md)。

## 用自己的资料上课

伴学空间是运行在个人电脑上的单用户应用，内置 19 位原创 AI 导师。连接模型后，打开「课程」→「新建课程」→「创建并导入资料」。先导入一份讲义，等课程地图生成，再决定这次想学哪一节。

| 本地课堂 · 逐页讲解 | 本地课堂 · 互动实验 |
| :---: | :---: |
| [![课堂中的导师、课件高亮与缩略图](docs/images/ppt-classroom-showcase.png)](docs/images/ppt-classroom-showcase.png) | [![热控实验的三块联动仪表与调节操作](docs/images/game-world-showcase.png)](docs/images/game-world-showcase.png) |

| 你想做什么 | 可以这样用 |
| --- | --- |
| 梳理一门课 | 导入 PDF、PPTX、DOCX、Markdown、纯文本或图片。在[课程地图](docs/images/course-map-showcase.png)里找知识点，回到教材原页核对出处。导入真题后还可以查看考点分布。 |
| 听懂某一步 | 选一位导师，逐页看课件，或在[交互白板](docs/images/classroom-showcase.png)上跟着推导。哪一行卡住了，就点「从这一行开始没跟上」。 |
| 练一道题 | 在[「问一题」](docs/images/solve-showcase.png)贴上题目或截图，按步骤练习。读教材时也可以在[伴读页](docs/images/reader-showcase.png)选中原文提问。 |
| 第二天接着学 | 把板书整理成[笔记](docs/images/notes-showcase.png)，将易错点做成卡片。FSRS 根据作答安排复习，[「今天」](docs/images/today-showcase.png)列出到期卡片和下一节课。 |

手边没有教材？可以从[七组原创练习材料](content/sample-course/representative/README.md)里挑一组导入。课堂里的[互动场景](docs/images/game-world-5-styles.png)、[随堂小游戏](docs/images/minigames-showcase.png)和语音功能取决于课程内容、模型能力及已安装的素材。

## 本地运行

**要体验本页展示的课堂，请使用与本页配套的源码。** [Windows x64 便携版 v1.0.0](https://github.com/Johnson-Durui/Companion-Space/releases/tag/v1.0.0) 是较早的版本，包含 6 位导师。解压后双击 `start.bat` 即可运行，功能与当前源码有差异。

### 从源码启动

准备 Git、Python 3.12 或更高版本、Node.js 24。首次启动需要联网安装依赖并构建前端。仓库包含课堂媒体，下载可能需要一些时间。

```sh
git clone --depth 1 https://github.com/Johnson-Durui/Companion-Space.git
cd Companion-Space
```

| 系统 | 在仓库根目录运行 |
| --- | --- |
| Windows PowerShell | `.\start.bat` |
| macOS 或 Linux | `sh ./start.sh` |

浏览器打开 [127.0.0.1:8000](http://127.0.0.1:8000/) 后，可以先在[欢迎页](docs/images/welcome-showcase.png)点「进入示范课」。保留启动窗口，结束时按 `Ctrl+C`。

### 连接 AI 服务

在欢迎页或「设置」中打开[「连接 AI 服务」](docs/images/ai-connect-showcase.png)。按现有环境选一种方式。

- **已登录的命令行工具**　扫描本机环境，复用 Codex、Claude Code、Gemini CLI、Copilot CLI 或 Antigravity 中可用的登录。实际权限和用量由相应服务决定。
- **本地模型**　启动 Ollama 或 LM Studio，加载模型后，在设置里选择服务和模型。
- **云端 API**　选择服务商，填写密钥，点「保存并测试」。连接测试会发送真实请求，可能产生费用。

讲课、读资料、校验题目和识别图片可以分别指定模型。若文字对话能用，读图却失败，先检查图片识别是否绑定了支持视觉输入的模型。语音合成和语音识别也可单独配置。

<details>
<summary>手机上课、离线启动与常见启动问题</summary>

- **同一 Wi-Fi 上课**　在可信局域网使用 `.\start.bat --mobile` 或 `sh ./start.sh --mobile`，按[配对页](docs/images/mobile-connect-showcase.png)提示连接[手机课堂](docs/images/mobile-classroom-showcase.png)。手机浏览器通常需要受信任的 HTTPS 才能使用麦克风，也可以打字回答。
- **Windows 离线模式**　提前准备好依赖、前端构建和本地模型，再运行 `.\start.bat --offline`。云端接口和依赖联网的订阅在离线时不可用。
- **端口被占用**　在启动命令后加 `--port 8001`，浏览器访问 `http://127.0.0.1:8001/`。
- **Python 依赖下载慢**　可加 `--mirror cn` 使用清华 PyPI 镜像。

</details>

<details>
<summary>用 Docker Compose 运行</summary>

在已安装 Docker Compose 的电脑上，从仓库根目录执行以下命令。等服务启动后再检查健康状态。

```sh
docker compose up --build -d
curl http://127.0.0.1:8000/healthz
```

默认仅在本机 `8000` 端口提供服务，数据保存在挂载到 `/data` 的 `companion_data` 卷中。容器不会自动继承宿主机的命令行登录。用 `docker compose down` 停止服务并保留数据卷。

</details>

## 数据与隐私

课程资料、学习记录和加密凭据默认保存在本机的 `storage/`，可用 `COMPANION_DATA_DIR` 指定其他目录。Windows 下请先关闭应用，再用 `课程备份与恢复.bat` 打包课程。备份可能含私人资料，请妥善保管。

**选择模型时也在选择数据去向。** 使用云端服务或联网的命令行工具时，相关资料片段、提问、图片或语音可能发往你配置的服务商。处理敏感资料前，请先检查各项服务的配置。AI 讲解也可能出错，重要结论请回到原文核对。

[隐私与数据](docs/privacy-and-data.md) · [安全模型](docs/security-model.md) · [教学与内容安全](docs/safety-policy.md) · [私下报告安全问题](SECURITY.md)

## 开发与贡献

[React 前端](apps/web/) 和 [FastAPI 后端](services/api/) 共用一个本地服务，学习记录存入 SQLite。[交互白板](packages/board/)、[导师渲染](packages/avatar-engine/)和 [API 客户端](packages/api-client/) 是独立包。想制作自己的导师，参阅 [`.tutorpack` 工具](tools/tutorpack/README.md)与[本地 GPU 形象驱动](sidecars/local-gpu-avatar/README.md)。

[贡献指南](CONTRIBUTING.md) · [提交问题](https://github.com/Johnson-Durui/Companion-Space/issues) · [测试与构建](https://github.com/Johnson-Durui/Companion-Space/actions/workflows/ci.yml) · [更新日志](CHANGELOG.md)

源代码采用 [Apache-2.0](LICENSE)，部分学习功能的设计参考了 [DeepTutor](https://github.com/HKUDS/DeepTutor)。导师形象含 AI 生成内容，视频、语音和其他素材按各自条款使用，部分限制再分发或使用地区。请查阅 [NOTICE](NOTICE)、[导师素材许可](assets/avatars/LICENSES.md)、[第三方声明](assets/THIRD_PARTY_NOTICES.md)和[短片署名](https://johnson-durui.github.io/Companion-Space/film/#credits)。
