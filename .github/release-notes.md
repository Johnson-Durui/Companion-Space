**下载**：下面的 `.zip`，解压后双击里面的启动文件就能用，不需要装 Python 或 Node.js。[English below](#english)

正在用 1.0.0 的同学请尽快更新，原因见“安全”。

### 新的

- **交上一页，圈出卡住的地方。** 拍照、拖入 PDF 或 PPT、直接粘贴文字都行。划出看不懂的那一句，老师就从那里讲起：先问你怎么想，再画给你看，讲到你能用自己的话说出来，明天还会再问一次。不用先建课程。
- **网页上有三节真实的课。** [打开就能看](https://johnson-durui.github.io/Companion-Space/)，学生答错的地方也原样留着，什么都不用装。
- **Windows 下载版不需要 Python，也不需要 Node.js。** 解压，双击，开始学。
- 老师边讲边在黑板上画，讲到哪一句，就指着你那一页上的哪一句。
- 课后回顾会写下你原来以为的，和最后你自己说出来的。下一节课，老师都记得。
- 老师从 6 位增加到 19 位。15 位的立绘自己会动：呼吸、眨眼、转头、说话；另外 4 位是布偶。
- 可以按你自己的 PPT 上课，课上有小游戏和小实验；也能准备学校考试、四六级、雅思和法考。
- 手机连同一个 Wi-Fi 就能用，扫码或输入 PIN 配对。
- 已有的订阅（Codex、Claude Code、Gemini CLI、Copilot CLI、Antigravity）可以直接拿来上课，也可以用自己电脑上的模型或 API Key；还有完全不联网的模式。
- 一门课可以存成一个文件，以后再恢复。

### 安全

- 你正开着的某个网页，可以借这个应用让 Windows 去连接陌生的服务器，Windows 连接时可能泄露你的用户名和密码的哈希值。这个漏洞已经补上。
- 只有应用自己的页面能与它通信；浏览器会拒绝不属于这个应用的脚本。
- 保存的密钥只发给它所属的服务。换了地址，要重新填写。
- 在你选好声音之前，老师说的话一句也不会离开这台电脑。1.0.0 没有问过你，就把它们发给了微软。

### 修好的

- 对的答案就判对，写成分数、带上单位、换个说法都可以。上课、练习、试卷用同一套标准；判不了的答案不会再卡住整组练习。
- 答过的题会留下来，复习时间也还在，不受课程文件、知识点或规则改动的影响。
- 隔天还会，才算掌握。
- 学习的一天从你当地的零点算起；计划只排在你选的日子里；考前最后一周有专门的安排。
- 模型出一次错，不会再让一节课或整个分析停下来。老师会把每句话说完，也会接住你刚说的话。
- 公式、换行、引号不会再缺一块，旧课程里坏掉的公式会修好。
- Claude、Kimi 和会先思考的模型都能读完一门课；Windows 开着代理，也能连上本机的模型；你选了哪个模型，用的就是哪个。
- 函数图在手机上也看得清，多行公式能画出来。
- 移动文件夹或给它改名，不会再打不开自己的课程。
- 有些电脑打开后一片空白，现在正常了。
- 删除课程时，存下的模型回复一起删除；一节课的记录也可以单独删除。

### 去掉的

- 用 MiniMax H3 做的动作短片和声音样本：它的许可不允许在欧盟、英国、韩国和美国展示。这四位老师改为由立绘自己动起来。
- `BACKUP-WINDOWS.ps1`，请用“课程备份与恢复.bat”；还有本来就启动不了的 Docker 语音服务文件。

### 从 1.0.0 更新

- Windows 下载版：关掉旧版，解压新版，把旧文件夹里的 `data` 整个复制进新文件夹，再启动。以后的新版本直接解压覆盖就行。
- 从源代码运行：`git pull`，然后照常启动。
- 课程、进度和密钥都会保留。第一次启动会在数据库旁边留一份备份 `companion.db.v13.bak`。想手动复制数据，请先关掉应用，再复制整个文件夹。
- 应用会问一次老师的声音从哪里来。选好之前，用的是这台电脑自带的声音。

### 还做不到的

- 界面和课程都是中文。没有年龄验证，也没有家长控制。
- 手机浏览器只在 https 下允许用麦克风，普通 Wi-Fi 里请打字或点选。

---

<a name="english"></a>

Everybody on 1.0.0 should update: see "Security".

### New

- **Hand in one page and mark the spot.** Take a photo, drop a PDF or slides, or paste the text. Mark the line you do not understand, and a tutor starts there: asks what you think, draws it, lets you say it in your own words, and asks again tomorrow. There is no course to set up first.
- **Three real lessons in the browser.** [The web page](https://johnson-durui.github.io/Companion-Space/) plays them as they were recorded, wrong answers included. Nothing to install.
- **A Windows download that needs neither Python nor Node.js.** Unpack it, double-click, study.
- The tutor draws on the board while speaking and points at the line in your own page.
- After a lesson the recap shows what you believed at first and what you said at the end. The next lesson knows both.
- Nineteen tutors instead of six. Fifteen come alive from their portraits: they breathe, blink, look around and speak. Four are puppets.
- Lessons from your own slides, short games and small simulations in class, and preparation for school exams, CET-4/6, IELTS and law.
- The app on your phone in the same Wi-Fi, paired with a QR code or a PIN.
- A subscription you already have (Codex, Claude Code, Gemini CLI, Copilot CLI, Antigravity) can run the lessons, as well as a model on your own PC or an API key. There is a mode without any internet.
- A course can be saved as one file and brought back.

### Security

- A web page that you had open could make Windows contact a foreign server through the app. With such a contact Windows can reveal your user name and a hash of your password. This is closed.
- Only the app's own page can open a session, and the browser refuses scripts that are not files of the app.
- A saved key goes only to the service it was entered for. If you change the address, you enter the key again.
- No sentence of the tutor leaves your PC before you have chosen a voice. 1.0.0 sent them to Microsoft without asking.

### Fixed

- A right answer is marked right however it is written: as a fraction, with its unit, in other words. Lessons, practice and papers judge alike, and an answer that nobody can judge no longer blocks a practice.
- A question you have answered stays, with its place in the review, when files, topics or rules of a course change.
- A topic counts as mastered only after you knew it on two days.
- A study day begins at your midnight. The plan keeps to the days you chose, and the last week before an exam has a plan of its own.
- One slip of the model no longer ends a lesson or a whole analysis. The tutor finishes every sentence and takes up what you said.
- Formulas, line breaks and quotation marks arrive whole. Damaged ones in older courses are repaired.
- Claude, Kimi and models that think before they answer can read a course. Models on your own PC are reached even if Windows uses a proxy. The model you pick is the model that is used.
- Graphs are large enough to read on a phone, and formulas over several lines are drawn.
- Moving or renaming the app folder no longer locks you out of your courses.
- The page no longer stays white on PCs where Windows calls scripts plain text.
- When you delete a course, the model's stored replies go with it. The record of a class can be deleted too.

### Gone

- Motion clips and voice samples made with MiniMax H3: their licence forbids showing them in the EU, the United Kingdom, South Korea and the United States. The four tutors concerned move from their portraits.
- `BACKUP-WINDOWS.ps1`: use `课程备份与恢复.bat`. Docker files for a separate voice service, which could not start, and an unused web server file.

### Updating from 1.0.0

- Windows download: close the old version, unpack the new one, copy your `data` folder from the old folder into the new one, start. Later versions can be unpacked over this one.
- From source: `git pull`, then start as before.
- Courses, progress and saved keys carry over. The first start leaves a safety copy, `companion.db.v13.bak`, beside the database. To copy data by hand, close the app and copy the whole folder.
- The app asks once where the tutor's voice should come from. Until then you hear a voice of your own PC.

### Known limits

- The interface and the lessons are in Chinese. There is no age check and there are no parental controls.
- Phone browsers allow the microphone only over https. In a plain Wi-Fi, type or tap your answers.

### Next

- An English interface, clearer messages for rare errors, and corrections in the older interactive demo.
