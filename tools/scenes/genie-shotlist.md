# G9 场景素材录制清单（Genie 4 / 视频生成模型 / 本地 H3）

> 依据：`调研依据/C-Genie4与世界模型.md`、`任务单-给Gemini.md` G9 与附录 F、元数据契约 `libs/schemas/scene.schema.json`。
> 所有者指令对齐：场景包面向所有赛道与视觉主题（`primary` / `teen` / `adult`）开放使用，不设年龄准入锁；同时严格遵守以下教学与诚实红线：
> 1. **离线录制、本地导入**：学生端永不实时调用 Genie API；所有者录制并下载 MP4 后放入 `<数据目录>/scene_packs/`，随配套 `scene.json` 一并导入，**视频文件不提交进开源仓库**。
> 2. **严格遵守 G-I9 诚实标识**：每条 `scene.json` 必须设置 `"ai_generated": true`，界面固定呈现“AI 生成示意，非真实影像”角标。
> 3. **单点聚焦 + 短时长**：每段只服务 **1 个学习点**，总时长 **≤ 40 秒**（`720p / 24fps`，即 `1280x720`）。
> 4. **画面零可读文字**：Genie 4 及视频模型在文字渲染与精细物理上存在已知漂移；场景内禁止出现路牌、黑板字、单词卡、法条文本等需要学生阅读的文字，所有知识事实由老师口述与白板给出。
> 5. **平稳预设镜头**：采用缓慢推镜、平摇或稳定第一人称缓步，不让学生自由乱逛，降低外在认知负荷与晕动风险。
> 6. **判分边界**：播完后的 `open_question` 仅为**不计分**的开放引导提问；任何计分检查题只能来自教案中已复核的题目。
> 7. **按片段选型**：需要“边走边看 + 会话中实时插入事件（如晴转雨）”的片段使用 **Project Genie (`genie-4`)**；固定短镜头优先使用 **Gemini Omni Flash / Veo (`video-model`)** 或所有者本地 **H3 (`local-h3`)**；未来若制作可点击放置词卡的“记忆宫殿”，改用 **HY-World 2.0 (`hy-world-2`)** 导出 3DGS/GLB（须附腾讯社区许可与 Notice）。

---

## 0. 配套 `scene.json` 导出样例（对照 `libs/schemas/scene.schema.json`）

每条录完下载的 MP4（例如 `karst-cave-01.mp4`），在同一文件夹下保存同名 `scene.json`：

```json
{
  "id": "scene-hook-karst-cave",
  "schema_version": 1,
  "title": "喀斯特地下溶洞水滴地貌示意",
  "source": "genie-4",
  "ai_generated": true,
  "ai_disclosure_label": "AI 生成示意，非真实影像",
  "file": "karst-cave-01.mp4",
  "poster_file": "karst-cave-01-poster.webp",
  "duration_s": 32,
  "resolution": "1280x720",
  "audio": "mute",
  "theme_bands": ["primary", "teen", "adult"],
  "track_ids": ["k12-junior", "k12-senior"],
  "tags": {
    "subject_hint": "geography",
    "unit_hint": "喀斯特地貌与流水溶蚀",
    "mood": "wonder"
  },
  "use": ["unit_hook"],
  "learning_point_count": 1,
  "contains_readable_text": false,
  "open_question": "刚才洞顶滴水落下的位置，和下方石笋的形状有什么对应关系？",
  "license": {
    "terms": "Owner offline recording; verify Google Labs / Gemini API redistribution terms before public sharing.",
    "redistribution": false,
    "checked_at": null
  },
  "recording": {
    "prompt": "First-person slow boat glide inside a tranquil limestone karst cavern...",
    "seed_image": "seeds/karst-cave-16x9.png",
    "camera_path": "Smooth forward glide along underground river at 0.4 m/s, slight upward tilt at 14s.",
    "events": [
      { "t": 0, "text": "Enter illuminated cavern mouth with gentle turquoise water reflections." },
      { "t": 14, "text": "Water droplets fall steadily from hanging stalactites into calm pool ripples." },
      { "t": 26, "text": "Soft warm lantern beam reveals tall limestone columns meeting ceiling and floor." }
    ]
  }
}
```

---

## 1. 单元开场“情境钩子” (`use: ["unit_hook"]`)

> 播放时机：新单元第一节课开场，老师画面切至 24–36 秒情境片；播完立刻切回老师与白板，先问开放问题，再进入本单元知识讲解。

### 1.1 `scene-hook-jiangnan-mist` · 江南水乡晨雾（语文散文 / 古诗词导入）
- **适用赛道 / 主题**：`k12-primary`, `k12-junior`, `k12-senior`｜`primary`, `teen`
- **推荐来源**：`genie-4`｜**时长**：`30s`｜**音频**：`mute`（由老师旁白导入）
- **起始图提示词 (16:9 Seed)**：`Tranquil traditional Jiangnan canal town at soft misty dawn, stone arch bridge over still pale-jade water, whitewashed walls with dark grey tiled roofs, a single wooden rowing boat moored quietly, soft watercolor cinema lighting, no people, no shop signs or text.`
- **录制提示词**：`Smooth eye-level camera gliding gently along a misty Jiangnan stone canal bank at dawn. Soft fog drifts over calm water reflecting white walls and dark roof tiles, willow branches sway lightly in a breeze. Painterly cinematic realism, calm quiet mood, zero readable signs or lettering.`
- **镜头路线**：沿石板河岸匀速缓推（`W` 键轻按匀速），16 秒处微微向右平摇望向拱桥倒影。
- **事件时间点**：
  - `t = 0s`：晨雾笼罩青石河岸，水面平如镜。
  - `t = 12s`：微风拂过岸边垂柳，一叶空木船在水面轻轻荡开细纹。
  - `t = 22s`：淡金色晨光穿透薄雾洒在石拱桥顶。
- **看完开放提问**：`画面里哪些细节最先让你觉得“安静”？如果只挑两个词来写这段晨景，你会选哪两个？`

### 1.2 `scene-hook-karst-cave` · 喀斯特地下溶洞（地理 / 自然科普导入）
- **适用赛道 / 主题**：`k12-junior`, `k12-senior`｜`teen`
- **推荐来源**：`genie-4`｜**时长**：`32s`｜**音频**：`mute`
- **起始图提示词 (16:9 Seed)**：`Natural limestone karst cave interior with clear emerald underground stream, subtle stalactites hanging from ceiling and rounded stalagmites rising from damp stone floor, gentle warm indirect lighting, realistic documentary photography look, no tourists, no signs, no text.`
- **录制提示词**：`Steady slow forward camera glide along a quiet underground river inside a limestone karst cavern. Soft indirect light illuminates damp stalactites dripping into clear water and textured stalagmites below. Calm documentary visual style, no people, no text.`
- **镜头路线**：沿地下暗河中线匀速缓推，14 秒处缓慢仰角 15° 扫过钟乳石顶，24 秒回平。
- **事件时间点**：
  - `t = 0s`：进入柔和微光照亮的溶洞通道。
  - `t = 14s`：洞顶水滴连续滴落，在清澈水面激起同心涟漪。
  - `t = 26s`：暖色侧光照出上下衔接的石柱轮廓。
- **看完开放提问**：`刚才洞顶滴水落下的位置，和下方石笋的形状有什么对应关系？`（随后由白板给出碳酸钙溶解与沉积化学式，不靠视频教科学细节）

### 1.3 `scene-hook-bamboo-courtyard` · 古代书院青竹庭院（历史 / 文言文导入）
- **适用赛道 / 主题**：`k12-junior`, `k12-senior`, `lawmaster`｜`teen`, `adult`
- **推荐来源**：`video-model`（或 `genie-4`）｜**时长**：`28s`｜**音频**：`mute`
- **起始图提示词 (16:9 Seed)**：`Quiet classical East Asian timber academy courtyard in soft morning sun, stone pathway flanked by slender green bamboo, open wooden veranda with blank uninscribed bamboo scroll mat on a low table, calm atmospheric cinema frame, no people, no plaques, no calligraphy or text.`
- **录制提示词**：`Slow steady camera dolly forward across a sunlit classical timber courtyard framed by gentle swaying green bamboo toward a peaceful wooden veranda with a clean blank wooden study table. Warm soft morning sunlight, serene historical ambiance, zero inscriptions or readable text.`
- **镜头路线**：正中沿青石小径匀速缓推至廊下矮几前停稳。
- **事件时间点**：
  - `t = 0s`：推入青石庭院，竹影落满院墙。
  - `t = 14s`：微风吹动竹叶，檐下光斑轻轻晃动。
  - `t = 24s`：镜头稳停于回廊木几前。
- **看完开放提问**：`想象自己坐在这张廊下木几前听讲，读这篇古文时你最先想弄清哪个人物的处境？`

### 1.4 `scene-hook-geometry-atrium` · 光影几何拱廊（数学空间想象导入）
- **适用赛道 / 主题**：`k12-primary`, `k12-junior`, `k12-senior`｜`primary`, `teen`
- **推荐来源**：`video-model`｜**时长**：`26s`｜**音频**：`mute`
- **起始图提示词 (16:9 Seed)**：`Minimalist sunlit white limestone architectural atrium with symmetrical vaulted arches, circular skylight casting crisp geometric light bands across tiled floor, calm architectural photography style, no people, no signage, no text.`
- **录制提示词**：`Slow smooth horizontal pan and gentle forward glide inside a bright minimalist limestone vaulted gallery as sunlight shifts slowly through an overhead circular oculus, sweeping clean geometric light-and-shadow projections across the floor tiles. Calm architectural cinema look, no people, no text.`
- **镜头路线**：由廊道左端匀速向右前弧线滑行，保持水平不晃动。
- **事件时间点**：
  - `t = 0s`：对称拱廊与圆形天窗光束呈现初始投影。
  - `t = 12s`：天窗太阳高度角缓慢变化，地面椭圆光斑随之拉长移动。
  - `t = 22s`：镜头收稳于拱顶对称轴中心。
- **看完开放提问**：`太阳角度改变时，地面那块光斑的形状发生了什么变化？我们在白板上把它的投影画出来看看。`

---

## 2. 看图写话与情境写作 (`use: ["picture_writing"]` / `["before_after"]`)

> 特别发挥 Genie 4 的**实时文字事件（World Events）**能力：在同一连续镜头内触发天气或场景转折，天然构成记叙文“起因—经过—变化”或议论文议题导入。

### 2.1 `scene-write-park-kite-rain` · 公园放风筝遇阵雨（小学看图写话）
- **适用赛道 / 主题**：`k12-primary`｜`primary`
- **推荐来源**：`genie-4`｜**时长**：`34s`｜**音频**：`mute`
- **起始图提示词 (16:9 Seed)**：`Bright sunny neighborhood park lawn in warm storybook painterly style, a colorful diamond kite flying high in a clear blue sky above green grass and a wooden park bench, distant trees, cheerful family-friendly mood, no text, no close-up faces.`
- **录制提示词**：`Gentle wide-angle view of a sunny green park meadow where a bright yellow-and-blue kite dances in a clear sky above a wooden bench and flowering bushes. Warm storybook illustrated realism, smooth calm motion, no readable text.`
- **镜头路线**：保持平稳广角微推，12 秒处轻微仰拍风筝，22 秒处平缓回落看草坪与凉亭。
- **事件时间点**：
  - `t = 0s`：晴空微风，彩色风筝高高飘扬在草坪上空。
  - `t = 14s`（Genie 实时事件）：`Soft grey rain clouds roll in quickly and wind gusts make the kite dip and sway.`
  - `t = 24s`（Genie 实时事件）：`Light silver raindrops begin falling on the grass while warm sunlight peeks from the horizon.`
- **看完开放提问**：`从晴天突然下起小阵雨，请你按“先—接着—后来”的顺序，用 3 到 5 句话说说刚才公园里发生了什么？`

### 2.2 `scene-write-community-cleanup` · 社区春日环保义工日（初中英语书面表达）
- **适用赛道 / 主题**：`k12-junior`｜`teen`
- **推荐来源**：`genie-4`｜**时长**：`30s`｜**音频**：`mute`
- **起始图提示词 (16:9 Seed)**：`Sunny tree-lined neighborhood park path in spring, clean color-coded blank recycling bins beside a wooden bench, gardening gloves and watering cans resting neatly by fresh flowerbeds, distant silhouette volunteers gardening out of focus, realistic bright daylight, no text or labels on bins.`
- **录制提示词**：`Smooth steady walk-through along a bright sunlit community garden pathway in spring. Freshly planted saplings, colorful flowerbeds, watering cans, and tidy unlabelled sorting bins line the walkway while blurred distant figures water flowers. Bright natural daylight, zero readable text.`
- **镜头路线**：沿社区花园步道匀速缓步前行，20 秒处缓停在新栽树苗花坛前。
- **事件时间点**：
  - `t = 0s`：清晨步道略显零乱，花坛旁放着树苗与水壶。
  - `t = 15s`（Genie 实时事件）：`Warm sunlight brightens the garden as newly planted flowers bloom neatly along the clean path.`
  - `t = 26s`：微风拂过焕然一新的社区绿道。
- **看完开放提问**：`如果用英语向笔友介绍一次社区志愿活动，你会怎么描述刚才看到的环境变化与大家的感受？`

### 2.3 `scene-write-city-commute` · 清晨城市通勤潮（高中 / 四六级 / 雅思社会议题写作导入）
- **适用赛道 / 主题**：`k12-senior`, `cet4`, `cet6`, `ielts`｜`teen`, `adult`
- **推荐来源**：`video-model`（或 `genie-4`）｜**时长**：`28s`｜**音频**：`mute`
- **起始图提示词 (16:9 Seed)**：`Elevated wide editorial view of a modern tree-lined avenue at crisp morning rush hour, dedicated green bicycle lane with cyclists alongside quiet electric buses and sunlit pedestrian crosswalks, clean urban design, no readable street signs, no advertisements, no license plate numbers.`
- **录制提示词**：`Slow elevated panoramic glide above a bright modern city boulevard during morning commute. Cyclists flow smoothly down a green bike lane parallel to clean public buses and wide tree-shaded sidewalks. Crisp editorial cinematography, zero readable signage or brand logos.`
- **镜头路线**：高机位缓慢水平平移 25°，俯瞰步行道、非机动车道与公交车道并行画面。
- **事件时间点**：
  - `t = 0s`：清晨微光下自行车道与公交车平稳通行。
  - `t = 14s`：路口绿灯节奏切换，行人有序穿过树荫斑马线。
  - `t = 24s`：拉出街区全貌，展现城市绿化带与公共交通协同。
- **看完开放提问**：`结合刚才看到的城市街道空间分配，你认为改善城市通勤最应该优先投入公共交通还是慢行步道？试着说出两点理由。`

---

## 3. 英语情境听说 (`use: ["situational_english"]`)

> 关键规避（见调研 C §4 #4）：Genie 原生角色对白准确性未解决，且近景说话易口型穿帮。本组片段**一律采用第一人称或中远景镜头**，不出现说话人面部特写，音频设为 `"audio": "replace"`，播放时由应用叠加我方 TTS 对话与字幕。

### 3.1 `scene-eng-airport-gate` · 国际机场出发厅与登机口（雅思口语 / 四六级听力）
- **适用赛道 / 主题**：`ielts`, `cet4`, `cet6`｜`adult`
- **推荐来源**：`genie-4`｜**时长**：`34s`｜**音频**：`replace`（静音循环 + 我方 TTS）
- **起始图提示词 (16:9 Seed)**：`Bright glass-walled international airport departure concourse seen from first-person walking height, sunlit floor-to-ceiling windows showing parked passenger jets on tarmac, distant travelers walking calmly from behind, clean minimalist interior with zero readable departure boards or signs.`
- **录制提示词**：`Steady first-person walk along a bright glass international airport terminal corridor overlooking parked aircraft under soft morning clouds. Distant blurred travelers roll luggage calmly away from camera; no close-up faces, no readable screens or signs.`
- **镜头路线**：第一人称匀速沿玻璃幕墙廊桥缓行至候机座椅区前轻缓停步。
- **事件时间点**：
  - `t = 0s`：沿玻璃窗缓步走向登机口区域。
  - `t = 16s`：窗外一架客机缓缓滑行经过停机坪。
  - `t = 28s`：镜头定格在朝向跑道的明亮候机窗前。
- **看完开放提问**：`You have just arrived at the boarding gate and noticed a schedule change—how would you politely ask the staff for help and describe your next step?`

### 3.2 `scene-eng-university-library` · 大学图书馆阅览大厅（雅思 / 四六级校园情境）
- **适用赛道 / 主题**：`ielts`, `cet4`, `cet6`, `k12-senior`｜`teen`, `adult`
- **推荐来源**：`genie-4`｜**时长**：`32s`｜**音频**：`replace`
- **起始图提示词 (16:9 Seed)**：`Warm sunlit modern university library reading atrium seen from first-person eye level, tall oak bookshelves filled with unlabelled books, long study tables with green reading lamps, distant out-of-focus students reading silently from afar, no signage or text.`
- **录制提示词**：`Gentle first-person glide through a quiet sunlit university library atrium passing rows of oak bookshelves toward a calm sunlit study table near tall windows. Soft warm afternoon light, distant silhouetted readers, zero readable book titles or signs.`
- **镜头路线**：第一人称穿过书架过道，缓行至窗边空自习位前柔和停稳。
- **事件时间点**：
  - `t = 0s`：自书架长廊缓缓步入阅览中庭。
  - `t = 15s`：午后光束斜照在长排木桌与台灯上。
  - `t = 26s`：停步于靠窗空位视角。
- **看完开放提问**：`Imagine describing your ideal quiet study place in a two-minute talk—what details from this library would you highlight first?`

### 3.3 `scene-eng-flat-viewing` · 社区公寓看房租房（雅思口语 / 留学生活情境）
- **适用赛道 / 主题**：`ielts`｜`adult`
- **推荐来源**：`genie-4`｜**时长**：`36s`｜**音频**：`replace`
- **起始图提示词 (16:9 Seed)**：`First-person view entering a bright tidy European-style student apartment living room, tall sash window overlooking leafy brick street, compact wooden dining table, cozy sofa, small kitchenette visible in background, natural daylight, no people, no text.`
- **录制提示词**：`Slow smooth first-person apartment tour stepping from an airy entryway into a bright sunlit living room with a wooden desk by a tall window overlooking green trees, panning gently toward a neat compact kitchenette. Realistic natural daylight, no people, no text.`
- **镜头路线**：第一人称进门缓步走入客厅中央，14 秒慢摇向左看书桌与窗景，26 秒慢摇向右看小厨房。
- **事件时间点**：
  - `t = 0s`：推入明亮客厅，阳光铺满木地板。
  - `t = 14s`：转向靠窗书桌，展示采光与室外绿树街道。
  - `t = 26s`：转向整洁开放式小厨房台面。
- **看完开放提问**：`If you were renting this flat for a semester, what two questions would you ask the landlord right away, and what feature appeals to you most?`

### 3.4 `scene-eng-campus-cafe` · 校园露台咖啡角落（四六级 / 雅思日常对话）
- **适用赛道 / 主题**：`ielts`, `cet4`, `cet6`｜`adult`
- **推荐来源**：`video-model`｜**时长**：`26s`｜**音频**：`replace`
- **起始图提示词 (16:9 Seed)**：`Peaceful sunlit campus courtyard cafe table viewed from seated eye level, two plain ceramic coffee cups on a warm wooden table under dappled tree shade, brick university lawn softly blurred in background, no people close-up, no menu boards or logos.`
- **录制提示词**：`Calm static-to-micro-drift camera from a seated cafe terrace table under gently swaying autumn tree shade, soft steam rising from two plain ceramic cups while dappled sunlight shifts lightly over the wooden tabletop. Natural warm cinematography, zero logos or text.`
- **镜头路线**：极轻微呼吸感缓推（几乎静止），适合作为双人对话的平稳视觉背景。
- **事件时间点**：
  - `t = 0s`：桌面两杯热饮冒出轻柔白气。
  - `t = 13s`：微风轻拂，树叶光斑在木桌面微微晃动。
  - `t = 22s`：平稳收尾便于无缝循环。
- **看完开放提问**：`A classmate just asked how you balance study and rest before an exam—how would you reply naturally in three sentences?`

---

## 4. 老师房间动态背景 (`use: ["room_background", "background"]`)

> 播放时机：今天页、陪伴自习室或候课大厅（开启“动态背景”且未开启 `prefers-reduced-motion` 时）。前端自动降饱和并加柔和景深模糊，绝不抢夺白板或老师注意力。优先用 `video-model` 或 `local-h3` 制作可无缝收尾的慢速循环短片。

### 4.1 `scene-bg-xuechuan-observatory` · 雪川 · 观星书房慢尘光束
- **适用赛道 / 主题**：全赛道｜`primary`, `teen`, `adult`
- **推荐来源**：`video-model`（首尾帧对齐）｜**时长**：`20s`｜**音频**：`mute`
- **起始图**：使用 `tools/scenes/prompts.md` §1-01 雪川基础房间图（16:9）。
- **录制提示词**：`Ultra-gentle static-camera ambient background loop of the pale-blue astronomy reading room from the seed image. Soft sunbeams drift slowly through sheer window curtains as tiny sunlit dust motes float calmly; the brass telescope and celestial globe stay completely still. Translucent watercolor anime style, seamless tranquil pace, no people, no text.`
- **镜头路线**：固定机位极微视差（位移 < 2%），保持画面完全平稳。
- **事件时间点**：`t = 0s` 窗纱轻颤；`t = 10s` 光束微移；`t = 20s` 回到起始光影。
- **配套问题**：无（纯环境背景）。

### 4.2 `scene-bg-chutang-spring-nook` · 初棠 · 晴窗花影微风
- **适用赛道 / 主题**：全赛道｜`primary`, `teen`
- **推荐来源**：`video-model`｜**时长**：`20s`｜**音频**：`mute`
- **起始图**：使用 `tools/scenes/prompts.md` §1-04 初棠基础房间图（16:9）。
- **录制提示词**：`Calm ambient loop of the sunlit pastel reading nook from the seed image. Cream linen curtains billow very softly in a warm spring breeze and gentle dappled blossom shadows sway slowly across the bookshelf. Luminous hand-painted 2D anime style, soothing low-distraction motion, no people, no text.`
- **镜头路线**：固定机位。
- **事件时间点**：`t = 0s` 窗帘轻扬；`t = 10s` 花影缓移；`t = 20s` 复位。
- **配套问题**：无（纯环境背景）。

### 4.3 `scene-bg-panda-bamboo-room` · 团团 · 竹林阳光晃影
- **适用赛道 / 主题**：`k12-primary`｜`primary`
- **推荐来源**：`video-model`｜**时长**：`20s`｜**音频**：`mute`
- **起始图**：使用 `tools/scenes/prompts.md` §1-13 团团基础房间图（16:9）。
- **录制提示词**：`Gentle storybook ambient loop of the cozy wooden bamboo playroom from the seed image. Outside the rounded cottage window, lush green bamboo leaves sway lazily in warm sunlight while soft golden light patches drift calmly across the wooden floor. Soft pastel gouache style, no characters, no text.`
- **镜头路线**：固定机位。
- **事件时间点**：`t = 0s` 窗外竹叶轻摇；`t = 10s` 光斑缓移；`t = 20s` 复位。
- **配套问题**：无（纯环境背景）。

### 4.4 `scene-bg-lawmaster-moot-hall` · 法硕 · 静谧木质模拟法庭空景
- **适用赛道 / 主题**：`lawmaster`｜`adult`
- **推荐来源**：`video-model`（或 `genie-4`）｜**时长**：`24s`｜**音频**：`mute`
- **起始图提示词 (16:9 Seed)**：`Quiet classical warm-oak moot court seminar hall at late afternoon, empty polished timber benches and lectern bathed in tall vertical window sunbeams, dignified academic atmosphere, low-saturation architectural illustration style, no emblems, no people, no text.`
- **录制提示词**：`Ultra-slow calm horizontal drift across an empty warm-oak moot court seminar hall in serene golden late-afternoon light. Tall sunbeams move subtly across polished wooden benches and quiet bookshelves. Dignified restrained editorial lighting, no people, no emblems, no text.`
- **镜头路线**：极缓慢横移（< 5° 视角变化），庄重不晃动。
- **事件时间点**：`t = 0s` 午后斜阳映照橡木席位；`t = 12s` 光尘缓飘；`t = 24s` 稳停。
- **配套问题**：无（可同时用于法硕案例分析课前静音氛围过渡）。

---

## 5. 番茄钟课间漫游 (`use: ["break_roam", "reward"]`)

> 严格约束（G9 §2 & §3）：**只在休息时段出现**，用户可随时在设置中关闭；确定性随完成的专注番茄块解锁/轮播，不作为随机抽卡掉落；每段 ≤ 35 秒，帮助放松眼球与转换心境。

### 5.1 `scene-roam-alpine-meadow` · 高山草甸晴风慢步
- **适用赛道 / 主题**：全赛道｜`primary`, `teen`, `adult`
- **推荐来源**：`genie-4`｜**时长**：`30s`｜**音频**：`keep`（如风声鸟鸣自然；若杂音明显则切 `mute` 叠加本地 CC0 自然白噪音）
- **起始图提示词 (16:9 Seed)**：`Peaceful sunlit alpine meadow path in late spring, wildflowers swaying softly beside a wooden trail, distant snow-dusted peaks under clear blue sky with gentle cumulus clouds, realistic calm cinematography, no people, no signs, no text.`
- **录制提示词**：`Relaxing slow first-person stroll along a sunlit alpine meadow footpath lined with gentle wildflowers looking out toward distant bright snowy mountain peaks and drifting clouds. Smooth stabilized glide, restful eye-relief vista, no people, no text.`
- **镜头路线**：沿草甸木栈道向远山匀速慢走，视线放远舒缓视觉疲劳。
- **事件时间点**：
  - `t = 0s`：微风拂过近处野花草坡。
  - `t = 15s`（Genie 实时事件）：`A soft breeze sends fluffy dandelion seeds drifting lazily across the sunlit meadow.`
  - `t = 28s`：视野停在开阔雪山与云海远景。
- **休息结束轻引导**：`眼睛看远处放松了一会儿，深呼吸一口气，准备开始下一轮专注吗？`

### 5.2 `scene-roam-coastal-lighthouse` · 海岸灯塔落日微澜
- **适用赛道 / 主题**：全赛道｜`primary`, `teen`, `adult`
- **推荐来源**：`genie-4`｜**时长**：`32s`｜**音频**：`keep`（或 `mute` 换本地海浪 CC0 音轨）
- **起始图提示词 (16:9 Seed)**：`Tranquil coastal headland overlooking calm golden sunset ocean, a clean white stone lighthouse standing on a grassy cliff to the right, gentle waves shimmering in warm amber light, soothing cinema photography, no people, no text.`
- **录制提示词**：`Calm stabilized walk along a grassy coastal cliff path approaching a quiet white lighthouse as gentle golden sunset waves roll peacefully below. Soft warm horizon glow, unhurried soothing motion, no people, no text.`
- **镜头路线**：沿草坡海景小径缓行并轻缓望向海平线。
- **事件时间点**：
  - `t = 0s`：暖金色海面波光粼粼。
  - `t = 16s`（Genie 实时事件）：`The sunset sky shifts gently into soft rose-gold as the lighthouse lantern begins to glow warmly.`
  - `t = 30s`：定格于海天暖光与柔亮灯塔。
- **休息结束轻引导**：`伸个懒腰活动一下肩颈，我们回书桌继续下一小步吧。`

### 5.3 `scene-roam-rainy-bookshop` · 雨夜温暖旧书廊
- **适用赛道 / 主题**：全赛道｜`teen`, `adult`
- **推荐来源**：`genie-4`｜**时长**：`30s`｜**音频**：`keep`（或 `mute` 换本地雨声 CC0 音轨）
- **起始图提示词 (16:9 Seed)**：`Cozy quiet wooden bookshop gallery on a rainy evening, warm amber pendant lamps casting soft pools of light over neat unlabelled cloth-bound book spines, rain droplets sliding gently down a tall arched street window at right, serene painterly realism, no people, no readable book titles or text.`
- **录制提示词**：`Slow serene glide down a warm lamp-lit wooden bookshop aisle as gentle evening rain traces soft streaks down the tall glass window at the right. Cozy amber reflections on polished wood floors, zero readable book titles or signs.`
- **镜头路线**：沿书廊中央地毯匀速慢推至雨窗前的暖灯阅览椅。
- **事件时间点**：
  - `t = 0s`：暖黄吊灯照亮安静木书架。
  - `t = 15s`（Genie 实时事件）：`Soft rain patters steadily against the arched window while warm indoor light deepens.`
  - `t = 28s`：镜头安稳停于窗畔暖灯旁。
- **休息结束轻引导**：`听了一小会儿雨声，思路清静了吗？随时可以回到刚才的任务。`

### 5.4 `scene-roam-starlight-camp` · 星空湖畔微光营地
- **适用赛道 / 主题**：全赛道｜`primary`, `teen`, `adult`
- **推荐来源**：`video-model`（或 `genie-4`）｜**时长**：`30s`｜**音频**：`mute`（叠加本地柔和篝火/夜风 CC0 音轨）
- **起始图提示词 (16:9 Seed)**：`Peaceful lakeside meadow under a clear deep-indigo starry sky, a small warm glowing canvas lantern beside a calm mirror-like mountain lake reflecting gentle stars, soft cool-blue and warm-amber palette, soothing storybook realism, no people, no text.`
- **录制提示词**：`Very slow gentle forward drift beside a tranquil starry mountain lake where a warm amber lantern glows softly on the grassy shore and starlight shimmers on the water. Restful night ambiance, no people, no text.`
- **镜头路线**：湖岸草坪极缓慢前推并微微仰角望向星空与湖面倒影。
- **事件时间点**：
  - `t = 0s`：湖面倒映清亮繁星与岸边暖灯。
  - `t = 15s`：一颗柔和流星划过深蓝夜空。
  - `t = 28s`：安静收尾于星湖全景。
- **休息结束轻引导**：`闭眼放松 5 秒钟再睁开，准备好继续了吗？`

---

## 6. 录制与验收核对清单

| 检查项 | 验收标准 |
|---|---|
| 时长与分辨率 | 每条视频 `<= 40s`，`1280x720`（24fps），H.264 MP4 或 VP9 WebM |
| 画面纯净度 | 全片无任何需阅读文字、水印遮挡（SynthID 隐形水印不影响）、无穿模干扰主旨 |
| 诚实标识 | 配套 `scene.json` 必须包含 `"ai_generated": true`，导入时校验通过 `libs/schemas/scene.schema.json` |
| 开放适配 | `theme_bands` 覆盖对应视觉主题，不设年龄准入锁 |
| 音轨规范 | `situational_english` 一律 `"audio": "replace"`；`unit_hook` / `room_background` 默认 `"mute"` |
| 仓库洁净 | MP4/WebM 视频仅放用户本地 `<数据目录>/scene_packs/`，**不提交至开源 Git 仓库** |
