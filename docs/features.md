# 功能说明

[README](../README.md) 讲的是最常用的一件事：交上一页，听懂它。这里写其余的部分。[English](features.en.md)

## 从一页到一门课

- **单独一页**：照片、PDF、PPT、Word、Markdown 或一段文字。划出卡住的句子，或框出一块图。讲过的页会留在“今天”，到期的题也在那里。
- **整本书或一叠资料**：建一门课，应用读完资料，列出知识点和先后关系，按你选的日子排出每节课。每个知识点都能点回原来的那一页。资料读得准不准，见 [README 里的测量结果](../README.md#还做不到的)。
- **你的 PPT**：老师一页一页讲，讲到哪一条就亮哪一条。没有 PPT，也可以让它按资料写一份，再下载成 .pptx。

![课堂：左边是 PPT 的一页，右边是老师，下面是全部页面的缩略图](images/ppt-classroom-showcase.png)

## 课上

- 老师在黑板上写公式、画图、画函数，函数的参数可以自己拖动。哪一行没跟上，点那一行，就从那里重讲。
- 随时可以打字、说话或点选，也可以打断老师。
- 课间有小游戏（配对、排序、分类、找错、抢答）和小实验（调平衡、接通路、分拣、拼合、抛射）。实验在隔开的框里运行，结果由规则算出来。
- 下课后有回顾：你原来以为的、你自己说出来的、答过的题、明天要做的事。

![课上的小实验：调节几个旋钮，让一个系统回到平衡](images/game-world-showcase.png)

## 练习与复习

- **问一题**：贴上题目或照片。应用先自己解一遍并核对，再一步一步提示你。

![问一题：左边是题目，右边是分步提示](images/solve-showcase.png)

- **今天**：到期的题、下一节课、最近的页。复习时间由 [FSRS](https://github.com/open-spaced-repetition/py-fsrs) 计算。
- **试卷**：导入考过的卷子，看哪些知识点考得多；拍下写好的卷子，逐题批改。
- **笔记**：板书和划出的原文可以存成笔记，单篇笔记可导出为 Markdown 或基础 Anki 文本。
- **考前**：填上考试日期，最后一周会有专门的安排。

## 七类考试和课程

小学、初中、高中、四级、六级、雅思、法硕。每一类带一门[自编的示范课](../content/sample-course/representative/README.md)（CC0），还有听写、口语、背诵、按评分标准批改等专门的练习。

## 手机

电脑和手机在同一个 Wi-Fi 里：用 `.\start.bat --mobile` 或 `sh ./start.sh --mobile` 启动，再用手机扫“设置 · 手机连接”里的二维码。手机要用麦克风，需要证书（`--tls-cert`、`--tls-key`）。只在信得过的网络里这样做。

## 不联网

先联网装好应用和本机模型，再用 `.\start.bat --offline` 启动。这时联网的模型、声音和语音识别都会关掉。

## 声音和形象

- 老师的声音：微软在线语音、这台电脑上的声音，或只看字幕。也可以给每位老师单独选别的语音服务。
- 有 NVIDIA 显卡，可以在自己电脑上克隆声音（`START-LOCAL-TTS.ps1`）和驱动画面（[local-gpu-avatar](../sidecars/local-gpu-avatar/README.md)）。
- 自己做一位老师：导入一张立绘，或用 [tutorpack 工具](../tools/tutorpack/README.md)打包。

## 备份、Docker 与常用参数

- 关闭应用后双击 `课程备份与恢复.bat`，或运行 `python -m scripts.course_backup`，可以把课程存成一个 zip。里面没有密钥。
- Docker：`docker compose up --build -d`，然后在这台电脑上打开 <http://127.0.0.1:8000>。端口只对本机开放；容器用不了电脑上登录过的订阅，也不能给手机用。页面如果提示“请用本机浏览器打开”，在 `docker compose logs` 里找到被拒绝的地址，写进 `docker-compose.yml` 的 `COMPANION_LOCAL_PEERS`。
- 参数：`--port 8001` 换端口，`--mirror cn` 用国内镜像，`--no-browser` 不自动打开浏览器。
- 学习数据默认在 `storage/`，下载版在 `data/`；用 `COMPANION_DATA_DIR` 可以换地方。
