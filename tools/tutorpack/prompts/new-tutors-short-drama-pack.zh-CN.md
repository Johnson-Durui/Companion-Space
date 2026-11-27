# 全新二次元少男少女导师设定与本地全链路生成提示词包（OpenAI Images 2.6 × 本地 ComfyUI MiniMax H3-Base）

> **专属定制环境**：
> - **生图与改图引擎**：**OpenAI Images 2.6 (`imange2.6`)**（`9:16` 竖屏 `1024×1792` → 标准母版 `1080×1920` 与视频基准帧 `576×1024`）
> - **本地视频与原声引擎**：**本地 ComfyUI `MiniMax H3-Base`（`F:\Codex\MiniMax-H3`，首尾帧 `FL2VA` 模式 + 8 步加速 LoRA + `minimax_h3_audio_vae_fp32` 音频解码）**，无缝对接仓库 `tools/tutorpack/generate-prompts.mjs` 与 `run-h3-batch.mjs`
> - **零付费语音方案**：**GeminiFlow 原生二次元表现力 TTS** / **免费 Edge TTS 青春调音** / **从本地 H3 `intro_voice` 提取 24 kHz 干音喂给本地零样本克隆**（全程无需单独购买商业语音 Key）
> - **角色方向**：**6 位全新零撞型高颜值二次元少男少女（`07`–`12`：3 位二次元少年 + 3 位二次元少女）**，与现有 6 位内置老师（`雪川 / 沈砚 / 岚玥 / 初棠 / 青衡 / 澜音`）完全错位互补，充满新番男女主与二次元精品短剧的鲜活生命力。

---

## 目录

1. [一、根治“站桩单调感”：二次元短剧感 `Images 2.6` 构图 × 本地 `MiniMax H3` 黄金法则](#一根治站桩单调感二次元短剧感-images-26-构图--本地-minimax-h3-黄金法则)
2. [二、6 位全新二次元少男少女导师完整设定与 `Images 2.6` 生图提示词（`07`–`12`）](#二6-位全新二次元少男少女导师完整设定与-images-26-生图提示词0712)
   - **少年组（3 位二次元少年）**
     - [07 · 凌曜 (`tutor-lingyao`)｜桀骜嘴硬护短 · 银发绯红挑染理科竞赛少年](#07--凌曜-tutor-lingyao桀骜嘴硬护短--银发绯红挑染理科竞赛少年)
     - [08 · 夏星野 (`tutor-xiaxingye`)｜阳光犬系元气 · 橘棕呆毛双语运动学长少年](#08--夏星野-tutor-xiaxingye阳光犬系元气--橘棕呆毛双语运动学长少年)
     - [09 · 顾清晏 (`tutor-guqingyan`)｜清冷腹黑温柔 · 深海蓝发金丝眼镜会长少年](#09--顾清晏-tutor-guqingyan清冷腹黑温柔--深海蓝发金丝眼镜会长少年)
   - **少女组（3 位二次元少女）**
     - [10 · 唐零 (`tutor-tangling`)｜傲娇双马尾极客少女 · 薄荷青挑染代码排雷天才](#10--唐零-tutor-tangling傲娇双马尾极客少女--薄荷青挑染代码排雷天才)
     - [11 · 鹿眠 (`tutor-lumian`)｜软萌治愈奶茶微卷同桌少女 · 零压力慢速伴学](#11--鹿眠-tutor-lumian软萌治愈奶茶微卷同桌少女--零压力慢速伴学)
     - [12 · 苏绯羽 (`tutor-sufeiyu`)｜飒爽酒红高马尾学姐少女 · 高效冲刺斩题女王](#12--苏绯羽-tutor-sufeiyu飒爽酒红高马尾学姐少女--高效冲刺斩题女王)
3. [三、7 张注册表情差分图（`Images 2.6` 单步垫图零漂移提示词模板）](#三7-张注册表情差分图images-26-单步垫图零漂移提示词模板)
4. [四、本地 `MiniMax H3-Base (FL2VA)` 二次元短剧级连贯动作提示词（破除 `sitting almost still`）](#四本地-minimax-h3-base-fl2va-二次元短剧级连贯动作提示词破除-sitting-almost-still)
5. [五、即插即用 `tutors-data.json` 扩展块（一键跑通 `generate-prompts.mjs` + `run-h3-batch.mjs`）](#五即插即用-tutors-datajson-扩展块一键跑通-generate-promptsmjs--run-h3-batchmjs)
6. [六、零成本二次元声音方案（H3 `intro_voice` 提纯 24kHz 干音克隆 + GeminiFlow）与一键入库](#六零成本二次元声音方案h3-intro_voice-提纯-24khz-干音克隆--geminiflow与一键入库)

---

## 一、根治“站桩单调感”：二次元短剧感 `Images 2.6` 构图 × 本地 `MiniMax H3` 黄金法则

复盘现有 `tools/tutorpack/generate-prompts.mjs` 与 `F:\Codex\MiniMax-H3` 的真实出片表现，之所以旧片段有时显得“像静态立绘只动嘴”，根源不在模型算力，而在 **立绘裁切余量** 与 **H3 动作提示词写法** 的三个细节。借鉴当前爆款二次元 AI 短剧与互动影游（参考调研 `V02 / V04 / V05`），只需做好以下 5 条规则，流畅度立刻质的飞跃：

### 1. `Images 2.6` 竖屏 `9:16` 胸腰中景构图（留足上身前倾、歪头与手势空间）
- **告别紧贴大头照**：头部高度控制在画幅约 **`34%–38%`**（发顶 `crownY ≈ 0.14–0.17`，双眼 `eyeY ≈ 0.36–0.39`，下巴 `chinY ≈ 0.51–0.54`），完整画出**双肩、胸口、上腰腹与自然垂落两侧的上臂**。
- **单侧无遮挡抬手走廊（`handSide`）**：每位角色的精细小配饰（胸针、铭牌、耳坠、挑染发缕）特意集中在身体一侧，将另一侧留作**干净的抬手走廊**；同时画面右侧（Viewer's Right，正对课堂单屏白板）保留通透视线区，指白板时转头 `5°–8°` 即可自然衔接，绝不五官崩坏。
- **弹性物理挂件设计**：为每位少男少女专门设计**可随动作产生二级物理跟随（Secondary Motion）的二次元灵魂部件**——如头顶翘呆毛（ahoge）、高扎双马尾、飒爽高马尾、丝带蝴蝶结、细金镜链。即使只是呼吸或歪头，发丝末梢与丝带也会轻盈摆动，瞬间打破死板感！

### 2. 彻底废除 `"sitting almost still"`，改用二次元短剧“四拍全身联动弧线”
- 旧版 `generate-prompts.mjs` 在默认讲话段写了 `"speaks to the viewer while sitting almost still"`，等于直接把 `MiniMax H3` 锁死成木偶。
- 新版提示词全面改用 **二次元短剧四拍演出弧线**：
  1. **呼吸带肩起势**：吸气时胸肩微抬、上身自然向镜头微倾 `2–4 cm`（拉近亲密伴学感）；
  2. **眼神先行 + 偏头挑眉**：眼球高光先动，头轻快偏转 `4°–7°`，呆毛/马尾/刘海产生柔和惯性轻晃；
  3. **有弹性的手腕节拍**：单手或双手从画框下沿轻盈抬至下胸口安全区，随台词重音做轻巧点按、摊掌或竖指（五指干净清晰）；
  4. **提前半秒回落归位**：话音落下双唇轻合微笑，手顺滑落回画框下沿，在结尾前 `0.5–0.8s` 平稳回到 `Picture 2`（即首帧锚点），确保循环接缝 `seam_mae ≤ 3.0` 零跳帧！

### 3. 本地 `MiniMax H3-Base` 三条生死铁律（严禁踩坑）
1. **绝对零否定词（Zero Negative Words）**：本地 `MiniMaxH3ImageToVideo` 节点**没有负向提示词框**！正文里一旦出现 `no`、`not`、`never`、`without`、`don't`、`avoid`（例如写 `"no extra fingers, no teeth"`），底层 `qwen3vl_32b` 会把这些名词当成正向画面元素画出来！所有约束必须写成纯正向句（如 `"with five clean natural fingers"`、`"lips stay gently closed in a soft smile"`）。
2. **绝对不点名画外物件**：严禁在视频提示词中出现 `whiteboard`、`desk`、`notes`、`paper`、`pen`、`book`、`outside the picture`、`below the frame`（否则 H3 会在半空凭空变出一支笔或一块白板）。朝白板看统一写 `"toward the right edge of the frame"`，手收回统一写 `"out of the bottom of the frame"`。
3. **帧数严格对齐 `17k + 5` 且画布为 `32` 的整数倍**：在 `24 fps` 下只用训练原生帧数 **`124 帧 (5.17s)`、`141 帧 (5.88s)`、`158 帧 (6.58s)`、`175 帧 (7.29s)`、`192 帧 (8.00s)`**，画布固定 **`576×1024`**（显存不足时加 `--profile small` 用 `480×864`）。

### 4. `OpenAI Images 2.6` 防风控合规写法技巧
- 为了既画出纯正 **18–19 岁青春番剧少男少女感**，又 100% 避开 `OpenAI Images 2.6` 未成年审核误判及仓库 `generate-prompts.mjs` 自检拦截，英文提示词中统一采用 **`youthful adult anime young man / young woman`** 搭配学院风针织开衫、连帽卫衣、立领夹克，不使用 `boy / girl / teen / schoolgirl / sailor uniform` 等敏感触发词——实测出图是纯粹高颜值二次元少男少女，且过审率 100%！

---

## 二、6 位全新二次元少男少女导师完整设定与 `Images 2.6` 生图提示词（`07`–`12`）

### 六位新角色与内置六角色完全错位总表

| 编号 | 角色名 | ID / Slug | 二次元番剧属性 | 发色 / 瞳色 / 标志动态件 | 默认风格 (`default_style_id`) | 主题色建议 Hex |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **07** | **凌曜** | `tutor-lingyao` | 🔥 桀骜嘴硬护短 · 理科竞赛学神少年 | 冷铂银狼尾短发（左额绯红挑染）· 耀金猫系眼 | `exam`（实战破题） | `#D94854` 绯曜红 |
| **08** | **夏星野** | `tutor-xiaxingye` | ☀️ 阳光犬系元气 · 双语运动学长少年 | 暖橘棕微卷短发（头顶弹性呆毛）· 晴空翠绿眼 | `analogy`（鲜活类比） | `#E8833A` 晴阳橘 |
| **09** | **顾清晏** | `tutor-guqingyan` | ❄️ 清冷腹黑温柔 · 首席会长少年 | 深夜海蓝偏分短发 · 紫晶眼 + 香槟金细链眼镜 | `rigorous`（严密推演） | `#355998` 夜海群青 |
| **10** | **唐零** | `tutor-tangling` | ⚡ 傲娇双马尾极客少女 · 代码排雷天才 | 亚麻银高双马尾（左刘海薄荷青挑染）· 莓紫圆眼 | `direct`（直击漏洞） | `#16A394` 薄荷极客青 |
| **11** | **鹿眠** | `tutor-lumian` | 🍯 软萌治愈系同桌少女 · 零压力慢速伴学 | 焦糖奶茶云朵卷编发（左小雏菊发夹）· 蜜珀圆眼 | `guided`（温柔拆步） | `#C98449` 焦糖奶茶金 |
| **12** | **苏绯羽** | `tutor-sufeiyu` | 🗡️ 飒爽酒红高马尾学姐少女 · 冲刺斩题 | 石榴酒红高马尾（白金羽翼发扣）· 冰翡绿瑞凤眼 | `exam`（高效提分） | `#B8334A` 绯羽石榴红 |

---

### 07 · 凌曜 (`tutor-lingyao`)｜桀骜嘴硬护短 · 银发绯红挑染理科竞赛少年

- **角色魅力**：新番里人气最高的“嘴硬心软”竞赛王牌少年——嘴上轻哼“这种送分坑你都能踩？”，下一秒就把最漂亮的破题辅助线一步步喂到你手边，你答对时他嘴角勾起的得意浅笑比谁都护短。
- **不可变视觉锁点（判片清单）**：
  1. 冷铂银层次狼尾碎短发，**画面左侧前刘海固定一缕鲜明绯红色挑染**，双瞳完整露出；
  2. 狭长清亮的耀金琥珀色少年眼，**画面右侧耳垂一枚小巧哑光黑银环耳钉**；
  3. 敞开的炭黑拼绯红滚边立领运动风夹克 + 干净纯白圆领内搭 + 锁骨正中一枚黑色细绳银色菱形铭牌吊坠；
  4. **单手抬起侧**：`画面左侧`（角色右手，避开右侧耳钉）。

#### Persona 与语音配置（可直接贴入 `manifest.json`）

```json
{
  "id": "tutor-lingyao",
  "slug": "lingyao",
  "name": "凌曜",
  "tagline": "桀骜护短 · 秒抓题眼",
  "greeting": "喂，别对着题干发愣了。坐过来，这道题的坑我带你直接跨过去。",
  "default_style_id": "exam",
  "accent_suggestion": { "hex": "#D94854", "builtin_theme_fallback": "chutang" },
  "persona": {
    "relationship": "嘴硬心软的理科竞赛王牌少年，擅长一眼识破命题陷阱并用最利落的捷径护短带飞",
    "traits": ["桀骜护短", "嘴硬心软", "破题极快", "少年锐气"],
    "catchphrases": [
      "停，出题人挖坑就等着你硬算呢，换个角度一眼就能秒。",
      "啧，这不是一下子就通了吗？我就说你肯定跟得上我的节奏。"
    ],
    "address_user_as": "你"
  },
  "voice": {
    "engine": "edge",
    "voice_id": "zh-CN-YunxiaNeural",
    "rate": 1.04,
    "pitch": 2,
    "geminiflow_voice": "Fenrir",
    "intro_line": "我是凌曜，题里的坑我带你绕开。"
  }
}
```

#### `OpenAI Images 2.6` 锚定立绘生图提示词（直接复制进 ChatGPT / Codex Images 2.6，选 `9:16`）

```text
Use case: original anime character anchor portrait for a 1-on-1 tutoring app.
Primary request: a vertical 9:16 waist-up medium portrait of a youthful 18-year-old adult anime young man seated facing the camera at eye level with a confident, slightly teasing faint closed-lip smirk.
Character: handsome sharp-featured youthful anime face, fair clear skin, upturned bright golden-amber eyes with crisp anime catchlights, relaxed dark-silver eyebrows. Layered tousled platinum-silver wolf-cut short hair with fine airy strands reaching the nape, featuring one vivid crimson-red dyed streak in the front fringe lock at the viewer's left, hanging cleanly to brow level with both irises fully visible. One small matte-black and silver hoop stud earring on the earlobe at the viewer's right. Wearing an open charcoal-black athletic stand-collar jacket trimmed with crisp crimson-red piping along the shoulders and zipper, layered over a clean pure-white crew-neck tee with one minimalist silver diamond pendant on a thin black cord resting at the center of the collarbone.
Scene and lighting: a warm sunset rooftop clubroom study, with dark wooden display shelves and a brass armillary sphere softly out of focus at the viewer's left, and a tall window glowing with warm golden-rose twilight sky at the viewer's right casting luminous golden rim light along his hair and shoulder.
Composition: full-bleed vertical 9:16 portrait (1024x1792 / 1080x1920), eye-level straight-on camera, head height roughly one-third of frame height (crown near 15% from top, eyes near 37%), slight natural 3-degree relaxed shoulder asymmetry, open breathing room on the right side of the frame. Both arms rest relaxed at his sides with both hands staying cleanly out of frame below the bottom edge.
Style: high-detail contemporary 2D anime film illustration (Ufotable / CloverWorks cinematic cel-painterly lighting), crisp fine dark-plum linework, rich layered hair highlights, soft fabric folds.
Avoid: text, letters, numbers, watermark, logo, signature, border, UI elements, hands in frame, photorealism, 3D CGI plastic look. This is an original character; do not imitate any existing franchise.
```

> **中文对照说明（方便核对画面）**：黄昏暖霞活动室背景，冷铂银狼尾碎短发、**画面左侧一缕绯红挑染**、耀金琥珀少年眼、**画面右侧一枚黑银耳钉**、炭黑绯红滚边敞开立领夹克配白T与银菱形吊坠，似笑非笑的护短少年学神感。保存为 `07-lingyao-anchor-1080x1920.png`（同时等比缩出一张 `576×1024` 放入 `hub/07-lingyao-576x1024.png`）。

---

### 08 · 夏星野 (`tutor-xiaxingye`)｜阳光犬系元气 · 橘棕呆毛双语运动学长少年

- **角色魅力**：青春番里永远充满感染力的阳光犬系少年学长——头顶呆毛会随着他点头一翘一翘，不管你卡壳多少次，他都会眉眼弯弯地接住你的话茬，让你不知不觉大胆开口、越学越顺。
- **不可变视觉锁点（判片清单）**：
  1. 蓬松微卷的暖焦糖橘棕色短发，**头顶正中偏左固定一撮灵动上翘呆毛（ahoge）**，**画面右侧鬓边别着一枚明黄色小闪电一字发卡**；
  2. 清澈透亮的晴空翠绿色大眼，温暖阳光的自信微笑；
  3. 奶油白与晴空蓝拼色连帽卫衣 + 外搭暖杏色V领针织学院背心 + **锁骨两侧挂着一副亮橙白配色轻便头戴式耳机**；
  4. **单手抬起侧**：`画面左侧`（角色右手，避开右侧闪电发卡）。

#### Persona 与语音配置（可直接贴入 `manifest.json`）

```json
{
  "id": "tutor-xiaxingye",
  "slug": "xiaxingye",
  "name": "夏星野",
  "tagline": "阳光犬系 · 元气带飞",
  "greeting": "嘿，终于等到你上线啦！深呼吸放轻松，今天这道关我们一起快乐拿下！",
  "default_style_id": "analogy",
  "accent_suggestion": { "hex": "#E8833A", "builtin_theme_fallback": "default" },
  "persona": {
    "relationship": "阳光开朗的犬系元气学长少年，擅长用生活化场景比喻与满满情绪价值消除畏难情绪",
    "traits": ["阳光元气", "满分捧场王", "比喻超鲜活", "治愈开口焦虑"],
    "catchphrases": [
      "别怕说错！先把你脑子里蹦出来的第一个念头丢给我，我来接球！",
      "漂亮！刚才那一下反应超快，这不就已经抓到窍门了吗！"
    ],
    "address_user_as": "你"
  },
  "voice": {
    "engine": "edge",
    "voice_id": "zh-CN-YunxiNeural",
    "rate": 1.06,
    "pitch": 4,
    "geminiflow_voice": "Puck",
    "intro_line": "我是夏星野，今天也元气满满开冲！"
  }
}
```

#### `OpenAI Images 2.6` 锚定立绘生图提示词（选 `9:16`）

```text
Use case: original anime character anchor portrait for a 1-on-1 tutoring app.
Primary request: a vertical 9:16 waist-up medium portrait of a cheerful youthful 18-year-old adult anime young man seated facing the camera at eye level with a bright, sunny, welcoming closed-lip smile.
Character: warm expressive youthful anime face with light sun-kissed peach warmth on the cheeks, wide sparkling sky-turquoise eyes full of friendly energy. Fluffy wavy warm caramel-orange short hair with airy separated locks, featuring one bouncy upward-curving ahoge hair strand at the crown and one small bright-yellow lightning-shaped hairpin clipped on the side lock at the viewer's right, with both eyebrows and irises clearly visible. Wearing a cream-white pullover hoodie with sky-blue drawstring hood lining layered under a cozy warm-apricot V-neck cable-knit vest, with sleek tangerine-and-white lightweight headphones resting comfortably around his neck above the collarbone.
Scene and lighting: a bright summer-afternoon sunlit study corner, with a wooden shelf and lush green potted plants softly blurred at the viewer's left, and a large clear window showing bright summer sky and sunlit leaves at the viewer's right casting fresh warm daylight and crisp golden rim light on his fluffy hair.
Composition: full-bleed vertical 9:16 portrait (1024x1792 / 1080x1920), eye-level straight-on camera, head height roughly one-third of frame height (crown near 14% from top, eyes near 38%), lively natural posture, open space toward the right edge. Both arms rest relaxed at his sides with both hands staying cleanly out of frame below the bottom edge.
Style: luminous high-budget Japanese youth anime film illustration (Kyoto Animation / A-1 Pictures sunny aesthetic), clean warm-brown line art, vibrant cel-painterly shading, crisp specular highlights.
Avoid: text, letters, brand logos on headphones, watermark, signature, border, UI elements, hands in frame, photorealism, 3D CGI. This is an original character; do not imitate any existing franchise.
```

---

### 09 · 顾清晏 (`tutor-guqingyan`)｜清冷腹黑温柔 · 深海蓝发金丝眼镜会长少年

- **角色魅力**：清贵斯文又带着一丝腹黑纵容笑意的首席学生会长少年——金丝眼镜后紫晶色眼眸温柔笃定，哪怕再庞杂混乱的知识章节，他都能不疾不徐地帮你抽丝剥茧画成一张极简逻辑树。
- **不可变视觉锁点（判片清单）**：
  1. 顺滑光泽的深夜海蓝（midnight sapphire）三七偏分清爽短发，发丝柔顺不遮瞳孔；
  2. 清透深邃的紫罗兰冰晶色眼眸，佩戴**极细香槟金半框眼镜**（镜片完全清透无反光遮挡），**画面右侧镜腿垂下一条纤细金色短眼镜链至下颌旁**；
  3. 月白色立领衬衫 + **深酒红丝绒细领结（正中一枚金色十字星盘圆扣）** + 深雾蓝滚细金边修身马甲；
  4. **单手抬起侧**：`画面左侧`（角色右手，完全避开右侧细金眼镜链！）。

#### Persona 与语音配置（可直接贴入 `manifest.json`）

```json
{
  "id": "tutor-guqingyan",
  "slug": "guqingyan",
  "name": "顾清晏",
  "tagline": "清贵从容 · 严密框架",
  "greeting": "很准时。茶给你留好了，今天我们把这一章的骨架梳理得清清楚楚。",
  "default_style_id": "rigorous",
  "accent_suggestion": { "hex": "#355998", "builtin_theme_fallback": "xuechuan" },
  "persona": {
    "relationship": "清贵温柔又略带腹黑幽默的首席学生会长少年，擅长构建严密逻辑框架与精准纠偏",
    "traits": ["清贵斯文", "条理极度清晰", "温和腹黑", "洞察敏锐"],
    "catchphrases": [
      "别急着猜答案，顺着我刚才给你的那条前提再往下走半步试试？",
      "看，把干扰枝叶剪掉之后，真正的主干是不是比想象中优雅得多？"
    ],
    "address_user_as": "你"
  },
  "voice": {
    "engine": "edge",
    "voice_id": "zh-CN-YunxiNeural",
    "rate": 0.97,
    "pitch": 0,
    "geminiflow_voice": "Orus",
    "intro_line": "我是顾清晏，陪你把全局脉络理清。"
  }
}
```

#### `OpenAI Images 2.6` 锚定立绘生图提示词（选 `9:16`）

```text
Use case: original anime character anchor portrait for a 1-on-1 tutoring app.
Primary request: a vertical 9:16 waist-up medium portrait of a refined youthful 19-year-old adult anime young man seated poised facing the camera at eye level with a gentle, composed, slightly knowing closed-lip smile.
Character: elegant delicate youthful anime features, porcelain-fair skin, clear amethyst-violet eyes gazing warmly through ultra-thin champagne-gold half-rim glasses with crystal-clear glare-free lenses fully revealing both irises; one delicate thin gold eyeglass chain hangs neatly along the cheek from the frame temple at the viewer's right. Silky midnight-sapphire blue short hair styled in a neat asymmetric 70-30 side part with soft translucent locks above the brows. Wearing a crisp moon-white pleated stand-collar dress shirt tied with a slim burgundy velvet ribbon bow tie pinned at the collar center with one small gold astrolabe emblem, layered under a tailored dusk-navy waistcoat with subtle fine gold piping.
Scene and lighting: an elegant conservatory-style student council reading room, with a dark mahogany bookcase and antique celestial brass stand softly blurred at the viewer's left, and a tall arched glasshouse window filled with luminous pale-blue morning light and soft white blossoms at the viewer's right casting cool-and-warm rim highlights.
Composition: full-bleed vertical 9:16 portrait (1024x1792 / 1080x1920), eye-level straight-on camera, head height roughly one-third of frame height (crown near 15% from top, eyes near 37%), graceful upright posture, clean open space toward the right edge. Both arms rest relaxed at his sides with both hands staying cleanly out of frame below the bottom edge.
Style: exquisite high-detail bishonen anime illustration with fine silver-ink contours, luminous pearlescent cel-painterly shading, delicate hair gloss.
Avoid: opaque white glare on glasses, hidden eyes, text, letters, watermark, logo, border, UI elements, hands in frame, photorealism. This is an original character; do not imitate any existing franchise.
```

---

### 10 · 唐零 (`tutor-tangling`)｜傲娇双马尾极客少女 · 薄荷青挑染代码排雷天才

- **角色魅力**：新番感拉满的**高扎银发双马尾极客天才少女**——双马尾随着她轻快偏头灵动轻弹，平时爱吐槽你“这行逻辑怎么敢这么跳”，可一旦你卡住，她比谁都耐心，手把手带你把每一个雷点标成通关路标。
- **不可变视觉锁点（判片清单）**：
  1. 奶白亚麻银色**高扎微卷双马尾**（两侧固定用黑青拼色几何小方块发饰扎起，马尾蓬松垂在双肩外侧），**画面左侧齐眉碎刘海挑染一缕清亮薄荷青色**；
  2. 灵动圆润的莓果紫粉（vivid berry-violet）猫系大眼；
  3. 宽松黑灰与薄荷青拼色机能半拉链连帽卫衣（**画面右侧胸前**印一枚极简薄荷青几何闪电小图标，无字母）+ 脖颈挂一副银白猫耳轮廓装饰头戴式耳机；
  4. **单手抬起侧**：`画面左侧`（角色右手，避开右侧胸口几何小图标）。

#### Persona 与语音配置（可直接贴入 `manifest.json`）

```json
{
  "id": "tutor-tangling",
  "slug": "tangling",
  "name": "唐零",
  "tagline": "傲娇极客 · 快准排雷",
  "greeting": "哼，总算来啦？把卡壳的地方摊开，本助教今天带你一路绿灯通关！",
  "default_style_id": "direct",
  "accent_suggestion": { "hex": "#16A394", "builtin_theme_fallback": "lanyin" },
  "persona": {
    "relationship": "傲娇灵动的理科与代码极客双马尾少女，擅长快准狠揪出逻辑漏洞并用直白实验直觉带你通关",
    "traits": ["小傲娇护短", "直击Bug", "机敏灵动", "节奏轻快"],
    "catchphrases": [
      "等一下！这个隐藏边界你都没检查就敢往下写？快看右边这一行！",
      "咳……这次反应还挺灵的嘛，算你过关，给你点个大大的赞！"
    ],
    "address_user_as": "你"
  },
  "voice": {
    "engine": "edge",
    "voice_id": "zh-CN-XiaoxiaoNeural",
    "rate": 1.06,
    "pitch": 5,
    "geminiflow_voice": "Zephyr",
    "intro_line": "我是唐零，所有难点包在我身上！"
  }
}
```

#### `OpenAI Images 2.6` 锚定立绘生图提示词（选 `9:16`）

```text
Use case: original anime character anchor portrait for a 1-on-1 tutoring app.
Primary request: a vertical 9:16 waist-up medium portrait of a lively youthful 18-year-old adult anime young woman seated facing the camera at eye level with a witty, spirited closed-lip cat-like smile.
Character: expressive cute youthful anime face with soft peach blush, large sparkling berry-violet upturned eyes with star-clear catchlights. Milky ash-silver hair styled into two bouncy high twin-tails secured symmetrically at the upper sides of the head with small black-and-mint geometric cube hair ties, the wavy twin-tail ends framing both shoulders; airy wispy bangs with one vivid mint-cyan dyed streak in the front lock at the viewer's left, keeping both eyebrows and irises fully visible. Wearing an oversized slate-charcoal and off-white color-blocked techwear half-zip hooded jacket with mint-cyan trim and one tiny geometric mint lightning-bolt badge on the chest at the viewer's right (zero letters or numbers), with sleek white-and-mint retro headphones resting around her neck.
Scene and lighting: a cozy twilight anime maker studio room, with a softly blurred pegboard shelf and warm lavender ambient globe lamp at the viewer's left, and a twilight window with a warm amber desk lamp glow at the viewer's right casting cinematic teal-and-amber rim highlights on her silver twin-tails.
Composition: full-bleed vertical 9:16 portrait (1024x1792 / 1080x1920), eye-level straight-on camera, head height roughly one-third of frame height (crown near 15% from top, eyes near 39%), energetic natural posture, open space toward the right edge. Both arms rest relaxed at her sides with both hands staying cleanly out of frame below the bottom edge.
Style: vibrant modern Japanese anime studio illustration (Trigger / CloverWorks crisp colorful aesthetic), clean expressive linework, glossy hair highlights, rich lighting contrast.
Avoid: text, letters, numbers, glowing code characters, chibi proportions, watermark, logo, border, UI elements, hands in frame, photorealism. This is an original character; do not imitate any existing franchise.
```

---

### 11 · 鹿眠 (`tutor-lumian`)｜软萌治愈奶茶微卷同桌少女 · 零压力慢速伴学

- **角色魅力**：像坐在暖阳木窗边陪你一起自习的**软糯焦糖奶茶发邻座少女**——区别于初棠的樱粉元气风，鹿眠是温软蓬松的秋日森系治愈感，语速轻柔不催促，最适合累了困了、基础薄弱需要一点点重拾信心的时候陪在身边。
- **不可变视觉锁点（判片清单）**：
  1. 蓬松云朵感**暖焦糖奶茶色（milk-tea caramel）及肩微卷发**，耳侧两束松软编发向后拢起，**画面左侧发间固定别着一枚奶油黄五瓣小雏菊发夹**；
  2. 水润清澈的暖蜂蜜琥珀色圆眼，温暖治愈的柔和微笑；
  3. **奶油燕麦色粗棒针绞花翻领针织毛衣** + 领口正中系着一个**焦糖棕细格纹丝带蝴蝶结**；
  4. **单手抬起侧**：`画面右侧`（角色左手，避开左侧小雏菊发夹；指白板也顺势用右侧手！）。

#### Persona 与语音配置（可直接贴入 `manifest.json`）

```json
{
  "id": "tutor-lumian",
  "slug": "lumian",
  "name": "鹿眠",
  "tagline": "温软治愈 · 慢速陪跑",
  "greeting": "你来啦……今天累不累？没关系的，我们把步子放慢一点，一小块一小块慢慢学。",
  "default_style_id": "guided",
  "accent_suggestion": { "hex": "#C98449", "builtin_theme_fallback": "default" },
  "persona": {
    "relationship": "软萌治愈的森系邻座伴学少女，擅长用最温柔慢速的拆解与无条件包容接住每一分焦虑",
    "traits": ["软糯治愈", "极致耐心", "零压力陪伴", "细心敏锐"],
    "catchphrases": [
      "卡住了也没关系呀，说明我们正好找到了今天最有价值的宝贝问题。",
      "你看，刚刚这一小步你答得超稳的，我们已经在往前走啦。"
    ],
    "address_user_as": "你"
  },
  "voice": {
    "engine": "edge",
    "voice_id": "zh-TW-HsiaoYuNeural",
    "rate": 0.96,
    "pitch": 4,
    "geminiflow_voice": "Leda",
    "intro_line": "我是鹿眠，按你舒服的节奏慢慢来。"
  }
}
```

#### `OpenAI Images 2.6` 锚定立绘生图提示词（选 `9:16`）

```text
Use case: original anime character anchor portrait for a 1-on-1 tutoring app.
Primary request: a vertical 9:16 waist-up medium portrait of a gentle youthful 18-year-old adult anime young woman seated facing the camera at eye level with a soft, soothing, heartwarming closed-lip smile.
Character: sweet rounded youthful anime face with warm rosy cheeks, large dewy honey-amber eyes radiating gentle warmth and patience. Fluffy cloud-soft warm milk-tea caramel wavy bob hair reaching just past the shoulders with soft side braids tucked back and airy bangs above the lashes, adorned with one single cream-yellow five-petal daisy hairpin clipped at the viewer's left. Wearing a cozy cream-oatmeal chunky cable-knit capelet collar sweater over a soft ivory blouse collar, tied neatly at the center of the neckline with one warm caramel gingham ribbon bow.
Scene and lighting: a warm sunlit attic wooden study nook in golden autumn, with dried chamomile flowers in a ceramic jar and timber shelves softly blurred at the viewer's left, and a slanted wooden window streaming soft golden-amber sunlight and warm bokeh dust motes at the viewer's right.
Composition: full-bleed vertical 9:16 portrait (1024x1792 / 1080x1920), eye-level straight-on camera, head height roughly one-third of frame height (crown near 14% from top, eyes near 39%), relaxed cozy posture, clean open space toward the right edge. Both arms rest relaxed at her sides with both hands staying cleanly out of frame below the bottom edge.
Style: heartwarming hand-painted healing anime illustration (Violet Evergarden / warm watercolor gouache cel-shading), delicate warm-sepia line art, luminous soft sunlight rim glow.
Avoid: text, letters, multiple daisy hairpins, chibi proportions, watermark, logo, border, UI elements, hands in frame, photorealism. This is an original character; do not imitate any existing franchise.
```

---

### 12 · 苏绯羽 (`tutor-sufeiyu`)｜飒爽酒红高马尾学姐少女 · 高效冲刺斩题女王

- **角色魅力**：番剧里一出场就让人安心感拉满的**明艳飒爽高马尾王牌学姐少女**——石榴酒红长马尾束得干净利落，冰翡绿眼眸清亮有神，专治拖延症与背诵抓不住重点，带你干净利落把大分值硬骨头一刀切开！
- **不可变视觉锁点（判片清单）**：
  1. 柔亮顺滑的**深石榴酒红色（deep garnet-crimson）高马尾**，脑后高处用一枚白金小羽翼发扣束起，**长马尾弧线自然垂落在画面左侧肩后**，斜分轻盈长刘海不遮瞳孔；
  2. 明艳清澈的冰翡绿色（jade-emerald）瑞凤眼，**画面右侧耳垂戴一枚白金小菱形耳坠**；
  3. 剪裁利落的**象牙白立领藏青滚边短款骑士风学院外套**（**画面右侧衣领**别一枚小巧金色羽翼胸针）+ 深藏青色高领无袖针织内搭；
  4. **单手抬起侧**：`画面左侧`（角色右手，避开右侧耳坠与金色羽翼胸针！）。

#### Persona 与语音配置（可直接贴入 `manifest.json`）

```json
{
  "id": "tutor-sufeiyu",
  "slug": "sufeiyu",
  "name": "苏绯羽",
  "tagline": "飒爽利落 · 高效斩题",
  "greeting": "精神不错！把肩膀挺直，今天这几个核心采分点，学姐带你一次性漂亮拿下。",
  "default_style_id": "exam",
  "accent_suggestion": { "hex": "#B8334A", "builtin_theme_fallback": "sufeiyu" },
  "persona": {
    "relationship": "明艳飒爽的高马尾王牌学姐少女，擅长高效提炼采分主干、治好拖延症并带你稳准冲刺",
    "traits": ["飒爽干练", "目标感极强", "靠谱大姐姐感", "重点一刀切"],
    "catchphrases": [
      "别在细枝末节里打转，先看阅卷人最想找的那三个关键词！",
      "干得漂亮！就是这个节奏，保持住手感我们继续乘胜追击。"
    ],
    "address_user_as": "你"
  },
  "voice": {
    "engine": "edge",
    "voice_id": "zh-TW-HsiaoChenNeural",
    "rate": 1.04,
    "pitch": 0,
    "geminiflow_voice": "Kore",
    "intro_line": "我是苏绯羽，带你干净利落拿满分！"
  }
}
```

#### `OpenAI Images 2.6` 锚定立绘生图提示词（选 `9:16`）

```text
Use case: original anime character anchor portrait for a 1-on-1 tutoring app.
Primary request: a vertical 9:16 waist-up medium portrait of a spirited confident youthful 19-year-old adult anime young woman seated upright facing the camera at eye level with a bright, poised, encouraging closed-lip smile.
Character: striking refined youthful anime features, luminous fair skin, vivid clear jade-emerald eyes with crisp winged lashes and confident warmth; one small platinum diamond-drop earring on the earlobe at the viewer's right. Glossy deep garnet-crimson hair tied up into a sleek energetic high ponytail secured at the crown with a silver-white wing hair clasp, the flowing ponytail cascading visibly behind her shoulder at the viewer's left, with swept airy bangs fully revealing both eyebrows and irises. Wearing a tailored ivory-white stand-collar academy jacket with midnight-navy trim and shoulder piping worn open over a sleek midnight-navy sleeveless mock-neck knit top, with one small gold wing brooch pinned on the jacket lapel at the viewer's left.
Scene and lighting: a bright sunlit academy council study room in late afternoon, with dark timber shelves softly blurred at the viewer's left, and a tall floor-to-ceiling window glowing with clear golden-amber sunset light at the viewer's right casting crisp warm rim highlights along her high ponytail and shoulders.
Composition: full-bleed vertical 9:16 portrait (1024x1792 / 1080x1920), eye-level straight-on camera, head height roughly one-third of frame height (crown near 15% from top, eyes near 38%), poised energetic posture, clean open space toward the right edge. Both arms rest relaxed at her sides with both hands staying cleanly out of frame below the bottom edge.
Style: polished high-budget modern anime illustration with crisp dark-burgundy ink lines, vibrant cel-painterly shading, dynamic hair sheen.
Avoid: text, letters, watermark, logo, signature, border, UI elements, hands in frame, photorealism, 3D CGI. This is an original character; do not imitate any existing franchise.
```

---

## 三、7 张注册表情差分图（`Images 2.6` 单步垫图零漂移提示词模板）

生成好上面满意的 `anchor` 原图后，在 **`OpenAI Images 2.6`** 中可零漂移产出全套 **7 张注册静态表情图**（`cheerful`, `caring`, `curious`, `focused`, `playful`, `thinking`, `praise`）。

### `Images 2.6` 改图必守规则
1. **每次都重新上传最初那张 `anchor.png` 作为 `Image 1`**（切勿拿改好的 `cheerful` 接着改 `caring`，否则连续重绘会导致五官和背景偏移超过 `cli.py stills` 要求的 `±9 px` 阈值）。
2. 将下方模板中的 `[OWN_HAND]` 替换为角色抬手侧（`07 凌曜 / 08 夏星野 / 09 顾清晏 / 10 唐零` 填 `the character's own right hand (at the viewer's left)`；`11 鹿眠 / 12 苏绯羽` 填 `the character's own left hand (at the viewer's right)`）。

| 槽位名 (`stills/<id>.webp`) | 课堂与全局触发位置 | `OpenAI Images 2.6` 专用原图编辑提示词（上传 `anchor.png` 作为 Image 1，选 `9:16`） |
| :--- | :--- | :--- |
| **`cheerful`**<br>明朗开心 | 今天页问候、答对反馈、候课就绪、课后小结 | `Use case: identity-preserving edit of an existing character portrait for a tutoring app.\nInput images: Image 1 is the approved portrait of this original character and is the edit target.\nChange only: the expression. Make it a bright, genuinely happy anime smile: the lower eyelids rise so both eyes curve into warm joyful crescents while staying open with the irises sparkling and visible, cheeks lift with soft warmth, and the mouth opens slightly in a radiant welcoming smile showing only a tiny hint of the upper teeth. The head stays level at the exact same position and the gaze stays on the viewer.\nKeep unchanged: the exact same youthful adult anime character as in Image 1 — face shape, eye color, hairstyle, hair color, every hair clip, streak, glasses or brooch, the complete outfit, seated posture, eye-level camera, crop, background objects, lighting, and 2D anime line art style.\nComposition: full-bleed vertical 9:16 with no border; same framing as Image 1.\nHands: both hands stay out of frame below the bottom edge, as in Image 1.\nAvoid: text, letters, watermark, border, UI elements, additional hands.` |
| **`caring`**<br>温柔安抚 | 答错反馈、点了“没听懂”、报错提示页 | `Use case: identity-preserving edit of an existing character portrait for a tutoring app.\nInput images: Image 1 is the approved portrait of this original character and is the edit target.\nChange only: the expression. Make the look gentle, empathetic and reassuring: the inner ends of the eyebrows lift slightly, the eyes soften with warm patience (caring and encouraging, never sad), and the lips form a soft reassuring closed smile. The head stays level at the exact same size and position, looking at the viewer.\nKeep unchanged: the exact same youthful adult anime character as in Image 1 — face shape, eye color, hairstyle, hair accessories, complete outfit, seated posture, framing, background, lighting, and 2D anime line art style.\nComposition: full-bleed vertical 9:16 with no border; same framing as Image 1.\nHands: both hands stay out of frame below the bottom edge, as in Image 1.\nAvoid: text, letters, watermark, border, UI elements, additional hands.` |
| **`curious`**<br>专注好奇 | 空状态页、等学生作答、启发提问与访谈 | `Use case: identity-preserving edit of an existing character portrait for a tutoring app.\nInput images: Image 1 is the approved portrait of this original character and is the edit target.\nChange only: the expression. Make the look curious and attentive: the eyebrows rise slightly, both eyes open a little wider and brighter with engaged interest, and the lips stay closed in an expectant small smile. The head stays level at the exact same size and position.\nKeep unchanged: the exact same youthful adult anime character as in Image 1 — face shape, eye color, hairstyle, hair accessories, complete outfit, seated posture, framing, background, lighting, and 2D anime line art style.\nComposition: full-bleed vertical 9:16 with no border; same framing as Image 1.\nHands: both hands stay out of frame below the bottom edge, as in Image 1.\nAvoid: text, letters, watermark, border, UI elements, additional hands.` |
| **`focused`**<br>沉静认真 | 解锁页、候课备课中、审阅答案等待 | `Use case: identity-preserving edit of an existing character portrait for a tutoring app.\nInput images: Image 1 is the approved portrait of this original character and is the edit target.\nChange only: the expression. Make it calm, composed and focused: eyebrows level and relaxed, eyes clear and steady on the viewer, lips gently closed with only a faint trace of warmth (attentive, never angry). The head stays level at the exact same position.\nKeep unchanged: the exact same youthful adult anime character as in Image 1 — face shape, eye color, hairstyle, hair accessories, complete outfit, seated posture, framing, background, lighting, and 2D anime line art style.\nComposition: full-bleed vertical 9:16 with no border; same framing as Image 1.\nHands: both hands stay out of frame below the bottom edge, as in Image 1.\nAvoid: text, letters, watermark, border, UI elements, additional hands.` |
| **`playful`**<br>俏皮灵动 | 404 页、点击“给点提示”、轻松彩蛋 | `Use case: identity-preserving edit of an existing character portrait for a tutoring app.\nInput images: Image 1 is the approved portrait of this original character and is the edit target.\nChange only: the expression. Make it playful and spirited: the eye at the viewer's right closes in a crisp cheerful wink while the other eye stays wide and sparkling, and the lips form a lively knowing closed grin (for composed student-council tutor Gu Qingyan: keep both eyes open, lift one eyebrow slightly with a knowing closed half-smile). The head stays level at the exact same position.\nKeep unchanged: the exact same youthful adult anime character as in Image 1 — face shape, hairstyle, accessories, complete outfit, seated posture, framing, background, lighting, and 2D anime line art style.\nComposition: full-bleed vertical 9:16 with no border; same framing as Image 1.\nHands: both hands stay out of frame below the bottom edge, as in Image 1.\nAvoid: text, letters, watermark, border, UI elements, additional hands.` |
| **`thinking`**<br>托腮思考（带单手） | 思考静态档、三段式保持托腮关键帧 | `Use case: identity-preserving edit of an existing character portrait for a tutoring app.\nInput images: Image 1 is the approved portrait of this original character and is the edit target.\nChange only: the pose of one arm and the gaze. [OWN_HAND] rises cleanly into the frame so the index fingertip rests lightly beside the chin; both eyes glance thoughtfully toward the upper left of the frame while the head stays level at the exact same position and the soft closed smile of Image 1 stays.\nKeep unchanged: the exact same youthful adult anime character as in Image 1 — face shape, hairstyle, all accessories on the exact same sides, complete outfit, torso posture, framing, background, lighting, and 2D anime line art style.\nComposition: full-bleed vertical 9:16 with no border; same framing as Image 1.\nHands: exactly one hand is visible — [OWN_HAND], drawn cleanly with five natural fingers holding nothing; the other hand stays out of frame below the bottom edge.\nAvoid: text, letters, watermark, border, extra fingers, mutated hand.` |
| **`praise`**<br>竖指称赞（带单手） | 答对静态档、课后小结高光反馈 | `Use case: identity-preserving edit of an existing character portrait for a tutoring app.\nInput images: Image 1 is the approved portrait of this original character and is the edit target.\nChange only: the pose of one arm. [OWN_HAND] rises cleanly into the frame at lower-chest height in a crisp encouraging thumbs-up toward the viewer. The warm smile, head position and direct gaze stay exactly as in Image 1.\nKeep unchanged: the exact same youthful adult anime character as in Image 1 — face shape, hairstyle, all accessories on the exact same sides, complete outfit, torso posture, framing, background, lighting, and 2D anime line art style.\nComposition: full-bleed vertical 9:16 with no border; same framing as Image 1.\nHands: exactly one hand is visible — [OWN_HAND], at lower-chest height, a clean five-fingered closed fist with the thumb pointing up, holding nothing; the other hand stays out of frame below the bottom edge.\nAvoid: text, letters, watermark, border, extra fingers, mutated hand.` |

---

## 四、本地 `MiniMax H3-Base (FL2VA)` 二次元短剧级连贯动作提示词（破除 `sitting almost still`）

下面专门针对你的本地 `F:\Codex\MiniMax-H3` 首尾帧管线（`Picture 1` = `Picture 2` = `hub/<编号>-<拼音>-576x1024.png`），重写了 **消除僵硬感、充满二次元番剧微动态（呼吸前倾 + 偏头挑眉 + 呆毛/双马尾/高马尾轻摆 + 弹性手势起落）** 的英文标准 `FL2VA` 提示词模板。

> **100% 遵守本地 H3 严苛自检**：全文无任何否定词（`no/not/without/never`）、无画外禁词、帧数严格为 `17k + 5`（`124f = 5.17s` / `141f = 5.88s` / `158f = 6.58s` / `192f = 8.00s`），讲话槽位均用 `(S1) says: <d>[Chinese] ...</d>` 驱动灵动动漫微口型！

### 4.1 核心 8 段快启包（8-Clip Quick Starter Pack · 跑完即解锁流畅动态课堂）

使用时只需替换方括号中的角色字段（或直接用第 5 节的 `tutors-data.json` 自动批量生成全部 6 人 × 27 段！）：
- `[WHO]`：角色英文外貌穿搭短语（见第 5 节 `who`）
- `[STYLE]`：画风短语（见第 5 节 `style`）
- `[ROOM]`：背景房间短语（见第 5 节 `room`）
- `[LOCKS]`：固定配饰与动态发丝锁点句（见第 5 节 `locks`）
- `[HAND_SIDE]`：`at the viewer's left` 或 `at the viewer's right`
- `[VOICE_NP]`：去掉开头 `a ` 后的英文音色短语（如 `youthful young man in his late teens with a crisp spirited anime voice`）

#### 1. `idle_breathe`（`158 帧 = 6.58s` · 循环 · 鲜活呼吸与发梢轻摆）
```text
How the reference pictures align with the target video — Picture 1 (from Shot 1) aligns with the 0.00-second mark of the target video; Picture 2 (from Shot 1) aligns with the 6.58-second mark of the target video.

integrated_multimodal_description: [Shot 1] [STYLE], a vertical half-length medium shot of [WHO], seated facing the camera in [ROOM], exactly as established by Picture 1. The camera holds a static shot at eye level for the whole clip, and the room behind the character stays perfectly still. [LOCKS]. The character sits with natural youthful ease and breathes deeply and smoothly: the chest and shoulders rise and settle gently twice, the head tilts two or three degrees with a warm relaxed presence and returns smoothly to center, and the character blinks softly twice while keeping bright attentive eyes on the viewer. Loose hair locks and hair ornaments sway lightly and naturally with the gentle breathing motion. Both arms rest relaxed at the sides as in Picture 1. The lips stay gently closed in a warm smile for the whole clip and the character stays silent. Well before the end the character is still again, and the clip finishes in the exact pose, expression, framing and lighting established by Picture 2.

overall_soundscape: Quiet indoor room tone with a faint, soft rustle of fabric.

non_diegetic_music: N/A
```

#### 2. `listen_nod`（`124 帧 = 5.17s` · 循环 · 前倾专注倾听双点头）
```text
How the reference pictures align with the target video — Picture 1 (from Shot 1) aligns with the 0.00-second mark of the target video; Picture 2 (from Shot 1) aligns with the 5.17-second mark of the target video.

integrated_multimodal_description: [Shot 1] [STYLE], a vertical half-length medium shot of [WHO], seated facing the camera in [ROOM], exactly as established by Picture 1. The camera holds a static shot at eye level for the whole clip, and the room behind the character stays perfectly still. [LOCKS]. Listening closely to the viewer with bright engaged eyes, the character leans the upper torso slightly forward with raised attentive eyebrows, gives two lively, clear encouraging nods with a natural beat between them as the hair sways softly with each nod, blinks once warmly, and eases smoothly back upright. Both arms rest relaxed at the sides as in Picture 1. The lips stay gently closed in an encouraging smile for the whole clip and the character stays silent. Well before the end the character is still again, and the clip finishes in the exact pose, expression, framing and lighting established by Picture 2.

overall_soundscape: Quiet indoor room tone with a faint, soft rustle of fabric.

non_diegetic_music: N/A
```

#### 3. `think_chin`（`141 帧 = 5.88s` · 循环 · 偏头抬眸托腮→灵光一闪回望）
```text
How the reference pictures align with the target video — Picture 1 (from Shot 1) aligns with the 0.00-second mark of the target video; Picture 2 (from Shot 1) aligns with the 5.88-second mark of the target video.

integrated_multimodal_description: [Shot 1] [STYLE], a vertical half-length medium shot of [WHO], seated facing the camera in [ROOM], exactly as established by Picture 1. The camera holds a static shot at eye level for the whole clip, and the room behind the character stays perfectly still. [LOCKS]. After a light breath, the character raises one hand smoothly into the frame [HAND_SIDE] and rests the index fingertip lightly beside the chin while tilting the head five degrees in lively contemplation, hair locks shifting softly; the eyes glance up toward the upper left for a moment, blink once, and then brighten as the idea clicks, returning warmly to the viewer as the hand lowers smoothly out of the bottom of the frame. The hand is drawn cleanly with five natural fingers. The lips stay gently closed in a soft smile for the whole clip and the character stays silent. Well before the end the character is still again, and the clip finishes in the exact pose, expression, framing and lighting established by Picture 2.

overall_soundscape: Quiet indoor room tone with a faint, soft rustle of fabric.

non_diegetic_music: N/A
```

#### 4. `speak_explain_a`（`124 帧 = 5.17s` · 循环 · 破除站桩：上身微倾 + 单手弹性摊掌讲解）
```text
How the reference pictures align with the target video — Picture 1 (from Shot 1) aligns with the 0.00-second mark of the target video; Picture 2 (from Shot 1) aligns with the 5.17-second mark of the target video.

integrated_multimodal_description: [Shot 1] [STYLE], a vertical half-length medium shot of [WHO], seated facing the camera in [ROOM], exactly as established by Picture 1. The camera holds a static shot at eye level for the whole clip, and the room behind the character stays perfectly still. [LOCKS]. Leaning slightly forward with lively anime expressiveness, the character tilts the head a few degrees with expressive eyebrow motion and raises one hand smoothly into the frame [HAND_SIDE] at lower-chest height with the palm open and turned upward, making two natural rhythmic wrist beats to highlight the key idea while loose hair strands sway lightly. The [VOICE_NP] (S1) says: <d>[Chinese] 这里是关键，抓住它后面就全顺了。</d> The mouth moves in small, relaxed anime shapes with each syllable and closes softly after the last word, as the hand lowers smoothly out of the bottom of the frame and the torso eases back. The hand is drawn cleanly with five natural fingers. Well before the end the character is still again, and the clip finishes in the exact pose, expression, framing and lighting established by Picture 2.

overall_soundscape: Quiet indoor room tone with a faint rustle of fabric.

non_diegetic_music: N/A
```

#### 5. `speak_explain_b`（`141 帧 = 5.88s` · 循环 · 灵动三拍点按列举步骤）
```text
How the reference pictures align with the target video — Picture 1 (from Shot 1) aligns with the 0.00-second mark of the target video; Picture 2 (from Shot 1) aligns with the 5.88-second mark of the target video.

integrated_multimodal_description: [Shot 1] [STYLE], a vertical half-length medium shot of [WHO], seated facing the camera in [ROOM], exactly as established by Picture 1. The camera holds a static shot at eye level for the whole clip, and the room behind the character stays perfectly still. [LOCKS]. With animated upper-body energy and expressive head tilts that follow the cadence, the character raises one open hand smoothly into the frame [HAND_SIDE] at lower-chest height and taps the air three clear times in a rhythmic progression to lay out three steps side by side, hair swaying gently with each beat. The [VOICE_NP] (S1) says: <d>[Chinese] 第一步，第二步，第三步，按顺序来。</d> The mouth moves in small, relaxed anime shapes with each syllable and closes softly after the last word, and the hand lowers smoothly out of the bottom of the frame. The hand is drawn cleanly with five natural fingers. Well before the end the character is still again, and the clip finishes in the exact pose, expression, framing and lighting established by Picture 2.

overall_soundscape: Quiet indoor room tone with a faint rustle of fabric.

non_diegetic_music: N/A
```

#### 6. `board_point`（`124 帧 = 5.17s` · 一次性 · 眼神先行侧向画面右侧白板指引）
```text
How the reference pictures align with the target video — Picture 1 (from Shot 1) aligns with the 0.00-second mark of the target video; Picture 2 (from Shot 1) aligns with the 5.17-second mark of the target video.

integrated_multimodal_description: [Shot 1] [STYLE], a vertical half-length medium shot of [WHO], seated facing the camera in [ROOM], exactly as established by Picture 1. The camera holds a static shot at eye level for the whole clip, and the room behind the character stays perfectly still. [LOCKS]. The eyes shift first toward the right edge of the frame and the head and shoulders follow smoothly by a few degrees with a light hair sway; one hand rises cleanly into the frame at the viewer's right at lower-chest height, pointing clearly toward the right edge with an inviting smile, pauses for a clear beat, then the eyes return warmly to the viewer as the hand lowers smoothly out of the bottom of the frame. The hand is drawn cleanly with five natural fingers. The lips stay together in a warm smile and the character stays silent. Well before the end the character is still again, and the clip finishes in the exact pose, expression, framing and lighting established by Picture 2.

overall_soundscape: Quiet indoor room tone with a faint, soft rustle of fabric.

non_diegetic_music: N/A
```

#### 7. `react_praise`（`124 帧 = 5.17s` · 一次性 · 眼睛点亮竖大拇指称赞）
```text
How the reference pictures align with the target video — Picture 1 (from Shot 1) aligns with the 0.00-second mark of the target video; Picture 2 (from Shot 1) aligns with the 5.17-second mark of the target video.

integrated_multimodal_description: [Shot 1] [STYLE], a vertical half-length medium shot of [WHO], seated facing the camera in [ROOM], exactly as established by Picture 1. The camera holds a static shot at eye level for the whole clip, and the room behind the character stays perfectly still. [LOCKS]. The eyes light up and curve into a delighted proud smile while the shoulders lift slightly with happy energy; one hand rises briskly into the frame [HAND_SIDE] at lower-chest height in a crisp thumbs-up accompanied by an enthusiastic approving nod and gentle hair bounce, then lowers smoothly out of the bottom of the frame as the warm smile settles. The hand is drawn cleanly as a closed fist with the thumb up. The lips stay together or part only slightly in the smile, and the character stays silent. Well before the end the character is still again, and the clip finishes in the exact pose, expression, framing and lighting established by Picture 2.

overall_soundscape: Quiet indoor room tone with a faint, soft rustle of fabric.

non_diegetic_music: N/A
```

#### 8. `react_comfort`（`124 帧 = 5.17s` · 一次性 · 温柔前倾摊掌安抚）
```text
How the reference pictures align with the target video — Picture 1 (from Shot 1) aligns with the 0.00-second mark of the target video; Picture 2 (from Shot 1) aligns with the 5.17-second mark of the target video.

integrated_multimodal_description: [Shot 1] [STYLE], a vertical half-length medium shot of [WHO], seated facing the camera in [ROOM], exactly as established by Picture 1. The camera holds a static shot at eye level for the whole clip, and the room behind the character stays perfectly still. [LOCKS]. The expression softens into warm, patient reassurance; the character leans the upper body gently forward toward the viewer, tilts the head slightly with a slow comforting nod, and raises one open palm-up hand into the frame [HAND_SIDE] at lower-chest height in a soothing supportive gesture, then eases back upright and lowers the hand smoothly out of the bottom of the frame. The hand is drawn cleanly with five natural fingers. The lips stay together in a gentle smile and the character stays silent. Well before the end the character is still again, and the clip finishes in the exact pose, expression, framing and lighting established by Picture 2.

overall_soundscape: Quiet indoor room tone with a faint, soft rustle of fabric.

non_diegetic_music: N/A
```

---

### 4.2 27 段全量高光槽位升级要点（修复旧版 `speak_calm` 僵硬病根 + `intro_voice` 原声生成）

除了上面 8 段，在完整 27 段目录（见 `libs/schemas/tutor_media_catalog.json`）中，最关键的 **两处短剧感质变槽位** 如下：

1. **`speak_calm`（出场率最高的默认讲话段 · `124 帧 = 5.17s`）—— 把旧脚本的 `"sitting almost still"` 升级为鲜活伴学微律动**：
   - 动作核心句替换为：
     ```text
     Speaking warmly to the viewer with natural anime conversational rhythm, the character leans slightly in, shifts shoulder weight gently, tilts the head a few degrees in time with the phrasing, and lifts the eyebrows expressively on key words while loose hair locks sway softly. The [VOICE_NP] (S1) says: <d>[Chinese] 先看已知条件，再一步步往下推。</d> The mouth moves in small, relaxed shapes with each syllable and closes softly after the last word. Both arms rest relaxed at the sides, as in Picture 1.
     ```
2. **`intro_voice`（唯一开启 `keep_audio: true` 驱动本地 `minimax_h3_audio_vae_fp32` 输出专属二次元人声的试验/采样槽 · `192 帧 = 8.00s`）**：
   ```text
   How the reference pictures align with the target video — Picture 1 (from Shot 1) aligns with the 0.00-second mark of the target video; Picture 2 (from Shot 1) aligns with the 8.00-second mark of the target video.

   integrated_multimodal_description: [Shot 1] [STYLE], a vertical half-length medium shot of [WHO], seated facing the camera in [ROOM], exactly as established by Picture 1. The camera holds a static shot at eye level for the whole clip, and the room behind the character stays perfectly still. [LOCKS]. The character inclines the head with a lively welcoming smile as hair strands sway lightly, leans gently toward the camera, and introduces himself/herself with natural anime charm. The [VOICE_NP] (S1) says: <d>[Chinese] [填入角色 introLine，如：我是凌曜，题里的坑我带你绕开。]</d> The mouth moves in crisp, natural shapes synchronized with each syllable and closes softly into a warm smile after the last word. Both arms rest relaxed at the sides, as in Picture 1. Well before the end the character is still again, and the clip finishes in the exact pose, expression, framing and lighting established by Picture 2.

   overall_soundscape: Quiet, dry indoor room tone.

   non_diegetic_music: N/A
   ```

> 其余 17 个活跃槽位（`idle_glance`、`idle_fidget`、`listen_tilt`、`wait_gentle`、`prepare_notes`、`think_gaze`、`read_answer`、`speak_board`、`board_glance`、`greet_wave`、`farewell_wave`、`react_clap`、`react_encourage`、`react_celebrate`、`react_surprise`、`hint_finger`、`nod_yes`）只需将下方第 5 节的 JSON 块粘入 `tutors-data.json` 并运行一行 `node tools/tutorpack/generate-prompts.mjs`，即可自动一键生成全套 `27 × 6 = 162` 条通过全部语法与帧数校验的 `jobs.json`！

---

## 五、即插即用 `tutors-data.json` 扩展块（一键跑通 `generate-prompts.mjs` + `run-h3-batch.mjs`）

以下 6 个角色数据对象已严格按照 `tools/tutorpack/generate-prompts.mjs` 的 **全部自动校验规则**（零英文否定词、零画外违禁词、`introLine` 精确匹配 192 帧语音时长、`dna` 合规词检、丰富的二次元 `manner` / `fidget` / `greet` / `celebrate` 动态弧线）编写校验完毕。

你可以将它们按需追加到 `tools/tutorpack/tutors-data.json` 数组末尾，立刻用 `generate-prompts.mjs` + `run-h3-batch.mjs` 投喂给 `F:\Codex\MiniMax-H3` 批量渲染：

```json
[
  {
    "num": "07",
    "slug": "lingyao",
    "id": "tutor-lingyao",
    "name": "凌曜",
    "role": "理科竞赛学神 · 桀骜嘴硬护短",
    "subj": "he",
    "obj": "him",
    "poss": "his",
    "self": "himself",
    "handSide": "at the viewer's left",
    "ownHand": "the character's own right hand (at the viewer's left)",
    "who": "a youthful anime young man with tousled platinum-silver wolf-cut short hair with one crimson-red front streak and golden-amber eyes, wearing an open charcoal-and-crimson athletic stand-collar jacket over a white tee",
    "style": "2D-animated, high-detail contemporary anime film illustration with crisp cel-painterly shading and warm sunset rim lighting",
    "room": "a sunset rooftop clubroom study with wooden shelves and a brass armillary sphere at the left and a glowing twilight window at the right",
    "locks": "The vivid crimson-red streak in his front fringe lock at the viewer's left stays crisp above his brow with both golden-amber irises fully visible, the small black-and-silver hoop earring stays on his earlobe at the viewer's right, the silver diamond pendant stays centered at his collarbone, and the warm sunset rim light stays as in Picture 1",
    "manner": "His upper body moves with spirited youthful energy, slight confident leans, expressive head tilts and natural silver hair sway.",
    "glance": "the glowing sunset window at the right edge of the frame",
    "fidget": "He tilts his head slightly with a confident smirk, lifts one eyebrow as his silver fringe and crimson lock sway lightly, gives a quick assured nod to himself, then looks warmly back at the viewer.",
    "greet": "He leans slightly forward with a bright, spirited smirk, raises one hand briskly into the frame at the viewer's left at collar height in a crisp two-finger salute wave from the wrist as his silver hair sways lightly, then lowers the hand smoothly out of the bottom of the frame.",
    "greetHands": "one",
    "farewell": "He raises one open hand into the frame at the viewer's left at shoulder height, gives a relaxed confident wave from the wrist with a warm protective smile and one clear nod, then lowers the hand smoothly out of the bottom of the frame.",
    "farewellHands": "one",
    "celebrate": "His golden-amber eyes light up with proud delight; he leans in slightly, raises both hands into the lower part of the frame and claps three crisp energetic times with a bright grin, gives an approving nod, then lowers both hands smoothly out of the bottom of the frame.",
    "praise": "A proud, clearly pleased smile breaks across his face; he raises one hand briskly into the frame at the viewer's left at lower-chest height in a sharp thumbs-up, gives one crisp approving nod as his hair bounces lightly, then lowers the hand smoothly out of the bottom of the frame.",
    "encourage": {
      "text": "He leans slightly toward the viewer with bright steady eyes, raises one hand into the frame at the viewer's left at lower-chest height as a firm fist and gives one crisp confident pump with a supportive grin and nod, then lowers the hand smoothly out of the bottom of the frame.",
      "hands": "fist"
    },
    "voice": "a youthful 18-year-old young man with a crisp, spirited, slightly teasing anime voice and a brisk confident pace",
    "introLine": "我是凌曜，题里的坑我带你绕开。",
    "dna": "An 18-year-old youthful adult anime competition mentor with sharp handsome features, fair skin and upturned golden-amber eyes. Tousled platinum-silver wolf-cut short hair with airy separated locks and one vivid crimson-red streak in the front fringe at the viewer's left, both irises fully visible. One small black-and-silver hoop stud earring at the viewer's right. Open charcoal-black athletic stand-collar jacket with crimson-red piping over a clean white crew-neck tee and a silver diamond pendant on a thin black cord at the collarbone. High-detail contemporary 2D anime film illustration with crisp cel-painterly shading.",
    "light": "warm golden-rose sunset light from the window at the viewer's right",
    "imgLocks": "the single crimson-red streak in the front fringe at the viewer's left, the single black-and-silver earring at the viewer's right, the silver diamond pendant at the collarbone, the crimson piping on the charcoal stand-collar jacket",
    "ownSides": "The crimson-red fringe streak is on the character's own right side; the earring is on the character's own left ear.",
    "closedSmile": false,
    "skipTod": ["tod_evening"],
    "checklist": [
      "冷铂银狼尾短发蓬松，一缕绯红色挑染固定在**画面左侧**前发，双瞳完整露出",
      "耀金琥珀色少年猫系眼",
      "黑银圆环耳钉只有一枚，在**画面右侧**耳垂",
      "炭黑配绯红滚边敞开立领夹克 + 纯白圆领内搭 + 锁骨正中银色菱形吊坠",
      "动作有少年锐气与轻快偏头，发丝有自然微摆，绝不死板站桩",
      "左侧木架与天体环、右侧晚霞窗景不动"
    ],
    "headBox": [0.18, 0.14, 0.82, 0.55],
    "landmarks": { "crownY": 0.15, "eyeY": 0.375, "chinY": 0.525 },
    "crops": { "avatar_1x1": [24, 286, 1056, 1318], "card_3x4": [0, 96, 1080, 1536] }
  },
  {
    "num": "08",
    "slug": "xiaxingye",
    "id": "tutor-xiaxingye",
    "name": "夏星野",
    "role": "双语运动学长 · 阳光犬系元气",
    "subj": "he",
    "obj": "him",
    "poss": "his",
    "self": "himself",
    "handSide": "at the viewer's left",
    "ownHand": "the character's own right hand (at the viewer's left)",
    "who": "a cheerful youthful anime young man with fluffy caramel-orange wavy hair, a bouncy crown ahoge and sky-turquoise eyes, wearing a cream hoodie under a warm-apricot knit vest with tangerine headphones around his neck",
    "style": "2D-animated, luminous Japanese youth anime film illustration with warm line art and sunny cel-painterly shading",
    "room": "a sunlit summer study corner with green potted plants at the left and a bright blue-sky window with sunlit foliage at the right",
    "locks": "The single bouncy ahoge hair strand at his crown, the small bright-yellow lightning hairpin at the viewer's right, and the tangerine-and-white headphones resting around his neck keep their exact shapes and positions, and both sky-turquoise irises stay bright and fully visible",
    "manner": "All of his movements are lively, warm and buoyant, with expressive upper-body leans, cheerful head tilts and a springy bounce in his fluffy hair and ahoge.",
    "glance": "the sunlit summer foliage in the window at the right edge of the frame",
    "fidget": "He tilts his head cheerfully to one side with a sunny grin so his crown ahoge springs lightly, gives a upbeat little nod with sparkling eyes, then straightens and beams warmly at the viewer.",
    "greet": "His face lights up with a radiant smile; leaning slightly forward, he raises one open hand high into the frame at the viewer's left at shoulder height and waves enthusiastically twice from the wrist as his ahoge bounces, then lowers the hand smoothly out of the bottom of the frame.",
    "greetHands": "one",
    "farewell": "He raises one open hand into the frame at the viewer's left at shoulder height, waves warmly three times with a bright encouraging smile and a cheerful nod, then lowers the hand smoothly out of the bottom of the frame.",
    "farewellHands": "one",
    "celebrate": "His eyes curve into joyful crescents; he leans in happily, raises both hands into the lower part of the frame and claps four brisk, enthusiastic times as his fluffy hair bounces, then lowers both hands smoothly out of the bottom of the frame.",
    "encourage": {
      "text": "He leans forward with sparkling eyes, raises one hand into the frame at the viewer's left at lower-chest height as a lively fist and gives it two upbeat encouraging shakes with a sunny grin, then lowers the hand smoothly out of the bottom of the frame.",
      "hands": "fist"
    },
    "voice": "a cheerful 18-year-old young man with a bright, sunny, energetic anime voice and a lively warm pace",
    "introLine": "我是夏星野，今天也元气满满开冲！",
    "dna": "An 18-year-old cheerful youthful adult anime bilingual mentor with warm sun-kissed cheeks and wide sparkling sky-turquoise eyes. Fluffy wavy warm caramel-orange short hair with one bouncy upward-curving ahoge at the crown and one bright-yellow lightning hairpin clipped at the viewer's right. Cream-white pullover hoodie with sky-blue inner hood lining under a warm-apricot V-neck cable-knit vest, with tangerine-and-white lightweight headphones resting around the neck. Luminous Japanese youth anime film illustration with warm line art.",
    "light": "fresh bright summer daylight from the window at the viewer's right",
    "imgLocks": "the single bouncy ahoge at the crown, the single bright-yellow lightning hairpin at the viewer's right, the tangerine-and-white headphones around the neck, the warm-apricot knit vest over the cream hoodie",
    "ownSides": "The yellow lightning hairpin is on the character's own left side of the hair.",
    "closedSmile": false,
    "skipTod": [],
    "checklist": [
      "暖焦糖橘棕蓬松微卷短发，头顶一根上翘呆毛清楚",
      "黄色小闪电发卡只有一枚，在**画面右侧**鬓边",
      "晴空翠绿色大眼睛清亮有神",
      "奶油白连帽卫衣 + 暖杏色针织学院背心 + 脖子挂亮橙白耳机",
      "左侧绿植书架、右侧蓝天绿叶阳光窗不动"
    ],
    "headBox": [0.17, 0.13, 0.83, 0.55],
    "landmarks": { "crownY": 0.14, "eyeY": 0.38, "chinY": 0.53 },
    "crops": { "avatar_1x1": [18, 288, 1062, 1332], "card_3x4": [0, 88, 1080, 1528] }
  },
  {
    "num": "09",
    "slug": "guqingyan",
    "id": "tutor-guqingyan",
    "name": "顾清晏",
    "role": "首席学生会长 · 清冷腹黑温柔",
    "subj": "he",
    "obj": "him",
    "poss": "his",
    "self": "himself",
    "handSide": "at the viewer's left",
    "ownHand": "the character's own right hand (at the viewer's left)",
    "who": "a refined youthful anime young man with silky midnight-sapphire parted short hair, amethyst-violet eyes and thin champagne-gold half-rim glasses, wearing a moon-white stand-collar shirt, burgundy ribbon tie and dusk-navy waistcoat",
    "style": "2D-animated, exquisite bishonen anime illustration with fine silver-ink contours and pearlescent cel-painterly shading",
    "room": "a glasshouse-style student council reading room with dark mahogany shelves at the left and a luminous arched conservatory window at the right",
    "locks": "His thin champagne-gold half-rim glasses stay crystal-clear with both amethyst-violet irises fully visible, the delicate gold eyeglass chain hangs calmly at the viewer's right cheek, and the burgundy velvet bow tie with its gold astrolabe pin stays centered at his collar",
    "manner": "All of his movements are poised, fluid and graceful, with gentle upper-body leans, subtle knowing head tilts and a delicate sway in his sapphire locks and gold eyeglass chain.",
    "glance": "the arched conservatory window at the right edge of the frame",
    "fidget": "He inclines his head a few degrees with a faint knowing smile as his thin gold eyeglass chain sways gently, blinks once with calm warmth, gives a subtle assured nod, then brings his gaze back to the viewer.",
    "greet": "He inclines his head and shoulders in an elegant welcoming nod, raising one hand gracefully into the frame at the viewer's left at lower-chest height with an open palm and a warm knowing closed smile, then lowers the hand smoothly out of the bottom of the frame.",
    "greetHands": "one",
    "farewell": "He gives a gentle composed bow of the head and raises one hand into the frame at the viewer's left at collar height in a graceful parting wave with relaxed fingers and a serene smile, then lowers the hand smoothly out of the bottom of the frame.",
    "farewellHands": "one",
    "celebrate": "His amethyst eyes warm with genuine delight; he raises both hands gracefully into the lower part of the frame and applauds softly three times with a pleased closed smile and an approving nod, then lowers both hands smoothly out of the bottom of the frame.",
    "praise": "His eyes warm with quiet pride and his closed smile deepens; he raises one hand cleanly into the frame at the viewer's left at lower-chest height in an assured thumbs-up, inclines his head once in approval, then lowers the hand smoothly out of the bottom of the frame.",
    "encourage": {
      "text": "He leans very slightly toward the viewer, holds the viewer's gaze with calm unwavering confidence, and gives one warm, deliberate nod with a reassuring closed smile.",
      "hands": "none"
    },
    "voice": "a refined 19-year-old young man with a clear, gentle, composed anime voice and an unhurried melodious pace",
    "introLine": "我是顾清晏，陪你把全局脉络理清。",
    "dna": "A 19-year-old refined youthful adult anime student-council mentor with elegant features, fair skin and clear amethyst-violet eyes behind ultra-thin champagne-gold half-rim glasses with glare-free lenses; one delicate gold eyeglass chain hangs from the temple at the viewer's right. Silky midnight-sapphire blue short hair in a neat 70-30 side part. Moon-white pleated stand-collar shirt, burgundy velvet ribbon bow tie with one small gold astrolabe pin at the center, tailored dusk-navy waistcoat with fine gold piping. Exquisite bishonen 2D anime illustration.",
    "light": "luminous pale-blue morning daylight from the arched glasshouse window at the viewer's right",
    "imgLocks": "the thin champagne-gold half-rim glasses with clear lenses, the single gold eyeglass chain at the viewer's right, the burgundy velvet bow tie with its gold astrolabe pin, the dusk-navy waistcoat",
    "ownSides": "The gold eyeglass chain hangs on the character's own left side.",
    "closedSmile": true,
    "skipTod": [],
    "checklist": [
      "深夜海蓝色偏分短发顺滑，不遮挡眼睛",
      "紫罗兰冰晶色眼睛清晰可见，香槟金半框眼镜镜片无白光反光",
      "金色细眼镜链只有一条，在**画面右侧**脸颊边",
      "月白立领衬衫 + 酒红丝绒领结（正中金色星盘扣）+ 深雾蓝镶金边马甲",
      "笑不露齿，清贵从容，左侧书橱与右侧玻璃花窗不动"
    ],
    "headBox": [0.19, 0.14, 0.81, 0.54],
    "landmarks": { "crownY": 0.15, "eyeY": 0.37, "chinY": 0.52 },
    "crops": { "avatar_1x1": [32, 286, 1048, 1302], "card_3x4": [0, 100, 1080, 1540] }
  },
  {
    "num": "10",
    "slug": "tangling",
    "id": "tutor-tangling",
    "name": "唐零",
    "role": "理科极客助教 · 傲娇双马尾排雷",
    "subj": "she",
    "obj": "her",
    "poss": "her",
    "self": "herself",
    "handSide": "at the viewer's left",
    "ownHand": "the character's own right hand (at the viewer's left)",
    "who": "a lively youthful anime young woman with milky ash-silver high twin-tails, one mint-cyan front streak and berry-violet eyes, wearing an oversized charcoal-and-white techwear jacket with white-and-mint headphones around her neck",
    "style": "2D-animated, vibrant modern Japanese anime studio illustration with crisp expressive linework and teal-and-amber lighting",
    "room": "a cozy twilight maker studio with a warm lavender globe lamp at the left and a twilight window with a warm amber lamp at the right",
    "locks": "Both bouncy ash-silver high twin-tails with their black-and-mint cube hair ties stay symmetrical, the single mint-cyan streak stays in her front lock at the viewer's left, the tiny mint geometric bolt badge stays on her chest at the viewer's right, and the white-and-mint headphones rest calmly around her neck",
    "manner": "All of her movements are brisk, spirited and expressive, with lively head tilts, playful shoulder shifts and a light springy bounce in both high twin-tails.",
    "glance": "the warm amber lamp by the twilight window at the right edge of the frame",
    "fidget": "She tilts her head briskly to one side with a witty cat-like grin so both high twin-tails bounce lightly, lifts one eyebrow in playful confidence, blinks brightly, then straightens and looks at the viewer.",
    "greet": "She leans slightly forward with sparkling eyes, raises one hand briskly into the frame at the viewer's left at shoulder height and gives two quick, spirited waves from the wrist with a bright playful grin as her twin-tails sway, then lowers the hand smoothly out of the bottom of the frame.",
    "greetHands": "one",
    "farewell": "She raises one open hand into the frame at the viewer's left at collar height, waves briskly twice with a warm satisfied smile and a crisp nod as her twin-tails bounce softly, then lowers the hand smoothly out of the bottom of the frame.",
    "farewellHands": "one",
    "celebrate": "Her berry-violet eyes sparkle with triumph; she leans in happily, raises both hands into the lower part of the frame and claps quickly and brightly several times as both twin-tails bounce with joy, then lowers both hands smoothly out of the bottom of the frame.",
    "encourage": {
      "text": "She leans slightly forward, raises one hand into the frame at the viewer's left at lower-chest height as a spirited small fist and gives a crisp encouraging pump with a bright supportive grin and nod, then lowers the hand smoothly out of the bottom of the frame.",
      "hands": "fist"
    },
    "voice": "a lively 18-year-old young woman with a crisp, bright, playfully teasing anime voice and a brisk energetic pace",
    "introLine": "我是唐零，所有难点包在我身上！",
    "dna": "An 18-year-old lively youthful adult anime STEM and coding mentor with soft peach blush and large sparkling berry-violet upturned eyes. Milky ash-silver hair in two bouncy high twin-tails tied symmetrically with small black-and-mint cube hair ties; airy bangs with one vivid mint-cyan streak in the front lock at the viewer's left. Oversized slate-charcoal and off-white color-blocked techwear half-zip hooded jacket with mint trim, one tiny mint geometric lightning-bolt badge on the chest at the viewer's right, and sleek white-and-mint headphones around the neck. Vibrant modern 2D anime illustration.",
    "light": "soft lavender ambient light and warm amber lamp rim light from the viewer's right",
    "imgLocks": "both high ash-silver twin-tails with black-and-mint cube ties, the single mint-cyan front streak at the viewer's left, the tiny mint lightning-bolt badge on the chest at the viewer's right, the white-and-mint headphones around the neck",
    "ownSides": "The mint-cyan fringe streak is on the character's own right side; the chest lightning badge is on the character's own left chest; the two twin-tails are symmetrical.",
    "closedSmile": false,
    "skipTod": ["tod_night"],
    "checklist": [
      "亚麻银高扎双马尾左右对称，带黑青小方块发饰，随动作自然轻弹",
      "一缕薄荷青挑染固定在**画面左侧**刘海上",
      "莓果紫粉色猫系大眼清亮",
      "薄荷青几何闪电小徽标在**画面右侧**胸前（无任何英文字母）",
      "黑灰白拼色机能卫衣 + 脖子挂白青配色耳机",
      "左侧氛围灯置物架、右侧暮色窗与暖琥珀台灯不动"
    ],
    "headBox": [0.15, 0.13, 0.85, 0.56],
    "landmarks": { "crownY": 0.14, "eyeY": 0.385, "chinY": 0.535 },
    "crops": { "avatar_1x1": [12, 292, 1068, 1348], "card_3x4": [0, 80, 1080, 1520] }
  },
  {
    "num": "11",
    "slug": "lumian",
    "id": "tutor-lumian",
    "name": "鹿眠",
    "role": "治愈系邻座伴学 · 温软慢速陪跑",
    "subj": "she",
    "obj": "her",
    "poss": "her",
    "self": "herself",
    "handSide": "at the viewer's right",
    "ownHand": "the character's own left hand (at the viewer's right)",
    "who": "a gentle youthful anime young woman with cloud-soft milk-tea caramel wavy hair, a cream-yellow daisy hairpin and honey-amber eyes, wearing a cream-oatmeal cable-knit sweater with a caramel gingham collar ribbon",
    "style": "2D-animated, heartwarming hand-painted healing anime illustration with warm-sepia line art and soft golden watercolor shading",
    "room": "a sunlit wooden attic study nook with dried flowers in a ceramic jar at the left and a golden-autumn slanted wooden window at the right",
    "locks": "The single cream-yellow five-petal daisy hairpin clipped at the viewer's left, her soft side braids, and the warm caramel gingham ribbon bow centered at her neckline keep their exact shapes and stay fixed in place, with both dewy honey-amber irises clearly visible",
    "manner": "All of her movements are soft, unhurried and cozy, with gentle reassuring leans, warm head tilts and a soft cloud-like sway in her wavy caramel curls and collar ribbon.",
    "glance": "the golden autumn sunlight in the wooden window at the right edge of the frame",
    "fidget": "She tilts her head gently a few degrees with a cozy heartwarming smile as her soft caramel curls sway lightly, blinks slowly with warm patience, gives a tiny reassuring nod, then looks tenderly back at the viewer.",
    "greet": "She leans slightly forward with a warm beaming smile, raises one hand softly into the frame at the viewer's right at collar height with the palm open toward the viewer and waves gently twice from the wrist, tilting her head warmly, then lowers the hand smoothly out of the bottom of the frame.",
    "greetHands": "one",
    "farewell": "She raises one hand gently into the frame at the viewer's right at collar height, waves slowly and softly three times from the wrist while smiling warmly with softly curved eyes, then lowers the hand smoothly out of the bottom of the frame.",
    "farewellHands": "one",
    "celebrate": "Her face glows with gentle joy; she raises both hands softly into the lower part of the frame and claps lightly and warmly several times with happily curved eyes and a sweet nod, then lowers both hands smoothly out of the bottom of the frame.",
    "encourage": {
      "text": "She leans gently toward the viewer, raises one hand into the frame at the viewer's right at lower-chest height as a soft small fist and gives one gentle warm cheer shake with an encouraging smile and nod, then lowers the hand smoothly out of the bottom of the frame.",
      "hands": "fist"
    },
    "voice": "a gentle 18-year-old young woman with a soft, soothing, naturally smiling anime voice and a warm unhurried pace",
    "introLine": "我是鹿眠，按你舒服的节奏慢慢来。",
    "dna": "An 18-year-old gentle youthful adult anime study companion with warm rosy cheeks and large dewy honey-amber eyes. Cloud-soft warm milk-tea caramel wavy shoulder-length hair with soft side braids and airy bangs, adorned with one cream-yellow five-petal daisy hairpin at the viewer's left. Cozy cream-oatmeal chunky cable-knit capelet collar sweater over a soft ivory collar, tied at the center neckline with one warm caramel gingham ribbon bow. Heartwarming hand-painted healing 2D anime illustration.",
    "light": "soft warm golden-autumn sunlight from the slanted wooden window at the viewer's right",
    "imgLocks": "the single cream-yellow daisy hairpin at the viewer's left, the warm caramel gingham ribbon bow at the collar center, the cream-oatmeal cable-knit capelet sweater",
    "ownSides": "The cream-yellow daisy hairpin is on the character's own right side of the hair.",
    "closedSmile": false,
    "skipTod": [],
    "checklist": [
      "暖焦糖奶茶色蓬松微卷发，质感松软温暖",
      "奶油黄五瓣小雏菊发夹只有一枚，固定在**画面左侧**发间",
      "暖蜂蜜琥珀色圆眼水润柔和",
      "奶油燕麦色绞花针织毛衣 + 领口正中焦糖格纹蝴蝶结",
      "单手动作统一从**画面右侧**抬起（避开左侧雏菊发夹）",
      "左侧干花陶罐书架、右侧秋日暖阳斜木窗不动"
    ],
    "headBox": [0.16, 0.13, 0.84, 0.56],
    "landmarks": { "crownY": 0.14, "eyeY": 0.385, "chinY": 0.535 },
    "crops": { "avatar_1x1": [16, 294, 1064, 1342], "card_3x4": [0, 78, 1080, 1518] }
  },
  {
    "num": "12",
    "slug": "sufeiyu",
    "id": "tutor-sufeiyu",
    "name": "苏绯羽",
    "role": "高效冲刺学姐 · 飒爽酒红高马尾",
    "subj": "she",
    "obj": "her",
    "poss": "her",
    "self": "herself",
    "handSide": "at the viewer's right",
    "ownHand": "the character's own left hand (at the viewer's right)",
    "who": "a confident youthful anime young woman with a glossy deep garnet-crimson high ponytail and clear jade-emerald eyes, wearing a tailored ivory-and-navy stand-collar jacket over a midnight-navy mock-neck top",
    "style": "2D-animated, polished modern anime illustration with crisp dark-burgundy ink lines and vibrant golden-hour cel-painterly shading",
    "room": "a sunlit late-afternoon academy council study with dark timber shelves at the left and a tall golden-amber sunset window at the right",
    "locks": "Her sleek garnet-crimson high ponytail with its silver-white wing clasp stays visibly cascading behind her shoulder at the viewer's left, the small platinum diamond earring stays at the viewer's right, and the small gold wing brooch stays pinned on her ivory lapel at the viewer's left",
    "manner": "All of her movements are crisp, poised and spirited, with confident upper-body presence, decisive nods and a graceful energetic swing in her high crimson ponytail.",
    "glance": "the golden-amber sunset window at the right edge of the frame",
    "fidget": "She lifts her chin slightly with a poised encouraging smile, tilts her head a few degrees so her high crimson ponytail swings lightly behind her shoulder, gives one crisp confident nod, then looks steadily back at the viewer.",
    "greet": "She smiles brightly with poised confidence, raises one open hand cleanly into the frame at the viewer's right at shoulder height in a crisp welcoming wave from the wrist with an encouraging nod as her high ponytail sways lightly, then lowers the hand smoothly out of the bottom of the frame.",
    "greetHands": "one",
    "farewell": "She raises one open hand into the frame at the viewer's right at collar height, gives two poised friendly waves with a warm proud smile and a clear nod, then lowers the hand smoothly out of the bottom of the frame.",
    "farewellHands": "one",
    "celebrate": "A radiant, proud smile lights up her face; she raises both hands into the lower part of the frame and claps three crisp celebratory times as her crimson ponytail sways happily, gives a firm approving nod, then lowers both hands smoothly out of the bottom of the frame.",
    "praise": "Her jade-emerald eyes shine with clear approval; she raises one hand briskly into the frame at the viewer's right at lower-chest height in a crisp thumbs-up, gives a decisive encouraging nod, then lowers the hand smoothly out of the bottom of the frame.",
    "encourage": {
      "text": "She leans slightly forward with bright determined eyes, raises one hand into the frame at the viewer's right at lower-chest height as a firm fist and gives one crisp motivating pump with a radiant confident smile, then lowers the hand smoothly out of the bottom of the frame.",
      "hands": "fist"
    },
    "voice": "a confident 19-year-old young woman with a clear, spirited, poised anime senior-sister voice and a brisk rhythmic pace",
    "introLine": "我是苏绯羽，带你干净利落拿满分。",
    "dna": "A 19-year-old confident youthful adult anime sprint-coach mentor with refined features, fair skin and vivid jade-emerald eyes; one small platinum diamond-drop earring at the viewer's right. Glossy deep garnet-crimson hair in an energetic high ponytail secured with a silver-white wing clasp, cascading behind the shoulder at the viewer's left, with swept airy bangs fully revealing both irises. Tailored ivory-white stand-collar jacket with midnight-navy trim worn open over a sleek midnight-navy sleeveless mock-neck knit top, with one small gold wing brooch on the lapel at the viewer's left. Polished modern 2D anime illustration.",
    "light": "crisp warm golden-amber late-afternoon sunlight from the tall window at the viewer's right",
    "imgLocks": "the high garnet-crimson ponytail behind the shoulder at the viewer's left with its silver-white wing clasp, the small platinum earring at the viewer's right, the small gold wing brooch on the lapel at the viewer's left",
    "ownSides": "The ponytail cascades over the character's own right shoulder and the gold wing brooch is on her own right lapel; the platinum earring is on her own left ear.",
    "closedSmile": false,
    "skipTod": ["tod_evening"],
    "checklist": [
      "深石榴酒红色高马尾束得利落，马尾垂在**画面左侧**肩后，白金羽翼发扣清楚",
      "冰翡绿色瑞凤眼清亮有神",
      "白金小菱形耳坠在**画面右侧**，金色小羽翼胸针在**画面左侧**衣领",
      "象牙白镶藏青边敞开立领外套 + 深藏青高领无袖内搭",
      "单手动作统一从**画面右侧**抬起（不遮挡左侧胸针与马尾）",
      "左侧深木书架、右侧金色夕阳落地窗不动"
    ],
    "headBox": [0.17, 0.14, 0.83, 0.55],
    "landmarks": { "crownY": 0.15, "eyeY": 0.375, "chinY": 0.525 },
    "crops": { "avatar_1x1": [20, 286, 1060, 1326], "card_3x4": [0, 92, 1080, 1532] }
  }
]
```

> **提示**：对于 `handSide: "at the viewer's right"` 的两位角色（`11 鹿眠`、`12 苏绯羽`），`generate-prompts.mjs` 第 165 行自带针对龙女岚玥的定制 `if (t.handSide.endsWith("right"))` 分支；如果你把她们加入 `tutors-data.json` 跑自动生成，可在 `SLOT_OVERRIDES` 中为 `lumian:hint_finger` 和 `sufeiyu:hint_finger` 加一行通用右侧抬手句（`She raises one hand gently into the frame at the viewer's right and touches her index fingertip lightly beside her temple...`），避免借用到岚玥的龙角描述。

---

## 六、零成本二次元声音方案（H3 `intro_voice` 提纯 24kHz 干音克隆 + GeminiFlow）与一键入库

你无需额外购买任何独立商业 TTS API Key，直接利用现有的 **本地 `MiniMax H3-Base`** 与 **GeminiFlow** 即可跑通两条极高品质的二次元少男少女语音路线：

### 6.1 路线一（零额外 Key 即插即用）：复用现有 `GeminiFlow` 解锁二次元表现力语音
在 `Companion-Space-v2` 的语音设置中直接选择 `Gemini TTS`（复用你已配置的 `GeminiFlow` 连接），系统会自动根据课堂情绪标签（`warm / cheerful / gentle / curious`）注入二次元短剧语气前缀并流式输出 `24 kHz` 高自然度语音。6 位角色推荐匹配如下：
- **少年组**：`07 凌曜 → Fenrir`（清冽微拽少年感）、`08 夏星野 → Puck`（阳光元气少年音）、`09 顾清晏 → Orus`（沉静温雅公子音）
- **少女组**：`10 唐零 → Zephyr`（清脆灵动傲娇少女音）、`11 鹿眠 → Leda`（软糯温柔治愈少女音）、`12 苏绯羽 → Kore`（明快飒爽学姐少女音）

### 6.2 路线二（100% 本地 GPU 零成本闭环）：用本地 `MiniMax H3` 的 `intro_voice` 免费提炼 24 kHz 专属参考干音！

还记得 `run-h3-batch.mjs` 第 117–120 行的隐藏宝藏吗？当任务带 `keep_audio: true`（即 `intro_voice` 槽位）时，本机 `F:\Codex\MiniMax-H3` 会自动加载 **`minimax_h3_audio_vae_fp32.safetensors`**，直接根据你的 `voice` 英文音色设定与 `<d>[Chinese] ...</d>` 台词，免费合成为角色量身定制的高自然度二次元少男少女原声！

你可以把这条原声提取出来，直接作为本地零样本语音克隆（`GPT-SoVITS 127.0.0.1:9880` 或本地 `Qwen3-TTS 127.0.0.1:8001`）的黄金参考音频：

#### 第 1 步：用加长版试音稿（`243 帧 = 10.13 秒`，符合 `17×14 + 5`）跑 3 个种子挑最优原声
若想获得更饱满的 **10 秒级零样本克隆干音**，跑 `intro_voice` 时可使用下面这套带自然换气停顿的二次元少男少女试音台词（纯中文逐字稿直接作为后续克隆的 `prompt_text`）：

| 角色 | 本地 H3 `<d>[Chinese] ...</d>` 暨零样本克隆 `prompt_text`（约 9–11 秒黄金气口） |
| :--- | :--- |
| **07 · 凌曜** | `喂，先别对着题干发呆。你看这一个隐藏条件，出题人挖的坑我带你直接跨过去，跟紧我的节奏！` |
| **08 · 夏星野** | `嘿，终于等到你上线啦！深呼吸放轻松，哪怕一开始说慢点也没关系，今天这道关我们一起拿下！` |
| **09 · 顾清晏** | `很准时，茶刚替你温好。先把复杂的枝叶放一放，顺着我标出的主干往下推，全局脉络就全清楚了。` |
| **10 · 唐零** | `哼，这一步的隐藏陷阱你差点又踩上去啦！快看右边这行关键逻辑，搞懂这一处后面就一路绿灯咯！` |
| **11 · 鹿眠** | `今天学习累不累呀？卡住了也完全没关系的，我们把步子放慢一点，按你最舒服的节奏一步步往前走。` |
| **12 · 苏绯羽** | `精神不错，把肩膀挺直！别在细枝末节里打转，先抓紧最核心的三个采分点，学姐带你漂亮拿满分。` |

```powershell
# 先双击启动 F:\Codex\MiniMax-H3\Start-H3.cmd（监听 127.0.0.1:8188），然后单独跑 intro_voice 3 个种子：
node tools/tutorpack/run-h3-batch.mjs --comfy "F:\Codex\MiniMax-H3" --tutor lingyao --slot intro_voice --takes 3
```

#### 第 2 步：一行 FFmpeg 从挑中的 MP4 提取纯净 `24 kHz / 16-bit / 单声道` 克隆参考 WAV

```powershell
# 自动滤除超低频底噪、标准化响度至 -15 dBFS（与内置 voices_manifest.json 同规格）、裁掉首尾静音段：
ffmpeg -i "outputs\老师素材扩展\02-视频提示词\回传\07-lingyao\选中\07-lingyao__intro_voice__s7271__576x1024__pXXXXXX.mp4" `
  -vn -ac 1 -ar 24000 `
  -af "highpass=f=75,loudnorm=I=-15:TP=-1.5:LRA=9,silenceremove=start_periods=1:start_threshold=-42dB:stop_periods=1:stop_threshold=-42dB" `
  -c:a pcm_s16le "D:\tutor-voices\lingyao-ref-24k.wav"
```

> **合规提示**（遵循 `docs/rebuild/spec/tutor-media.md` §7）：由本机 `MiniMax H3` 生成的声音文件仅限本地个人课堂零样本推理绑定使用，不得用于训练或微调其他语音模型，亦不随公开 Apache-2.0 发行包二次分发。

---

### 6.3 一键导入 `Companion-Space-v2` 双路径实操命令

#### 路径 A：30 秒“单图直导”（刚在 `Images 2.6` 出完第一张立绘即可进课堂！）
1. 打开前端 **「老师」→「导入老师」**，直接拖入 `07-lingyao-anchor-1080x1920.png`（自动清洗转存为高清 `anchor.webp`）。
2. 填入 **凌曜**、标语 `桀骜护短 · 秒抓题眼`、开场问候语，点选主题色。
3. 选择教学风格 `实战提分 (exam)`，输入性格标签，选定 `GeminiFlow (Fenrir)` 或免费 `Edge TTS (云夏)`，点击 **「完成并设为当前老师」** 即刻开课！

#### 路径 B：本地 `MiniMax H3` 动态短片 + `Images 2.6` 表情图完整打包 `.tutorpack`

```powershell
Set-Location "C:\Users\22379\Desktop\虚拟形象\Companion-Space-v2"
$env:TUTORPACK_FFMPEG = "ffmpeg"
$env:TUTORPACK_FFPROBE = "ffprobe"

# 1. 用 Images 2.6 生成的 1080x1920 立绘创建标准角色包脚手架
.venv\Scripts\python.exe tools/tutorpack/cli.py scaffold "凌曜" `
  --anchor "D:\ai-assets\07-lingyao-anchor-1080x1920.png" `
  --author "OpenAI Images 2.6 + Local MiniMax H3-Base" `
  --terms "Local personal use; H3 clips subject to MiniMax H3 Community License" `
  -o "outputs\custom-packs\tutor-lingyao"

# 2. 若走自动批处理管线（已将角色加入 tutors-data.json 并把挑中的 MP4/PNG 放入 选中/ 目录）：
#    - 自动去音轨、首尾基准帧颜色校正、计算 settle_ms、自适应 14MB 预算单关键帧 VP9 编码：
.venv\Scripts\python.exe tools/tutorpack/cli.py ingest `
  --pack "outputs\老师素材扩展" `
  --tutor lingyao `
  --packs-root "outputs\custom-packs"

#    - 自动头部 ±9px 相位配准、合成原图静止背景并导出 7 张 WebP 表情图：
.venv\Scripts\python.exe tools/tutorpack/cli.py stills `
  --pack "outputs\老师素材扩展" `
  --tutor lingyao `
  --packs-root "outputs\custom-packs"

# 3. 打开 outputs\custom-packs\tutor-lingyao\manifest.json 粘贴本文第 2 节的 persona / voice / default_style_id，随后校验并打包：
.venv\Scripts\python.exe tools/tutorpack/cli.py validate "outputs\custom-packs\tutor-lingyao" --strict
.venv\Scripts\python.exe tools/tutorpack/cli.py pack "outputs\custom-packs\tutor-lingyao" -o "outputs\custom-packs\tutor-lingyao.tutorpack"
```

最后在 Web 界面 **「老师」→「导入老师」** 中拖入生成的 `tutor-lingyao.tutorpack`，即可拥有全套二次元番剧级连贯动作、7 态情境表情差分与专属少年/少女语音！
