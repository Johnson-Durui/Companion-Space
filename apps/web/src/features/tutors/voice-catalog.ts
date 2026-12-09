export interface VoiceChoice {
  id: string;
  label: string;
  note: string;
}

/**
 * Primary tutor voice selector options.
 * Indices 0..9 preserve built-in Edge voices (`EDGE_VOICE_CHOICES[3]` === "zh-CN-XiaoxiaoNeural"),
 * followed by zero-key anime boy/girl Edge presets and zero-extra-key GeminiFlow anime voices.
 */
export const EDGE_VOICE_CHOICES: readonly VoiceChoice[] = [
  { id: "zh-CN-YunxiNeural", label: "云希 · 清朗少年音", note: "雪川默认 · 温柔清晰" },
  { id: "zh-CN-YunjianNeural", label: "云健 · 沉稳青年音", note: "沈砚默认 · 笃定干练" },
  { id: "zh-CN-XiaoyiNeural", label: "晓伊 · 灵动少女音", note: "岚玥默认 · 清雅柔和" },
  { id: "zh-CN-XiaoxiaoNeural", label: "晓晓 · 甜美少女音", note: "初棠默认 · 温暖亲切" },
  { id: "zh-CN-YunyangNeural", label: "云扬 · 温润公子音", note: "青衡默认 · 清朗沉静" },
  { id: "zh-TW-HsiaoChenNeural", label: "晓臻 · 飒爽学姐音", note: "澜音默认 · 清晰明快" },
  { id: "zh-TW-HsiaoYuNeural", label: "晓雨 · 治愈同桌少女音", note: "轻柔自然 · 去播音腔" },
  { id: "zh-CN-YunxiaNeural", label: "云夏 · 热血元气少年音", note: "轻快活泼 · 少年感" },
  { id: "zh-CN-liaoning-XiaobeiNeural", label: "晓北 · 爽朗元气少女音", note: "自然松弛" },
  { id: "zh-CN-shaanxi-XiaoniNeural", label: "晓妮 · 邻家温和少女音", note: "亲切舒缓" },
  // Zero-Key Anime Youth Tuned Edge Presets (二次元少男少女免密钥韵律调优)
  { id: "anime-girl-genki", label: "二次元 · 元气双马尾少女", note: "免密钥 · 轻快明亮去播音腔" },
  { id: "anime-girl-tsundere", label: "二次元 · 傲娇极客少女", note: "免密钥 · 清脆灵动节奏快" },
  { id: "anime-girl-healing", label: "二次元 · 治愈系同桌少女", note: "免密钥 · 柔和甜润伴学感" },
  { id: "anime-girl-cool", label: "二次元 · 飒爽高马尾学姐", note: "免密钥 · 干练清亮重逻辑" },
  { id: "anime-boy-sunny", label: "二次元 · 阳光犬系学长少年", note: "免密钥 · 温暖朝气少年音" },
  { id: "anime-boy-rebel", label: "二次元 · 桀骜嘴硬竞赛少年", note: "免密钥 · 少年感爽利节奏" },
  { id: "anime-boy-cool", label: "二次元 · 清冷学生会长少年", note: "免密钥 · 干净克制青年音" },
  { id: "anime-boy-scholar", label: "二次元 · 博物实验导师少年", note: "免密钥 · 温和笃定求证音" },
  { id: "anime-girl-neo", label: "二次元 · 新中式清雅少女", note: "免密钥 · 温润从容伴学音" },
  // Zero-Extra-Key GeminiFlow Native Anime Voices (复用现有 GeminiFlow 连接，无需额外语音 Key)
  { id: "gemini_Leda", label: "GeminiFlow · Leda 清甜少女", note: "零额外Key · 青春治愈二次元少女" },
  { id: "gemini_Zephyr", label: "GeminiFlow · Zephyr 元气少女", note: "零额外Key · 俏皮轻盈短剧少女" },
  { id: "gemini_Aoede", label: "GeminiFlow · Aoede 知性少女", note: "零额外Key · 灵动叙事学姐音" },
  { id: "gemini_Kore", label: "GeminiFlow · Kore 飒爽学姐", note: "零额外Key · 清脆利落御姐少女" },
  { id: "gemini_Puck", label: "GeminiFlow · Puck 阳光少年", note: "零额外Key · 清朗元气二次元少年" },
  { id: "gemini_Fenrir", label: "GeminiFlow · Fenrir 桀骜少年", note: "零额外Key · 热血磁性竞赛少年" },
  { id: "gemini_Orus", label: "GeminiFlow · Orus 清冷少年", note: "零额外Key · 沉静金丝眼镜会长音" },
];

export const GEMINI_ANIME_VOICE_CHOICES: readonly VoiceChoice[] = EDGE_VOICE_CHOICES.filter((item) =>
  item.id.startsWith("gemini_"),
);

export type VoiceEngineKind =
  | "edge"
  | "openai_compat"
  | "gemini_tts"
  | "elevenlabs"
  | "local_neural"
  | "gpt_sovits"
  | "browser";

export interface StudioVoiceReference {
  id: string;
  slug: string;
  name: string;
  refAudio24k: string;
  staticUrl: string;
  cloneVoiceId: string;
  defaultEdgeVoiceId: string;
  defaultGeminiVoiceId: string;
  promptText: string;
  promptLang: "zh";
  durationSec: number;
  rmsDbfs: number;
}

/**
 * 6 bundled 24 kHz mono studio reference WAVs + transcripts synced with
 * `assets/avatars/voices/voices_manifest.json` (extracted cleanly for zero-shot
 * cloning in local MiniMax H3 / GPT-SoVITS v2 or cloud zero-shot endpoints).
 */
export const STUDIO_VOICE_REFERENCES: readonly StudioVoiceReference[] = [
  {
    id: "tutor-xuechuan",
    slug: "xuechuan",
    name: "雪川",
    refAudio24k: "assets/avatars/voices/xuechuan-ref-24k.wav",
    staticUrl: "/static/avatars/voices/xuechuan-ref-24k.wav",
    cloneVoiceId: "ref_xuechuan",
    defaultEdgeVoiceId: "zh-CN-YunxiNeural",
    defaultGeminiVoiceId: "gemini_Puck",
    promptText: "别急，这道题很有规律。我们把已知条件连成星轨，很快就能推出答案。",
    promptLang: "zh",
    durationSec: 6.69,
    rmsDbfs: -15.0,
  },
  {
    id: "tutor-shenyan",
    slug: "shenyan",
    name: "沈砚",
    refAudio24k: "assets/avatars/voices/shenyan-ref-24k.wav",
    staticUrl: "/static/avatars/voices/shenyan-ref-24k.wav",
    cloneVoiceId: "ref_shenyan",
    defaultEdgeVoiceId: "zh-CN-YunjianNeural",
    defaultGeminiVoiceId: "gemini_Orus",
    promptText: "先理清题目里的核心条件与边界，别被干扰带偏，顺着主线就能破题。",
    promptLang: "zh",
    durationSec: 6.79,
    rmsDbfs: -15.0,
  },
  {
    id: "tutor-lanyue",
    slug: "lanyue",
    name: "岚玥",
    refAudio24k: "assets/avatars/voices/lanyue-ref-24k.wav",
    staticUrl: "/static/avatars/voices/lanyue-ref-24k.wav",
    cloneVoiceId: "ref_lanyue",
    defaultEdgeVoiceId: "zh-CN-XiaoyiNeural",
    defaultGeminiVoiceId: "gemini_Aoede",
    promptText: "遇到抽象概念，不妨先放进一幅画面里理解，抓住意象脉络便一目了然。",
    promptLang: "zh",
    durationSec: 6.94,
    rmsDbfs: -12.4,
  },
  {
    id: "tutor-chutang",
    slug: "chutang",
    name: "初棠",
    refAudio24k: "assets/avatars/voices/chutang-ref-24k.wav",
    staticUrl: "/static/avatars/voices/chutang-ref-24k.wav",
    cloneVoiceId: "ref_chutang",
    defaultEdgeVoiceId: "zh-CN-XiaoxiaoNeural",
    defaultGeminiVoiceId: "gemini_Leda",
    promptText: "没关系的，你已经想到关键啦。把易错点轻轻标出来，我们一起再走一遍。",
    promptLang: "zh",
    durationSec: 7.19,
    rmsDbfs: -13.5,
  },
  {
    id: "tutor-qingheng",
    slug: "qingheng",
    name: "青衡",
    refAudio24k: "assets/avatars/voices/qingheng-ref-24k.wav",
    staticUrl: "/static/avatars/voices/qingheng-ref-24k.wav",
    cloneVoiceId: "ref_qingheng",
    defaultEdgeVoiceId: "zh-CN-YunyangNeural",
    defaultGeminiVoiceId: "gemini_Fenrir",
    promptText: "凡事皆有因果脉络。先静心把前后逻辑理顺，逐层推演，自然豁然开朗。",
    promptLang: "zh",
    durationSec: 7.14,
    rmsDbfs: -15.2,
  },
  {
    id: "tutor-lanyin",
    slug: "lanyin",
    name: "澜音",
    refAudio24k: "assets/avatars/voices/lanyin-ref-24k.wav",
    staticUrl: "/static/avatars/voices/lanyin-ref-24k.wav",
    cloneVoiceId: "ref_lanyin",
    defaultEdgeVoiceId: "zh-TW-HsiaoChenNeural",
    defaultGeminiVoiceId: "gemini_Kore",
    promptText: "注意题干里的信号词，这里最容易丢分。抓住节奏对比复盘，就能稳稳拿分。",
    promptLang: "zh",
    durationSec: 6.99,
    rmsDbfs: -15.2,
  },
  {
    id: "tutor-lingyao",
    slug: "lingyao",
    name: "凌曜",
    refAudio24k: "assets/avatars/voices/lingyao-ref-24k.wav",
    staticUrl: "/static/avatars/voices/lingyao-ref-24k.wav",
    cloneVoiceId: "ref_lingyao",
    defaultEdgeVoiceId: "zh-CN-YunxiaNeural",
    defaultGeminiVoiceId: "gemini_Fenrir",
    promptText: "我是凌曜，题里的坑我带你绕开。",
    promptLang: "zh",
    durationSec: 5.17,
    rmsDbfs: -15.0,
  },
  {
    id: "tutor-xiaxingye",
    slug: "xiaxingye",
    name: "夏星野",
    refAudio24k: "assets/avatars/voices/xiaxingye-ref-24k.wav",
    staticUrl: "/static/avatars/voices/xiaxingye-ref-24k.wav",
    cloneVoiceId: "ref_xiaxingye",
    defaultEdgeVoiceId: "anime-boy-sunny",
    defaultGeminiVoiceId: "gemini_Puck",
    promptText: "我是夏星野，今天也元气满满开冲！",
    promptLang: "zh",
    durationSec: 5.17,
    rmsDbfs: -15.0,
  },
  {
    id: "tutor-guqingyan",
    slug: "guqingyan",
    name: "顾清晏",
    refAudio24k: "assets/avatars/voices/guqingyan-ref-24k.wav",
    staticUrl: "/static/avatars/voices/guqingyan-ref-24k.wav",
    cloneVoiceId: "ref_guqingyan",
    defaultEdgeVoiceId: "anime-boy-cool",
    defaultGeminiVoiceId: "gemini_Orus",
    promptText: "我是顾清晏，陪你把全局脉络理清。",
    promptLang: "zh",
    durationSec: 5.17,
    rmsDbfs: -15.0,
  },
  {
    id: "tutor-tangling",
    slug: "tangling",
    name: "唐零",
    refAudio24k: "assets/avatars/voices/tangling-ref-24k.wav",
    staticUrl: "/static/avatars/voices/tangling-ref-24k.wav",
    cloneVoiceId: "ref_tangling",
    defaultEdgeVoiceId: "anime-girl-genki",
    defaultGeminiVoiceId: "gemini_Zephyr",
    promptText: "我是唐零，所有难点包在我身上！",
    promptLang: "zh",
    durationSec: 5.17,
    rmsDbfs: -15.0,
  },
  {
    id: "tutor-lumian",
    slug: "lumian",
    name: "鹿眠",
    refAudio24k: "assets/avatars/voices/lumian-ref-24k.wav",
    staticUrl: "/static/avatars/voices/lumian-ref-24k.wav",
    cloneVoiceId: "ref_lumian",
    defaultEdgeVoiceId: "zh-TW-HsiaoYuNeural",
    defaultGeminiVoiceId: "gemini_Leda",
    promptText: "我是鹿眠，按你舒服的节奏，慢慢来。",
    promptLang: "zh",
    durationSec: 5.17,
    rmsDbfs: -15.0,
  },
  {
    id: "tutor-sufeiyu",
    slug: "sufeiyu",
    name: "苏绯羽",
    refAudio24k: "assets/avatars/voices/sufeiyu-ref-24k.wav",
    staticUrl: "/static/avatars/voices/sufeiyu-ref-24k.wav",
    cloneVoiceId: "ref_sufeiyu",
    defaultEdgeVoiceId: "anime-girl-cool",
    defaultGeminiVoiceId: "gemini_Kore",
    promptText: "我是苏绯羽，带你干净利落拿满分！",
    promptLang: "zh",
    durationSec: 5.17,
    rmsDbfs: -15.0,
  },
  {
    id: "tutor-luzhixing",
    slug: "luzhixing",
    name: "陆知行",
    refAudio24k: "assets/avatars/voices/luzhixing-ref-24k.wav",
    staticUrl: "/static/avatars/voices/luzhixing-ref-24k.wav",
    cloneVoiceId: "ref_luzhixing",
    defaultEdgeVoiceId: "anime-boy-scholar",
    defaultGeminiVoiceId: "gemini_Orus",
    promptText: "我是陆知行，先提假设，再一起验证。来得正好，实验台刚收拾干净。今天我们把结论背后的为什么彻底验明白。",
    promptLang: "zh",
    durationSec: 10.82,
    rmsDbfs: -19.1,
  },
  {
    id: "tutor-yuwanci",
    slug: "yuwanci",
    name: "虞晚瓷",
    refAudio24k: "assets/avatars/voices/yuwanci-ref-24k.wav",
    staticUrl: "/static/avatars/voices/yuwanci-ref-24k.wav",
    cloneVoiceId: "ref_yuwanci",
    defaultEdgeVoiceId: "anime-girl-neo",
    defaultGeminiVoiceId: "gemini_Aoede",
    promptText: "我是虞晚瓷，把繁杂理成一笔清墨。你来啦，茶温正好。今天我们慢慢把繁杂的知识点收束成几句好记的话。",
    promptLang: "zh",
    durationSec: 11.62,
    rmsDbfs: -16.9,
  },
  {
    id: "tutor-jimingge",
    slug: "jimingge",
    name: "纪明歌",
    refAudio24k: "assets/avatars/voices/jimingge-ref-24k.wav",
    staticUrl: "/static/avatars/voices/jimingge-ref-24k.wav",
    cloneVoiceId: "ref_jimingge",
    defaultEdgeVoiceId: "anime-girl-tsundere",
    defaultGeminiVoiceId: "gemini_Zephyr",
    promptText: "我是纪明歌，三句话帮你讲透核心！准备好开麦了吗？不管多绕的考点，我们今天用三句话直接拆到骨子里！",
    promptLang: "zh",
    durationSec: 9.48,
    rmsDbfs: -17.0,
  },
];

export interface ShortDramaTtsPreset {
  id: string;
  label: string;
  note: string;
  engine: Exclude<VoiceEngineKind, "gemini_tts">;
  baseUrl: string;
  model: string;
  supportsZeroShotReference: boolean;
  sampleRateHz: number;
  defaultVoiceId: string;
  recommendedVoices: readonly VoiceChoice[];
}

export const SHORT_DRAMA_TTS_PRESETS: readonly ShortDramaTtsPreset[] = [
  {
    id: "geminiflow-native-tts",
    label: "GeminiFlow · 二次元原生短剧语音（免额外语音 Key）",
    note: "直接复用已连接的 GeminiFlow · 24kHz 自然导演语气控制 · 支持少男少女音色",
    engine: "openai_compat",
    baseUrl: "https://generativelanguage.googleapis.com",
    model: "gemini-2.5-flash-preview-tts",
    supportsZeroShotReference: false,
    sampleRateHz: 24000,
    defaultVoiceId: "gemini_auto",
    recommendedVoices: [
      { id: "gemini_auto", label: "按角色自动分配二次元少男少女音", note: "6位导师独立音色" },
      ...GEMINI_ANIME_VOICE_CHOICES,
    ],
  },
  {
    id: "local-gpt-sovits",
    label: "本地免费闭环 · MiniMax H3 样本 + GPT-SoVITS v2",
    note: "零 API 费用 · 绑定本地 H3 intro_voice 导出的 24kHz 干声样本实时克隆",
    engine: "gpt_sovits",
    baseUrl: "http://127.0.0.1:9880",
    model: "",
    supportsZeroShotReference: true,
    sampleRateHz: 32000,
    defaultVoiceId: "auto",
    recommendedVoices: STUDIO_VOICE_REFERENCES.map((ref) => ({
      id: ref.id,
      label: `${ref.name} · 专属 24kHz 克隆音色`,
      note: `${ref.durationSec.toFixed(1)}s 原生干声样本`,
    })),
  },
  {
    id: "local-neural-qwen3",
    label: "本地免费显卡 · Qwen3-TTS Sidecar",
    note: "零 API 费用本地推理 · 原生驱动温暖/欣喜/好奇/专注语气",
    engine: "local_neural",
    baseUrl: "http://127.0.0.1:8001",
    model: "qwen3-tts-0.6b-customvoice",
    supportsZeroShotReference: false,
    sampleRateHz: 24000,
    defaultVoiceId: "Chelsie",
    recommendedVoices: [
      { id: "Chelsie", label: "Chelsie · 清甜少女音", note: "情绪自适应" },
      { id: "Ethan", label: "Ethan · 清朗少年音", note: "情绪自适应" },
      { id: "Serena", label: "Serena · 温柔学姐音", note: "情绪自适应" },
    ],
  },
  {
    id: "siliconflow-cosyvoice2",
    label: "硅基流动 · CosyVoice2-0.5B",
    note: "超低首包延迟 · 支持 24kHz 参考音频零样本复刻与短剧呼吸感",
    engine: "openai_compat",
    baseUrl: "https://api.siliconflow.cn/v1",
    model: "FunAudioLLM/CosyVoice2-0.5B",
    supportsZeroShotReference: true,
    sampleRateHz: 24000,
    defaultVoiceId: "anna",
    recommendedVoices: [
      { id: "ref_auto", label: "绑定当前老师录音样本", note: "24kHz 零样本复刻" },
      { id: "anna", label: "Anna · 温柔自然少女音", note: "CosyVoice2 预置" },
      { id: "alex", label: "Alex · 清朗自然少年音", note: "CosyVoice2 预置" },
      { id: "claire", label: "Claire · 知性清晰学姐音", note: "CosyVoice2 预置" },
    ],
  },
  {
    id: "siliconflow-indextts2",
    label: "硅基流动 · IndexTTS-2",
    note: "B站二次元/短剧级情感零样本配音 · 气口停顿与情绪起伏细腻",
    engine: "openai_compat",
    baseUrl: "https://api.siliconflow.cn/v1",
    model: "IndexTeam/IndexTTS-2",
    supportsZeroShotReference: true,
    sampleRateHz: 24000,
    defaultVoiceId: "ref_auto",
    recommendedVoices: [
      { id: "ref_auto", label: "绑定当前老师录音样本", note: "二次元情感零样本复刻" },
      { id: "anna", label: "Anna · 亲和少女音", note: "系统预置音色" },
      { id: "alex", label: "Alex · 清爽少年音", note: "系统预置音色" },
    ],
  },
  {
    id: "siliconflow-fish-speech",
    label: "硅基流动 · Fish-Speech-1.5",
    note: "强口语化番剧生活感 · 适合松弛对话式伴学",
    engine: "openai_compat",
    baseUrl: "https://api.siliconflow.cn/v1",
    model: "fishaudio/fish-speech-1.5",
    supportsZeroShotReference: true,
    sampleRateHz: 24000,
    defaultVoiceId: "ref_auto",
    recommendedVoices: [
      { id: "ref_auto", label: "绑定当前老师录音样本", note: "口语流零样本复刻" },
      { id: "bella", label: "Bella · 轻快少女音", note: "系统预置音色" },
      { id: "david", label: "David · 温和少年音", note: "系统预置音色" },
    ],
  },
  {
    id: "dashscope-cosyvoice",
    label: "阿里云百炼 · CosyVoice-v2",
    note: "高表现力中文对话韵律 · 语调连贯自然",
    engine: "openai_compat",
    baseUrl: "https://dashscope.aliyuncs.com/compatible-mode/v1",
    model: "cosyvoice-v2",
    supportsZeroShotReference: false,
    sampleRateHz: 24000,
    defaultVoiceId: "longxiaochun_v2",
    recommendedVoices: [
      { id: "longxiaochun_v2", label: "龙小淳 · 温柔知性学姐音", note: "百炼短剧常用" },
      { id: "longwan_v2", label: "龙婉 · 亲切甜润少女音", note: "百炼伴学推荐" },
      { id: "longcheng_v2", label: "龙橙 · 阳光清朗少年音", note: "百炼少年男声" },
      { id: "Cherry", label: "Cherry · 自然灵动少女音", note: "Qwen-TTS 音色" },
    ],
  },
  {
    id: "minimax-speech-02",
    label: "MiniMax · Speech-02-HD",
    note: "二次元漫剧/短剧配音主力 · 少年少女情绪层次饱满",
    engine: "openai_compat",
    baseUrl: "https://api.minimaxi.com/v1",
    model: "speech-02-hd",
    supportsZeroShotReference: false,
    sampleRateHz: 24000,
    defaultVoiceId: "female-shaonv",
    recommendedVoices: [
      { id: "female-shaonv", label: "清甜少女 · 灵动女声", note: "二次元少女常用" },
      { id: "female-yujie", label: "飒爽学姐 · 沉稳女声", note: "干练清晰" },
      { id: "male-qn-qingse", label: "青涩学长 · 干净少年音", note: "二次元少年常用" },
      { id: "presenter_male", label: "竞赛学长 · 清隽男声", note: "条理笃定" },
    ],
  },
  {
    id: "minimax-speech-26-hd",
    label: "MiniMax · Speech-2.6-HD（高情感低显存推荐）",
    note: "新一代二次元/短剧高情感低显存声线 · 少年少女自然对话表现力强",
    engine: "openai_compat",
    baseUrl: "https://api.minimaxi.com/v1",
    model: "speech-2.6-hd",
    supportsZeroShotReference: false,
    sampleRateHz: 24000,
    defaultVoiceId: "male-qn-qingse",
    recommendedVoices: [
      { id: "male-qn-qingse", label: "青涩学长 · 干净少年音", note: "二次元少年常用" },
      { id: "female-shaonv", label: "清甜少女 · 灵动女声", note: "二次元少女常用" },
      { id: "female-yujie", label: "飒爽学姐 · 沉稳女声", note: "干练清晰" },
      { id: "presenter_male", label: "竞赛学长 · 清隽男声", note: "条理笃定" },
    ],
  },
];

export function getStudioVoiceReference(characterIdOrSlug: string): StudioVoiceReference | undefined {
  const key = characterIdOrSlug.trim().toLowerCase();
  return STUDIO_VOICE_REFERENCES.find(
    (ref) =>
      ref.id.toLowerCase() === key ||
      ref.slug.toLowerCase() === key ||
      ref.cloneVoiceId.toLowerCase() === key ||
      ref.refAudio24k.toLowerCase() === key,
  );
}

export function getShortDramaTtsPreset(presetId: string): ShortDramaTtsPreset | undefined {
  const key = presetId.trim().toLowerCase();
  return SHORT_DRAMA_TTS_PRESETS.find((preset) => preset.id.toLowerCase() === key);
}

export interface ZeroShotVoiceSettingPayload {
  engine: Exclude<VoiceEngineKind, "gemini_tts">;
  voice_id: string;
  model: string;
  rate: number;
  pitch: number;
  options: Record<string, string | number | boolean>;
}

export function buildZeroShotVoiceSetting(
  characterIdOrSlug: string,
  presetId: string,
  overrides?: {
    rate?: number;
    pitch?: number;
    baseUrl?: string;
    voiceId?: string;
  },
): ZeroShotVoiceSettingPayload {
  const preset = getShortDramaTtsPreset(presetId) ?? SHORT_DRAMA_TTS_PRESETS[0];
  const ref = getStudioVoiceReference(characterIdOrSlug);
  const rate = overrides?.rate ?? 1.0;
  const pitch = overrides?.pitch ?? 0;

  if (preset.id === "geminiflow-native-tts") {
    return {
      engine: "openai_compat",
      voice_id: overrides?.voiceId ?? ref?.defaultGeminiVoiceId ?? "gemini_auto",
      model: preset.model,
      rate,
      pitch,
      options: {
        gemini_tts: true,
        ...(overrides?.baseUrl ? { base_url: overrides.baseUrl } : {}),
      },
    };
  }

  if (preset.engine === "gpt_sovits") {
    return {
      engine: "gpt_sovits",
      voice_id: overrides?.voiceId ?? ref?.id ?? "auto",
      model: "",
      rate,
      pitch,
      options: {
        base_url: overrides?.baseUrl ?? preset.baseUrl,
        ...(ref
          ? {
              reference_id: ref.id,
              prompt_text: ref.promptText,
              prompt_lang: ref.promptLang,
            }
          : {}),
      },
    };
  }

  if (preset.supportsZeroShotReference && ref) {
    return {
      engine: preset.engine,
      voice_id: overrides?.voiceId ?? ref.cloneVoiceId,
      model: preset.model,
      rate,
      pitch,
      options: {
        bind_reference: true,
        reference_id: ref.id,
      },
    };
  }

  return {
    engine: preset.engine,
    voice_id: overrides?.voiceId ?? preset.defaultVoiceId,
    model: preset.model,
    rate,
    pitch,
    options: {},
  };
}

export const TUTOR_THEME_CHOICES = [
  { id: "default", label: "青黛" },
  { id: "xuechuan", label: "星蓝" },
  { id: "shenyan", label: "墨灰蓝" },
  { id: "lanyue", label: "暮紫" },
  { id: "chutang", label: "棠红" },
  { id: "qingheng", label: "竹青" },
  { id: "lanyin", label: "海青" },
  { id: "lingyao", label: "绯曜红" },
  { id: "xiaxingye", label: "晴阳橘" },
  { id: "guqingyan", label: "夜海蓝" },
  { id: "tangling", label: "薄荷青" },
  { id: "lumian", label: "奶茶金" },
  { id: "sufeiyu", label: "绯羽红" },
  { id: "panda", label: "竹叶绿" },
  { id: "rabbit", label: "莓果粉" },
  { id: "hero", label: "星盾靛" },
  { id: "robot", label: "深海青" },
  { id: "luzhixing", label: "古铜金" },
  { id: "yuwanci", label: "松墨青" },
  { id: "jimingge", label: "暮莓紫" },
  { id: "neutral", label: "静灰" },
] as const;

export type TutorThemeChoice = (typeof TUTOR_THEME_CHOICES)[number]["id"];
