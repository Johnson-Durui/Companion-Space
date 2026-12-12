// Pre-authored material for the public, browser-only lesson.
export const FLAGSHIP_STATIONS = [
  {
    "id": "ppt",
    "shortLabel": "课件精讲",
    "mobile": "课件",
    "title": "一杯水里的物理课",
    "subtitle": "选一页，听导师讲解。",
    "introSpeech": "杯底一直在加热，水温却没有变化。你觉得，热量还在流动吗？",
    "clipSlot": "greet_wave"
  },
  {
    "id": "board",
    "shortLabel": "函数白板",
    "mobile": "白板",
    "title": "同一只摆锤，三种回法",
    "subtitle": "拖动滑块，观察摆锤经过平衡位置的次数。",
    "introSpeech": "试着把阻尼比从零点三慢慢调到一。留意曲线何时不再越过中线。",
    "clipSlot": "speak_explain_a"
  },
  {
    "id": "game-world",
    "shortLabel": "互动游戏",
    "mobile": "游戏",
    "title": "控温实验室",
    "subtitle": "调节温度，也可以试试接通反馈线路。",
    "introSpeech": "试着把温度降到四十二到六十二度之间，连续保持三步。每次操作前，别忘了算上自然升温。",
    "clipSlot": "speak_explain_a"
  },
  {
    "id": "minigames",
    "shortLabel": "随堂闯关",
    "mobile": "闯关",
    "title": "轮到你了",
    "subtitle": "把刚才的实验和背后的原理连起来。",
    "introSpeech": "先选一个概念，再选对应的解释。配对后，你还能从一段实验记录里找出两处错误。",
    "clipSlot": "think_chin"
  },
  {
    "id": "roster",
    "shortLabel": "导师画廊",
    "mobile": "导师",
    "title": "下一堂，跟谁学？",
    "subtitle": "选择一位导师，听听他们怎样开场。",
    "introSpeech": "这里有十九位导师。带播放标记的七位可以直接陪你试课，其余导师可以先预览。",
    "clipSlot": "greet_wave"
  },
  {
    "id": "summary",
    "shortLabel": "学习回顾",
    "mobile": "回顾",
    "title": "你的课堂记录",
    "subtitle": "这次试课的足迹只保留在当前页面。",
    "introSpeech": "回想一下，水温保持不变的时候，热量去了哪里？你可以回到任意一站，再试一次。",
    "clipSlot": "react_celebrate"
  }
];

export const FLAGSHIP_SLIDES = [
  {
    "slideNo": 1,
    "chapter": "动态平衡",
    "headline": [
      "水温没变，",
      "热量还在流动吗？"
    ],
    "title": "水温没变，热量还在流动吗？",
    "subtitle": "假设水每秒吸收 60 焦耳，也散出 60 焦耳。",
    "formula": "吸热 60 W   =   散热 60 W",
    "keyTakeaway": "只要流入和流出的热量相等，水温就能保持不变。",
    "imageUrl": "./assets/slides/slide-01.webp",
    "alt": "洒满阳光的加热板上，一只玻璃杯正冒着热气。",
    "bullets": [
      {
        "heading": "热量的去向",
        "detail": "加热板向水供热，水又把热量传给周围的空气。",
        "speech": "看杯底和杯口。加热板在给水供热，水也一直在向周围散热。"
      },
      {
        "heading": "相等的功率",
        "detail": "每秒吸收 60 焦耳，同时散出 60 焦耳，净吸热为零。",
        "speech": "假如每秒吸收六十焦耳，也散出六十焦耳，水温就能保持不变。温度计看不见往来的热量。"
      },
      {
        "heading": "打破平衡",
        "detail": "如果加热功率不变，开大风阀会怎样？",
        "speech": "开大风阀，水散热更快。如果杯底供热不变，你觉得温度会往哪边走？"
      }
    ]
  },
  {
    "slideNo": 2,
    "chapter": "负反馈",
    "headline": [
      "偏了几度，",
      "就往回调多少吗？"
    ],
    "title": "偏了几度，就往回调多少吗？",
    "subtitle": "目标是 60 °C，实测 64 °C。先算出偏差。",
    "formula": "64 °C − 60 °C  =  +4 °C",
    "keyTakeaway": "传感器读数，控制器比较，执行器朝缩小偏差的方向动作。",
    "imageUrl": "./assets/slides/slide-02.webp",
    "alt": "黄铜仪表的指针和一支铜制感温探头。",
    "bullets": [
      {
        "heading": "测量温度",
        "detail": "温度传感器读到 64 °C，目标温度是 60 °C。",
        "speech": "假设想把水温定在六十度。传感器读到六十四度，水温比目标高了四度。"
      },
      {
        "heading": "比较偏差",
        "detail": "用实测值减去目标值。这里偏差为正，水温偏高。",
        "speech": "我们约定用实测温度减去目标温度。正四度说明水温偏高，需要降温。"
      },
      {
        "heading": "反向调节",
        "detail": "温差决定调节方向，调低多少瓦还要看系统的响应。",
        "speech": "高出四度，不能直接换算成要调低四瓦。先减小加热功率，再测一次。这样不断纠偏，就是负反馈。"
      }
    ]
  },
  {
    "slideNo": 3,
    "chapter": "阻尼",
    "headline": [
      "怎样让摆锤",
      "尽快停在中央？"
    ],
    "title": "怎样让摆锤尽快停在中央？",
    "subtitle": "从同一位置静止释放，观察它会不会越过中点。",
    "formula": "阻尼比 ζ  =  1   临界阻尼",
    "keyTakeaway": "在这个模型中，临界阻尼让摆锤以最快的无振荡方式回到平衡位置。",
    "imageUrl": "./assets/slides/slide-03.webp",
    "alt": "一枚金色摆锤沿着弧形刻度摆回中央。",
    "bullets": [
      {
        "heading": "欠阻尼",
        "detail": "阻尼较小，摆锤反复越过中点，摆幅逐渐减小。",
        "speech": "想象把摆锤拉到一边再松手。阻尼很小时，它会穿过中点，在两侧来回摆动。"
      },
      {
        "heading": "临界阻尼",
        "detail": "阻尼比为 1 时，摆锤快速靠近中点，全程不越过它。",
        "speech": "现在把阻尼比调到一。在这个模型里，摆锤能迅速靠近中点，又不会冲到另一边。"
      },
      {
        "heading": "过阻尼",
        "detail": "阻尼再大些，摆锤虽然不来回摆，靠近中点却更慢。",
        "speech": "如果阻力继续增大，就像在浓稠的糖浆里摆动，回到中间反而更慢。试着在白板上比较一下。"
      }
    ]
  },
  {
    "slideNo": 4,
    "chapter": "控温实验",
    "headline": [
      "进入目标区，",
      "就算稳住了吗？"
    ],
    "title": "进入目标区，就算稳住了吗？",
    "subtitle": "每一步温度都会漂移。下一步还要留在区间内。",
    "formula": "目标 42–62 °C    连续保持 3 步",
    "keyTakeaway": "把每步的升温和调节量一起算进去，才能判断下一步是否仍在目标区。",
    "imageUrl": "./assets/slides/slide-04.webp",
    "alt": "碧蓝的水面上泛起一圈透明的水花。",
    "bullets": [
      {
        "heading": "预判漂移",
        "detail": "导学关每步自然升温 4 °C。先把这部分算进去。",
        "speech": "实验台在持续加热。导学关每走一步，水温都会自然升高四度。"
      },
      {
        "heading": "避免过冲",
        "detail": "从 60 °C 满载降温，下一步是 60 + 4 − 34 = 30 °C。",
        "speech": "比如水温已经降到六十度。这时再满载降温，温度会降到三十度，反而冲过了下限。"
      },
      {
        "heading": "连续保持",
        "detail": "在目标区内试试小幅补偿，连续保持 3 步才能过关。",
        "speech": "第一次进入目标区只是开始。选一个动作，让接下来的读数也留在绿色区间里。"
      }
    ]
  },
  {
    "slideNo": 5,
    "chapter": "迁移应用",
    "headline": [
      "卫星偏了方向，",
      "怎样转回来？"
    ],
    "title": "卫星偏了方向，怎样转回来？",
    "subtitle": "把温度换成指向角，反馈调节依然适用。",
    "formula": "测出偏角，再减小偏角",
    "keyTakeaway": "对准目标后还要继续观测，随时纠正新的偏差。",
    "imageUrl": "./assets/slides/slide-05.webp",
    "alt": "一颗展开太阳能板的卫星正掠过日出的地球。",
    "bullets": [
      {
        "heading": "找准目标",
        "detail": "先确定天线应该朝向哪里，再测量当前指向。",
        "speech": "现在看向太空。卫星的天线要对准目标，首先要知道自己正指向哪里。"
      },
      {
        "heading": "修正指向",
        "detail": "根据指向偏差和转速，控制卫星逐渐转向目标。",
        "speech": "把温度偏差换成角度偏差。控制器结合转速来调节，越靠近目标，越要注意及时减速。"
      },
      {
        "heading": "持续观察",
        "detail": "偏角暂时为零时，卫星可能仍在转动。继续测量，才能保持指向。",
        "speech": "如果天线刚好转到目标方向，卫星却还在转，下一刻就会偏离。这和刚才的控温实验有什么相似之处？"
      }
    ]
  }
];

export const BOARD_PRESETS = [
  { id: "underdamped", label: "欠阻尼", lambda: 0.3, amp: 1, speech: "阻尼很小，曲线会多次穿过中线，振幅逐渐减小。" },
  { id: "critical", label: "临界阻尼", lambda: 1, amp: 1, speech: "阻尼比等于一。摆锤从静止释放后会迅速靠近中心，不会越过中点。" },
  { id: "overdamped", label: "过阻尼", lambda: 2, amp: 1, speech: "继续增加阻尼，曲线不再来回摆动，却要花更久才能接近中线。" },
];

export const FLAGSHIP_WORLDS = [
  {
    id: "thermal_balancer",
    archetype: "system_balancer",
    archetypeLabel: "动态平衡台",
    roleLabel: "系统调控师",
    title: "热负荷动态平衡台",
    summary: "在持续热源自然漂移下，用平滑负反馈将核心温度稳住在 42°C 至 62°C 安全带并保持 3 步。",
    defaultStyle: "neon-instrument",
    targetMin: 42,
    targetMax: 62,
    holdRequired: 3,
    maxSteps: 12,
    beats: [
      { id: "teach", label: "导学", goal: "先点「微调散热风阀」，观察温度如何向绿色安全带回落", startVal: 76, drift: 4 },
      { id: "practice", label: "练习", goal: "连续 3 步把热负荷稳在 42°C 至 62°C 区间（小心满载超调）", startVal: 80, drift: 5 },
      { id: "test", label: "检验", goal: "强扰动检验：克服 +7°C 自然升温漂移，连续稳态 3 步通关", startVal: 84, drift: 7 },
    ],
    actions: [
      {
        id: "vent_fine",
        label: "微调散热风阀",
        delta: -12,
        hint: "平滑降低 12°C，叠加自然漂移后最易精准落入安全带",
        isTrap: false,
      },
      {
        id: "steady_trim",
        label: "开启恒温补偿",
        delta: -6,
        hint: "小幅抵消热漂移（-6°C），适合已经在安全带内稳态保持",
        isTrap: false,
      },
      {
        id: "warm_boost",
        label: "温和补热脉宽",
        delta: 8,
        hint: "温度偏低时回调 +8°C，防止过冷跌出下限",
        isTrap: false,
      },
      {
        id: "max_blast",
        label: "满载冲击降温",
        delta: -34,
        hint: "一次猛降 34°C，极易触发欠阻尼超调失稳",
        isTrap: true,
        coachMsg: "触发超调警报！盲目满载降温（-34°C）直接冲穿安全下限。试试用「微调散热风阀」或「恒温补偿」平滑收敛！",
      },
    ],
  },
  {
    id: "feedback_router",
    archetype: "flow_router",
    archetypeLabel: "流路节点网",
    roleLabel: "流路工程师",
    title: "负反馈信号通路路由器",
    summary: "点击切换画布中的关键开关节点，避开正反馈死循环，让误差纠偏信号顺利抵达稳态执行终端。",
    defaultStyle: "neon-instrument",
    beats: [
      {
        id: "teach",
        label: "导学",
        goal: "先点击节点「反相比较门」切至闭环通路，再点「发射信号脉冲」",
        requiredSwitches: { sw_invert: true, sw_damper: true, sw_bypass: false },
        initialSwitches: { sw_invert: false, sw_damper: true, sw_bypass: false },
      },
      {
        id: "practice",
        label: "练习",
        goal: "同时打通「反相比较门」与「阻尼缓冲器」，断开「正反馈旁路」后发射脉冲",
        requiredSwitches: { sw_invert: true, sw_damper: true, sw_bypass: false },
        initialSwitches: { sw_invert: false, sw_damper: false, sw_bypass: true },
      },
      {
        id: "test",
        label: "检验",
        goal: "全链路故障排查：重建唯一稳定负反馈路径并成功通过稳态验算",
        requiredSwitches: { sw_invert: true, sw_damper: true, sw_bypass: false },
        initialSwitches: { sw_invert: true, sw_damper: false, sw_bypass: true },
      },
    ],
    switches: [
      { id: "sw_invert", label: "反相比较门", short: "比较器", x: 0.36, y: 0.36, desc: "开启后输出与偏差反向，构成负反馈核心" },
      { id: "sw_damper", label: "阻尼缓冲器", short: "缓冲阀", x: 0.66, y: 0.36, desc: "滤除高频震荡，平滑送达稳态执行终端" },
      { id: "sw_bypass", label: "正反馈旁路", short: "直通陷阱", x: 0.51, y: 0.72, desc: "危险支路：开启会把误差再次放大导致死循环", isDanger: true },
    ],
  },
];

export const FLAGSHIP_MINIGAMES = {
  conceptMatch: {
    title: "概念配对 · 负反馈核心词卡",
    instruction: "先选左侧概念，再找右侧的解释。",
    left: [
      { id: "c1", label: "动态平衡", hint: "宏观温度不变时发生了什么？" },
      { id: "c2", label: "负反馈闭环", hint: "偏高或偏低时，怎样纠正？" },
      { id: "c3", label: "临界阻尼", hint: "摆锤刚好不越过中点" },
      { id: "c4", label: "正反馈", hint: "为什么系统会越偏越远？" },
    ],
    right: [
      { id: "r2", match: "c2", label: "输出方向与偏差相反，持续抵消误差" },
      { id: "r4", match: "c4", label: "调节让原来的偏差进一步增大" },
      { id: "r1", match: "c1", label: "水持续吸热、散热，两者功率相等" },
      { id: "r3", match: "c3", label: "从静止释放，最快靠近中点且不越过它" },
    ],
  },
  spotError: {
    title: "火眼找错 · 揪出 2 处调控推理漏洞",
    instruction: "下面的控温记录有两处推理错误。试着找出来。",
    steps: [
      {
        id: "s1",
        stepNo: "步骤 1",
        text: "传感器测得当前温度 76°C 高于目标带，比较器立即输出降温纠偏信号。",
        isError: false,
        feedback: "这一步推理完全正确：先感知再比较，准确启动了负反馈的第一环。",
      },
      {
        id: "s2",
        stepNo: "步骤 2",
        text: "为了最快稳定在 50°C，应把满载制冷功率一次性拉满到 100% 不放松。",
        isError: true,
        feedback: "一直全力降温，可能让水温跌破目标区间。",
      },
      {
        id: "s3",
        stepNo: "步骤 3",
        text: "接近目标温度时减小降温幅度，同时观察下一步的温度。",
        isError: false,
        feedback: "这样能减小一次调节过量的风险。",
      },
      {
        id: "s4",
        stepNo: "步骤 4",
        text: "水温稳定在 50 °C，说明吸热和散热功率一定都降到了零。",
        isError: true,
        feedback: "水仍能一边吸热一边散热，功率相等时水温就能保持不变。",
      },
    ],
  },
};

export const ALL_19_TUTORS = [
  // Tier 1: 720p Flow HD + 2.5D Rig (4)
  { id: "luzhixing", name: "陆知行", role: "自然实验与假说验证", tier: "hd25d", tierLabel: "720p HD · 2.5D", live: true, accent: "#5E3E00", accentSoft: "#F5EEE0", thumb: "./assets/tutors/luzhixing/anchor.webp", greeting: "先别急着背结论，我们立一个可检验的小假设，一步步推演验证。", specs: "Banana 3 旗舰 V2 · 27 槽 720p MP4 · 58 层 2.5D 骨骼" },
  { id: "yuwanci", name: "虞晚瓷", role: "新中式人文与思辨", tier: "hd25d", tierLabel: "720p HD · 2.5D", live: true, accent: "#12543B", accentSoft: "#E2F2EC", thumb: "./assets/tutors/yuwanci/anchor.webp", greeting: "内容虽繁，抓住那一两处主脉，其余枝叶自然顺理成章。", specs: "Banana 3 旗舰 V2 · 27 槽 720p MP4 · 58 层 2.5D 骨骼" },
  { id: "jimingge", name: "纪明歌", role: "费曼表达与记忆宫殿", tier: "hd25d", tierLabel: "720p HD · 2.5D", live: true, accent: "#732D7E", accentSoft: "#F4E9F6", thumb: "./assets/tutors/jimingge/anchor.webp", greeting: "别只用眼睛看懂，用你自己的话三句讲给我听，讲顺了才算真会！", specs: "Banana 3 旗舰 V2 · 27 槽 720p MP4 · 58 层 2.5D 骨骼" },
  { id: "xuechuan", name: "雪川", role: "星空坐标与理科推导", tier: "hd25d", tierLabel: "720p HD · 2.5D", live: true, accent: "#3F66D8", accentSoft: "#E7ECFB", thumb: "./assets/tutors/xuechuan/anchor.webp", greeting: "别急，我们把这道题拆成几颗坐标星慢慢连线。", specs: "OpenAI 2.6 · 27 槽 720p MP4 · 64 层 2.5D 骨骼" },

  // Tier 2: 720p Flow HD (7)
  { id: "chutang", name: "初棠", role: "鼓励伴学与易错拆解", tier: "hd720", tierLabel: "720p Flow HD", live: true, accent: "#C4497A", accentSoft: "#FBE9F0", thumb: "./assets/tutors/chutang/anchor.webp", greeting: "没关系，这一步已经想到点子上了，我们再往前走一小步。", specs: "27 槽 720p Flow HD · 实时口型 · 7 张表情静图" },
  { id: "shenyan", name: "沈砚", role: "工程逻辑与核心边界", tier: "hd720", tierLabel: "720p Flow HD", live: true, accent: "#4A5B73", accentSoft: "#E9EDF2", thumb: "./assets/tutors/shenyan/anchor.webp", greeting: "先看条件边界，再下结论，我们直奔核心。", specs: "27 槽 720p Flow HD · 实时口型 · 7 张表情静图" },
  { id: "lanyue", name: "岚玥", role: "文学意象与画面类比", tier: "hd720", tierLabel: "720p Flow HD", live: true, accent: "#8A55C4", accentSoft: "#F1EAFA", thumb: "./assets/tutors/lanyue/anchor.webp", greeting: "把晦涩的定义放进一幅画面里，你一眼就能记住。", specs: "27 槽 720p Flow HD · 实时口型 · 7 张表情静图" },
  { id: "qingheng", name: "青衡", role: "文史脉络与因果推演", tier: "hd720", tierLabel: "720p Flow HD", live: false, accent: "#66752A", accentSoft: "#F0F2DF", thumb: "./assets/roster/qingheng.webp", greeting: "凡事讲求因果脉络，把前后推演理顺便豁然开朗。", specs: "本地版内置 27 槽 720p Flow HD · 24 kHz 棚录参考音" },
  { id: "lanyin", name: "澜音", role: "声学节奏与高频提分", tier: "hd720", tierLabel: "720p Flow HD", live: false, accent: "#1B79A8", accentSoft: "#E3F1F8", thumb: "./assets/roster/lanyin.webp", greeting: "听清题干里的信号词，这里就是最容易丢分的节点。", specs: "本地版内置 27 槽 720p Flow HD · 24 kHz 棚录参考音" },
  { id: "lingyao", name: "凌曜", role: "竞赛理科与破题捷径", tier: "hd720", tierLabel: "720p Flow HD", live: false, accent: "#CD2B28", accentSoft: "#FDEAE9", thumb: "./assets/roster/lingyao.webp", greeting: "停，出题人挖坑就等着你硬算呢，换个角度一眼就能秒。", specs: "本地版内置 27 槽 720p Flow HD · Banana 3 表情图" },
  { id: "xiaxingye", name: "夏星野", role: "元气破冰与场景比喻", tier: "hd720", tierLabel: "720p Flow HD", live: false, accent: "#A85800", accentSoft: "#FDF0DE", thumb: "./assets/roster/xiaxingye.webp", greeting: "别怕说错！先把脑子里蹦出来的第一个念头丢给我，我来接球！", specs: "本地版内置 27 槽 720p Flow HD · Banana 3 表情图" },

  // Tier 3: 576p WebM + Banana 3 Stills (4)
  { id: "guqingyan", name: "顾清晏", role: "严密逻辑框架与纠偏", tier: "sd576", tierLabel: "576p · Banana 3", live: false, accent: "#3A4699", accentSoft: "#EAECF8", thumb: "./assets/roster/guqingyan.webp", greeting: "把干扰枝叶剪掉之后，真正的主干是不是比想象中优雅得多？", specs: "本地版内置 27 槽 576p 动态 · 7 张 Banana 3 表情图" },
  { id: "tangling", name: "唐零", role: "代码极客与漏洞排查", tier: "sd576", tierLabel: "576p · Banana 3", live: false, accent: "#0E7C6B", accentSoft: "#E1F4F0", thumb: "./assets/roster/tangling.webp", greeting: "等一下！这个隐藏边界你都没检查就敢往下写？快看右边这一行！", specs: "本地版内置 27 槽 576p 动态 · 7 张 Banana 3 表情图" },
  { id: "lumian", name: "鹿眠", role: "治愈慢拆与情绪陪伴", tier: "sd576", tierLabel: "576p · Banana 3", live: false, accent: "#7D5636", accentSoft: "#F4EEE9", thumb: "./assets/roster/lumian.webp", greeting: "卡住了也没关系呀，我们把步子放慢一点，一小块一小块慢慢学。", specs: "本地版内置 27 槽 576p 动态 · 7 张 Banana 3 表情图" },
  { id: "sufeiyu", name: "苏绯羽", role: "高效冲刺与采分提炼", tier: "sd576", tierLabel: "576p · Banana 3", live: false, accent: "#8E204D", accentSoft: "#F8E7EE", thumb: "./assets/roster/sufeiyu.webp", greeting: "别在细枝末节里打转，先看阅卷人最想找的那三个关键词！", specs: "本地版内置 27 槽 576p 动态 · 7 张 Banana 3 表情图" },

  // Tier 4: Apache-2.0 Layered Puppets (4)
  { id: "panda", name: "团团", role: "竹林绘本温和陪伴", tier: "puppet", tierLabel: "Apache-2.0 木偶", live: false, accent: "#1B732B", accentSoft: "#E3F5E6", thumb: "./assets/roster/panda.webp", greeting: "慢一点也没关系，我们像啃嫩竹笋一样把难题一节节拆开！", specs: "13 层矢量骨骼木偶 · 60fps · 仅 0.61 MB" },
  { id: "rabbit", name: "绒绒", role: "树屋故事趣味启蒙", tier: "puppet", tierLabel: "Apache-2.0 木偶", live: false, accent: "#B22A9E", accentSoft: "#F9E8F6", thumb: "./assets/roster/rabbit.webp", greeting: "竖起长耳朵仔细听，这一页藏着一个超级有趣的小发现！", specs: "13 层矢量骨骼木偶 · 60fps · 仅 0.64 MB" },
  { id: "hero", name: "星盾侠", role: "星盾基地勇气闯关", tier: "puppet", tierLabel: "Apache-2.0 木偶", live: false, accent: "#4E27BF", accentSoft: "#ECE7FA", thumb: "./assets/roster/hero.webp", greeting: "星盾护航启动！面对难题别退缩，一起拿下这一关！", specs: "13 层矢量骨骼木偶 · 60fps · 仅 0.59 MB" },
  { id: "robot", name: "滴答", role: "像素工坊科学探究", tier: "puppet", tierLabel: "Apache-2.0 木偶", live: false, accent: "#0A5366", accentSoft: "#E0F1F5", thumb: "./assets/roster/robot.webp", greeting: "嘀嘀！传感器就绪，让我们用实验数据验证你的猜想！", specs: "13 层矢量骨骼木偶 · 60fps · 仅 0.49 MB" },
];
