# 七赛道代表课验收

应用中打开「我的课程」，点「用原创材料开一课」。选课后会创建一门新课，并导入原创讲义与带答案的练习。点「交给老师」运行当前模式的真实资料分析，再按课程准备向导完成准备。四级课另附同源的逐句原音，雅思课随课导入口语题库。法硕材料使用虚构规则。

## 真实模型验证

命令在仓库根目录运行。工作目录和报告使用 E 盘独立空间。每次运行创建新数据库。

```powershell
$env:PYTHONPATH = "services/api"
$evalWorkspace = "E:\Codex\Companion-Space-acceptance\work\representative-runs"
& .\.venv\Scripts\python.exe -m evals.representative_lessons --mode online --provider codex-app-server --workspace $evalWorkspace --probe-only
& .\.venv\Scripts\python.exe -m evals.representative_lessons --mode offline --provider ollama --workspace $evalWorkspace --model $env:REP_LOCAL_TEXT_MODEL --vision-model $env:REP_LOCAL_VISION_MODEL --embedding-model $env:REP_LOCAL_EMBED_MODEL --probe-only
```

在线预检复用已登录的本机订阅。离线前先准备文本、视觉、向量和独立评分模型，并断开外网、保留回环地址。移除 `--probe-only` 开课，添加 `--judge-model` 配置独立评分模型。评分模型若来自另一服务，同时传 `--judge-provider`。用 `--track` 单跑一条赛道，省略时依次跑七条。用 `--set holdout` 跑单独编写的留出集，提示词冻结后再执行这组，不使用留出分数反向调同组提示词。此入口调用真实的资料分析、备课、教学和评分，使用脚本作答。无独立评判时报告保留课堂证据，状态为待评分。

通过多条本机 OpenAI 兼容连接部署时，可用 `--checker-base-url`、`--vision-base-url`、`--embedding-base-url` 和 `--judge-base-url` 单独指定地址。
文本模型就绪时会保留文本课证据。缺少本档要求的视觉或向量探测时，整档保留为未通过。

分析已完成、课堂尚未创建时，可指定单赛道和 `--reuse-analysis-from <上次运行目录>` 重新备课。旧运行目录须位于同一 `--workspace`，模式和样本集须一致。新目录保留分析数据库的快照与该课材料，报告记录上一运行目录、资料页、教学过程和独立评分结果。

## 浏览器与硬件复核

每条赛道在线、离线各一次。保存课程 ID、课节 ID、可回看的作答记录和实测报告位置。下面的操作都要用选定模式从新导入开始完成。

| 赛道 | 输入与操作 | 应留下的证据 |
|---|---|---|
| 小学同步 | 读《放学后的小书角》，使用麦克风分段背诵，故意漏一句后再背 | 回指原文与两次背诵差异 |
| 初中／中考 | 看平行线证明，点一个没跟上的白板步骤，再做变式 | 推导行、说明依据与独立重答 |
| 高中／高考 | 预测顶点与零点，白板上调参数，再做题 | 参数变化、独立作答和复习入口 |
| 英语四级 | 听原创通知，提交不完整的听写，定位错词、回听原音并重答 | 具体句时间段、遗漏词和重答结果 |
| 英语六级 | 翻译原文，按量规改一处后重新提交 | 原句、理由与两稿对照 |
| 雅思 | 开麦完成计时口试、核对转写、回答追问，再答一次 | 有依据的反馈和估分边界 |
| 法硕 | 依据虚构馆藏规则版本作答，再指出一个漏掉的规则要件 | 资料页、版本依据和修订结果 |

共同检查包括开麦和松麦、同一轮讲解的句间静音、手动打断、服务短时中断后恢复、结课、次日从「今天」续做。完全离线时另检查应用与模型进程的外部网络请求。CLI 报告中的模型探测、资料分析、板书事件和评分证据可与浏览器记录合并核对。
