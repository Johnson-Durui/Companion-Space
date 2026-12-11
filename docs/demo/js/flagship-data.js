// Flagship Interactive Showcase Data (Zero-Backend, 100% Chinese)
// Lesson theme: 《热力学平衡与负反馈调节》

export const FLAGSHIP_STATIONS = [
  {
    id: "ppt",
    shortLabel: "PPT 精讲",
    title: "PPT 课件同步聚光精讲",
    subtitle: "支持卡片精讲与 16:9 原页画质自由切换，点击缩略图随时请老师讲这一页",
    introSpeech: "欢迎来到伴学空间旗舰互动体验！这是第一站：PPT 课件同步精讲。你可以随时切换卡片与原页画质，或点底部缩略图让我讲任意一页。",
    clipSlot: "greet_wave",
  },
  {
    id: "board",
    shortLabel: "函数白板",
    title: "参数化交互函数白板",
    subtitle: "实时拖动阻尼系数 λ 与振幅 A，一眼看懂欠阻尼震荡到临界阻尼收敛",
    introSpeech: "第二站来到参数化交互白板。拖动下方阻尼系数 λ 滑块，或者点击三个预设关键帧，观察曲线怎样最快落回安全稳态带。",
    clipSlot: "speak_explain_a",
  },
  {
    id: "game-world",
    shortLabel: "互动游戏世界",
    title: "Game-Anything 互动游戏世界",
    subtitle: "双实机关卡切换 × 5 套画风一键换肤，悬停预览因果变化，操作失误即时点拨",
    introSpeech: "第三站是 Game-Anything 互动游戏世界！先试着把热负荷平稳调回绿色安全带，别忘了试试右上角 5 套画风一键换肤。",
    clipSlot: "speak_explain_a",
  },
  {
    id: "minigames",
    shortLabel: "随堂闯关",
    title: "课堂随堂小游戏（双机制）",
    subtitle: "概念配对 + 火眼找错双模式，支持数字键快答、连击激励与 150ms 导师反馈",
    introSpeech: "刚玩完互动世界，我们来第四站随堂闯关检验一下！完成「概念配对」和「火眼找错」，看看你能打出几连击。",
    clipSlot: "think_chin",
  },
  {
    id: "roster",
    shortLabel: "19 位导师",
    title: "十九位全明星原创导师试演台",
    subtitle: "7 位 720p Flow HD 导师一键热切左侧实时口型舞台与全站主题色，12 位导师随时预览人设",
    introSpeech: "第五站为你打开完整的十九位原创导师画廊。包含 3 位全新 Banana 3 旗舰 V2 角色在内，7 位老师可直接切换实时动态口型！",
    clipSlot: "greet_wave",
  },
  {
    id: "summary",
    shortLabel: "结课启程",
    title: "结课掌控报告与本地启程",
    subtitle: "实时汇总你在本节旗舰体验中的互动足迹，回到本地用自己的教材与 PPT 立即开课",
    introSpeech: "太棒啦！你已经完整体验了 PPT 精讲、参数白板、互动游戏世界与随堂闯关。下载本地版就能导入你自己的课件继续上课！",
    clipSlot: "react_celebrate",
  },
];

export const FLAGSHIP_SLIDES = [
  {
    slideNo: 1,
    title: "什么是动态平衡？",
    subtitle: "速率相等而非静止：从一杯恒温水看系统稳态的底层机制",
    imageUrl: "./assets/slides/slide-01.webp",
    keyTakeaway: "平衡的核心判据是净变化率 dT/dt = 0，输入与输出速率持续相等而非停滞。",
    bullets: [
      {
        heading: "双向过程并存",
        detail: "热源输入与环境散热同时发生，系统内部始终保持能量流动。",
        speech: "看第 1 页第一条：动态平衡绝不是静止不动，而是吸热与散热两个方向的过程同时进行。",
        box: [0.07, 0.34, 0.42, 0.30],
      },
      {
        heading: "速率相等为条件",
        detail: "当输入功率 Q_in 与输出功率 Q_out 相等时，温度 T 保持宏观恒定。",
        speech: "再看公式判据：只要热流输入速率等于散热输出速率，系统净变化率就是零，温度稳稳停在 25 摄氏度。",
        box: [0.07, 0.67, 0.41, 0.16],
      },
      {
        heading: "扰动触发自恢复",
        detail: "外界负荷一旦突变，系统必须依赖负反馈回路才能自动拉回安全带。",
        speech: "但如果突然有外界热负荷冲进来打破平衡呢？这就需要下一页要讲的负反馈闭环出手了。",
        box: [0.52, 0.66, 0.43, 0.21],
      },
    ],
  },
  {
    slideNo: 2,
    title: "负反馈调节三要素",
    subtitle: "测量、比较、反向执行构成一切稳态控制系统的闭环核心",
    imageUrl: "./assets/slides/slide-02.webp",
    keyTakeaway: "负反馈让输出反作用于输入并抵消偏差；正反馈则放大偏差导致失控。",
    bullets: [
      {
        heading: "传感器实时感知",
        detail: "第一步由传感器读取当前温度 T，第一时间发现偏离目标的迹象。",
        speech: "看闭环起点：传感器负责实时测量当前状态，没有准确感知，后面全都会跑偏。",
        box: [0.07, 0.30, 0.24, 0.24],
      },
      {
        heading: "比较器计算误差",
        detail: "用目标值减去实测值得到误差 e = T_set - T，决定纠偏方向与力度。",
        speech: "中间是比较器，它用设定值减去实测值算出误差，决定接下来是该加大散热还是补温。",
        box: [0.38, 0.30, 0.24, 0.24],
      },
      {
        heading: "执行器反向纠偏",
        detail: "输出方向始终与偏差相反：偏高就降温，偏低就加热，形成负反馈稳定器。",
        speech: "最后由执行器反向施力，把偏高的温度拉回来。记住，负反馈的「负」指方向相反，正是系统稳定的保护伞。",
        box: [0.69, 0.30, 0.24, 0.24],
      },
    ],
  },
  {
    slideNo: 3,
    title: "阻尼反馈曲线与临界收敛",
    subtitle: "调节增益 λ 决定回到稳态的速度：太弱震荡，太猛超调，恰当则最快锁定",
    imageUrl: "./assets/slides/slide-03.webp",
    keyTakeaway: "临界阻尼在无反复超调的前提下，以最短时间进入目标稳态带。",
    bullets: [
      {
        heading: "欠阻尼来回震荡",
        detail: "阻尼 λ 偏小时，系统会多次冲过目标线，上下摇摆很久才停稳。",
        speech: "看红线代表欠阻尼：纠偏控制不够平滑时，温度会一次次冲过目标线来回晃荡。",
        box: [0.09, 0.26, 0.54, 0.56],
      },
      {
        heading: "临界阻尼最快稳态",
        detail: "当 λ 处于最佳匹配点时，绿线干脆利落切入安全带，零超调零浪费。",
        speech: "最理想的是绿色临界阻尼曲线：既不拖泥带水，也不会冲过头，一步稳稳锁进安全带。",
        box: [0.68, 0.58, 0.27, 0.14],
      },
      {
        heading: "过阻尼反应迟缓",
        detail: "如果阻力过大，虽然不会震荡，但回到稳态的时间被拉得很长。",
        speech: "而蓝线过阻尼虽然稳当，却像踩着刹车走路，等它调到位，实验窗口早就错过啦。",
        box: [0.68, 0.72, 0.27, 0.14],
      },
    ],
  },
  {
    slideNo: 4,
    title: "系统调控三大认知误区",
    subtitle: "拆穿最常见的直觉陷阱，准备迎接互动游戏世界与随堂闯关",
    imageUrl: "./assets/slides/slide-04.webp",
    keyTakeaway: "满载猛拉必致超调；负反馈不是坏事，平衡态也绝非能量清零。",
    bullets: [
      {
        heading: "误区 1：平衡等于静止",
        detail: "真实平衡态中吸热与散热功率均大于零，只是二者数值相等。",
        speech: "先排第一个雷：很多人以为平衡就是输入输出全归零，其实它们都还在运转，只是刚好互相抵消。",
        box: [0.05, 0.24, 0.29, 0.62],
      },
      {
        heading: "误区 2：用力越猛越快",
        detail: "在带延迟的系统里盲目拉满功率，只会造成严重超调和剧烈震荡。",
        speech: "第二个大坑特别常见：觉得一脚油门踩到底稳得最快，等会儿进平衡台游戏你会亲眼看到超调警报。",
        box: [0.36, 0.24, 0.29, 0.62],
      },
      {
        heading: "误区 3：负反馈等于负面",
        detail: "负反馈是抵消偏差的稳定机制，正反馈才容易引发雪崩式发散。",
        speech: "第三个误区是望文生义：控制论里的负反馈是维持生命和工程稳定的头号功臣，别被字面骗啦。",
        box: [0.66, 0.24, 0.29, 0.62],
      },
    ],
  },
  {
    slideNo: 5,
    title: "知识闭环与真实世界迁移",
    subtitle: "同一套负反馈模型，贯穿生命科学、日常生活与尖端航天工程",
    imageUrl: "./assets/slides/slide-05.webp",
    keyTakeaway: "抓住传感器、比较器、执行器三要素，就能拆解绝大多数自稳系统。",
    bullets: [
      {
        heading: "生活工程：变频空调",
        detail: "室温接近设定值时自动降频，避免传统定频空调忽冷忽热的欠阻尼震荡。",
        speech: "把模型放到生活里：变频空调之所以省电又舒服，就是靠连续负反馈把室温压在临界稳态。",
        box: [0.05, 0.24, 0.44, 0.29],
      },
      {
        heading: "生命稳态：血糖调节",
        detail: "餐后血糖升高触发胰岛素分泌加速吸收，回落后自动减弱分泌。",
        speech: "人体更是精密的负反馈大师：胰岛素与胰高血糖素一升一降，全天候守住血糖安全区间。",
        box: [0.51, 0.24, 0.44, 0.29],
      },
      {
        heading: "大国重器：电网与航天",
        detail: "国家电网 50Hz 调频与卫星飞轮姿态控制，背后都是同一套闭环方程。",
        speech: "从 50 赫兹国家电网到深空卫星姿态飞轮，学透今天这组负反馈模型，你就拿到了看懂复杂系统的钥匙。",
        box: [0.05, 0.56, 0.90, 0.29],
      },
    ],
  },
];

export const BOARD_PRESETS = [
  {
    id: "underdamped",
    label: "欠阻尼震荡",
    lambda: 0.28,
    amp: 1.0,
    omega: 3.4,
    note: "阻尼偏小（λ = 0.28）：曲线多次穿越平衡线，产生明显超调与持续震荡。",
    speech: "看欠阻尼预设：λ 只有 0.28，虽然初始回落很快，但惯性冲过头，只能反复震荡消耗时间。",
  },
  {
    id: "critical",
    label: "临界阻尼（最佳）",
    lambda: 1.15,
    amp: 1.0,
    omega: 0.8,
    note: "临界匹配（λ = 1.15）：零超调、最快收束进绿色安全目标带，是理想控制参数。",
    speech: "切换到临界阻尼！λ = 1.15 时没有多余超调，曲线顺滑贴进绿色稳态带，这就是最佳反馈增益。",
  },
  {
    id: "overdamped",
    label: "过阻尼迟缓",
    lambda: 2.35,
    amp: 1.0,
    omega: 0.35,
    note: "阻尼过大（λ = 2.35）：彻底消除震荡，但系统响应变慢，拖长了纠偏窗口。",
    speech: "再看过阻尼：把 λ 拉到 2.35 虽然非常平缓，但前期收敛效率明显变慢，实际工程里要注意响应延迟。",
  },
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
    defaultStyle: "flat-vector",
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
    instruction: "先点左侧概念（或按数字键 1 到 4），再点右侧对应机制，零失误冲击 4 连击！",
    left: [
      { id: "c1", label: "动态平衡", hint: "宏观温度不变时发生了什么？" },
      { id: "c2", label: "负反馈闭环", hint: "控制方向与误差方向的关系" },
      { id: "c3", label: "临界阻尼", hint: "最理想的回归稳态轨迹" },
      { id: "c4", label: "正反馈发散", hint: "为什么系统会越偏越远？" },
    ],
    right: [
      { id: "r2", match: "c2", label: "输出方向与偏差相反，持续抵消误差" },
      { id: "r4", match: "c4", label: "偏差越大推力越猛，引发失控放大" },
      { id: "r1", match: "c1", label: "输入速率等于输出速率，并非静止为零" },
      { id: "r3", match: "c3", label: "零超调且最快收敛到安全目标带" },
    ],
  },
  spotError: {
    title: "火眼找错 · 揪出 2 处调控推理漏洞",
    instruction: "下面是一位同学分析恒温实验台的 4 步推理，请点出其中包含科学误区的 2 个步骤（支持按 1 到 4 键）。",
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
        feedback: "抓到漏洞啦！满载猛拉会引发严重欠阻尼超调，直接冲穿下限导致反复震荡。",
      },
      {
        id: "s3",
        stepNo: "步骤 3",
        text: "在温度逼近安全带时逐步减小制冷增益，进入临界阻尼区间平稳锁温。",
        isError: false,
        feedback: "这一步很严谨：随误差缩小渐进收敛，正是临界阻尼稳态的精髓。",
      },
      {
        id: "s4",
        stepNo: "步骤 4",
        text: "温度稳定在 50°C 后系统进入绝对静止，热源输入和环境散热都降为 0W。",
        isError: true,
        feedback: "火眼金睛！动态平衡下吸热与散热仍在持续发生，只是两者功率相等互相抵消。",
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
