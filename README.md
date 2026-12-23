<p align="center">
  <a href="https://johnson-durui.github.io/Companion-Space/"><img src="docs/images/hero-2.0.webp" width="100%" alt="一只玻璃杯里斜插着一支铅笔，在水面处看上去折断了。旁边写着：伴学空间。水里的铅笔，怎么像断了？把看不懂的那一页交给老师，边画边问，讲到你自己说得清。"></a>
</p>

<p align="center">
  <a href="https://johnson-durui.github.io/Companion-Space/"><b>在浏览器里看一堂课</b></a> ·
  <a href="https://johnson-durui.github.io/Companion-Space/film/">86 秒短片</a> ·
  <a href="https://github.com/Johnson-Durui/Companion-Space/releases/latest">下载 Windows 版</a> ·
  <a href="README.en.md">English</a>
</p>

# 伴学空间

晚上十一点，有一页怎么也看不懂。拍下来，划出卡住的那一句，一位老师就从那里讲起：先问你怎么想，边讲边画，最后请你用自己的话讲一遍。它会记下你原来误会了什么，明天再问你一次。

伴学空间装在你自己的电脑上，免费，开源。讲课要接一个 AI 模型，已有的订阅、电脑上的本地模型、API Key 都可以。

![老师陆知行讲光的折射。学生说视线进水就被折弯了；老师在黑板上画出光从笔尖出发、在水面拐弯、进入眼睛；最后学生自己讲清楚，误会的状态从“还信着”变成“放下了”。](docs/images/lesson-2.0.webp)

这是一堂真实的课里的三个片段，[整堂课](https://johnson-durui.github.io/Companion-Space/)可以在网页上从头看到尾。

## 这堂课里发生了什么

小满读高二，带来课本上“光的折射”这一页，问：铅笔明明是直的，插进水里怎么就像断了？小满心里有个误会，老师事先不知道：看东西是目光从眼睛投向物体，进水时被折弯。

> **老师**　想象你从斜上方盯着水里的笔尖，伸手直直朝它戳过去，你猜是正好碰到，还是会戳偏？
>
> **小满**　会戳偏吧，我视线进水就被折弯了，手又不会跟着拐弯
>
> **老师**　“我视线进水就被折弯了”，会戳偏是对的，可这半句的方向反了。

老师画出光怎样从笔尖出发、在水面拐弯、再进到眼睛里，又回答了小满的一次追问。接着是两道没见过的题：池底的瓷砖，和从水射进玻璃的光。最后老师请小满讲给一位同学听：

> **小满**　看到的是眼睛倒推的位置，不一定真。水下的光出水面拐了弯，就看浅了，像断了；抽出来光不拐弯，就直了

另外两堂课，一堂讲条件概率。阿哲以为“99%准，那它说我有病，我就99%有病啊”，老师接的是：“差就差在这一句，这俩真不是一个意思。”还有一堂讲《刻舟求剑》里的“是”。

## 开始用

**Windows**：在[下载页](https://github.com/Johnson-Durui/Companion-Space/releases/latest)取名字以 `windows-x64.zip` 结尾的文件，解压到自己的文件夹，双击 `启动 Start.bat`。不用装 Python，也不用装 Node.js。Windows 可能提示“已保护你的电脑”，因为这个下载没有购买代码签名：点“更多信息”，再点“仍要运行”。下载页列有 SHA-256，可以先核对。

**macOS、Linux，或者从源代码运行**：先装好 Git、Python 3.12 或更新的版本、Node.js 24 或更新的版本。

```sh
git clone --depth 1 https://github.com/Johnson-Durui/Companion-Space.git
cd Companion-Space
sh ./start.sh
```

Windows 上最后一行换成 `.\start.bat`。浏览器会自己打开 <http://127.0.0.1:8000/>。在国内下载慢，就加上 `--mirror cn`。

打开以后，拖入一页，点一下看不懂的那句，按“开讲”。

![课本的一页，图注被划成黄色。右边写着“哪里看不懂？”，下面是学生的问题、老师雪川和“开讲”按钮。](docs/images/page-2.0.webp)

## 接一个模型

| 用什么 | 怎么接 | 什么会离开这台电脑 |
| --- | --- | --- |
| 已有的订阅 | 在这台电脑上登录过 Codex、Claude Code、Gemini CLI、Copilot CLI 或 Antigravity，应用会自己找到 | 这一页、你说的话和相关的课程内容，发给那家服务 |
| 电脑上的模型 | 先打开 Ollama 或 LM Studio | 没有 |
| API Key | 选服务商，粘贴密钥。密钥加密后只存在本机 | 同第一行，发给你选的服务商 |

拍照的页面需要能看图片的模型。老师的声音另外选，第一堂有声音的课之前会问你一次：微软的在线语音（每句话都会发给微软）、这台电脑上的声音，或者只看字幕。没有接模型，也能先看应用里的示范课。

## 可以自己核对的几件事

- 从第一个画面到开讲，点三次；头一回还会问一句声音从哪里来。[这个测试](tests/e2e/one-page.spec.ts)会数。
- 老师出的题，要在不给答案的情况下再解一遍，两次一致才拿来问你。代码在 [check_items.py](services/api/app/teaching/check_items.py)。
- 应用只在本机的 127.0.0.1 上开着，没有统计，也没有上报。存了什么、发出去什么，写在[隐私说明](docs/privacy-and-data.md)和[安全模型](docs/security-model.md)里。
- 三堂课的完整记录都在 [docs/lessons](docs/lessons)，挑出来的毛病也在里面。

## 它怎么工作

```mermaid
flowchart LR
  page["你的一页<br/>照片、PDF、PPT、文字"] --> read["读出每一句<br/>在页面上的位置"]
  read --> plan["备课：你可能误会了什么，<br/>出新题，再解一遍核对"]
  plan --> lesson["上课：问你、画给你看、<br/>听你自己讲"]
  lesson --> memory[("这台电脑上的数据库<br/>原来以为的、自己讲的、<br/>什么时候再问")]
  memory -- 明天 --> lesson
  model(["你接的模型"]) -.- plan
  model -.- lesson
```

## 测过什么

三堂课都录于 2026 年 12 月 23 日，模型是 `claude-opus-5-6`，每堂只录一次，一个字没改。在这之前试录过一轮，看出五处要改的地方，改好了才正式录。

学生也由同一个模型扮演：另开一个对话，把那个误会交给它，它只看得到这一页和老师说的话。老师不知道学生误会了什么。录完以后，再由第三个对话逐句核对老师说过的话。

| 课 | 老师找到了误会 | 老师提前说出了答案 | 事实错误 | 学生自己讲了一遍 | 误会最后怎样 |
| --- | --- | --- | --- | --- | --- |
| “是吾剑之所从坠”，“是”错在哪儿？ | 是 | 没有 | 0 | 是 | 放下了 |
| 99% 准的检测，阳性怎么才 16.7%？ | 是 | 没有 | 0 | 是 | 放下了 |
| 水里的铅笔，怎么像断了？ | 是 | 2 题里有 1 题 | 0 | 是 | 放下了 |

说漏的那一次在“铅笔”这堂课的最后：请学生讲之前，老师已经把两半答案都讲过了。

```sh
python evals/page_lesson.py table --out docs/lessons --language zh
```

没有真人学生参加，所以这些记录能说明老师怎样上课，不能说明学了以后能提高多少分。自己录一堂的办法写在 [evals/README.md](evals/README.md)。

## 十九位老师

![十九位老师的立绘和名字：雪川、沈砚、岚玥、初棠、青衡、澜音、凌曜、夏星野、顾清晏、唐零、鹿眠、苏绯羽、陆知行、虞晚瓷、纪明歌，以及布偶老师团团、绒绒、星盾侠、滴答。](docs/images/tutors-2.0.webp)

每位老师的讲法和脾气都不一样。十五位的立绘会自己呼吸、眨眼、转头、说话，另外四位是布偶。也可以[做一位自己的老师](tools/tutorpack/README.md)。

除了讲一页，它还能把整本书或你的 PPT 变成一门课，安排复习和考前计划，解一道题，在手机上上课，或者完全不联网。都写在[功能说明](docs/features.md)里。

## 还做不到的

- 界面和课程都是中文的。
- 没有年龄验证，也没有家长控制。给孩子用，请大人一起设置。
- AI 会讲错。上面三堂课没有查出事实错误，别的课没有这个保证，要紧的结论请回到课本核对。
- 2.0 的讲课只用 `claude-opus-5-6` 真正试过。别的服务是照它们公开的文档接的，用模拟的服务测过，讲得怎么样还不知道。
- 整本书的课程地图还不可靠。上一次测是 2026 年 11 月 17 日，两门自己写的课里，应有的知识点只找到 12.5% 和 20%，目标是 85%。后来改过，还没有重测（`python evals/analysis_eval.py`）。
- 手机浏览器只在 https 下允许用麦克风，普通 Wi-Fi 里请打字或点选。
- Docker 的容器由 CI 在 Linux 上检查，Docker Desktop 没有人试过。

## 参与开发

[贡献指南](CONTRIBUTING.md) · [更新说明](CHANGELOG.zh.md) · [报告安全漏洞](SECURITY.md) · [提问题](https://github.com/Johnson-Durui/Companion-Space/issues)

[![CI](https://github.com/Johnson-Durui/Companion-Space/actions/workflows/ci.yml/badge.svg)](https://github.com/Johnson-Durui/Companion-Space/actions/workflows/ci.yml)

代码采用 [Apache-2.0](LICENSE) 许可。图片、短片、声音和字体各有各的许可，见[素材许可](docs/asset-licensing.md)。部分学习流程参考了 [DeepTutor](https://github.com/HKUDS/DeepTutor)。
