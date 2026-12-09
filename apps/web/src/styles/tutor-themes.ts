export type TutorThemeId =
  | "default"
  | "xuechuan"
  | "shenyan"
  | "lanyue"
  | "chutang"
  | "qingheng"
  | "lanyin"
  | "lingyao"
  | "xiaxingye"
  | "guqingyan"
  | "tangling"
  | "lumian"
  | "sufeiyu"
  | "panda"
  | "rabbit"
  | "hero"
  | "robot"
  | "luzhixing"
  | "yuwanci"
  | "jimingge"
  | "neutral";

export interface TutorThemePalette {
  id: TutorThemeId;
  tutorId: string;
  label: string;
  accent: string;
  accentStrong: string;
  accentSoft: string;
  accentOnDark: string;
  onAccent: string;
  themeColor: string;
}

export const TUTOR_THEMES: Record<TutorThemeId, TutorThemePalette> = {
  default: {
    id: "default",
    tutorId: "default",
    label: "默认（品牌青）",
    accent: "#1F7A6E",
    accentStrong: "#17625A",
    accentSoft: "#E3F1EE",
    accentOnDark: "#8FD9CC",
    onAccent: "#FFFFFF",
    themeColor: "#EFF5F3",
  },
  xuechuan: {
    id: "xuechuan",
    tutorId: "tutor-xuechuan",
    label: "雪川（湛蓝）",
    accent: "#3F66D8",
    accentStrong: "#3355BC",
    accentSoft: "#E7ECFB",
    accentOnDark: "#A9BCF7",
    onAccent: "#FFFFFF",
    themeColor: "#EFF3FC",
  },
  shenyan: {
    id: "shenyan",
    tutorId: "tutor-shenyan",
    label: "沈砚（墨色）",
    accent: "#4A5B73",
    accentStrong: "#3A495E",
    accentSoft: "#E9EDF2",
    accentOnDark: "#B4C2D6",
    onAccent: "#FFFFFF",
    themeColor: "#F0F2F5",
  },
  lanyue: {
    id: "lanyue",
    tutorId: "tutor-lanyue",
    label: "岚玥（藤紫）",
    accent: "#8A55C4",
    accentStrong: "#7443AE",
    accentSoft: "#F1EAFA",
    accentOnDark: "#D0B5F2",
    onAccent: "#FFFFFF",
    themeColor: "#F5F0FC",
  },
  chutang: {
    id: "chutang",
    tutorId: "tutor-chutang",
    label: "初棠（樱粉）",
    accent: "#C4497A",
    accentStrong: "#A93A66",
    accentSoft: "#FBE9F0",
    accentOnDark: "#F3A9C4",
    onAccent: "#FFFFFF",
    themeColor: "#FCF1F5",
  },
  qingheng: {
    id: "qingheng",
    tutorId: "tutor-qingheng",
    label: "青衡（竹青）",
    accent: "#66752A",
    accentStrong: "#525F1F",
    accentSoft: "#F0F2DF",
    accentOnDark: "#C6D48A",
    onAccent: "#FFFFFF",
    themeColor: "#F4F5EB",
  },
  lanyin: {
    id: "lanyin",
    tutorId: "tutor-lanyin",
    label: "澜音（湖蓝）",
    accent: "#1B79A8",
    accentStrong: "#14628A",
    accentSoft: "#E3F1F8",
    accentOnDark: "#8FCBEA",
    onAccent: "#FFFFFF",
    themeColor: "#EEF5FA",
  },
  lingyao: {
    id: "lingyao",
    tutorId: "tutor-lingyao",
    label: "凌曜（绯曜红）",
    accent: "#CD2B28",
    accentStrong: "#A3201D",
    accentSoft: "#FDEAE9",
    accentOnDark: "#F8A19D",
    onAccent: "#FFFFFF",
    themeColor: "#FDF1F0",
  },
  xiaxingye: {
    id: "xiaxingye",
    tutorId: "tutor-xiaxingye",
    label: "夏星野（晴阳橘）",
    accent: "#A85800",
    accentStrong: "#854400",
    accentSoft: "#FDF0DE",
    accentOnDark: "#F6BC73",
    onAccent: "#FFFFFF",
    themeColor: "#FCF4E8",
  },
  guqingyan: {
    id: "guqingyan",
    tutorId: "tutor-guqingyan",
    label: "顾清晏（夜海群青）",
    accent: "#3A4699",
    accentStrong: "#2B357A",
    accentSoft: "#EAECF8",
    accentOnDark: "#AEB7F5",
    onAccent: "#FFFFFF",
    themeColor: "#F0F1FA",
  },
  tangling: {
    id: "tangling",
    tutorId: "tutor-tangling",
    label: "唐零（薄荷极客青）",
    accent: "#0E7C6B",
    accentStrong: "#096053",
    accentSoft: "#E1F4F0",
    accentOnDark: "#7EE0CF",
    onAccent: "#FFFFFF",
    themeColor: "#ECF8F5",
  },
  lumian: {
    id: "lumian",
    tutorId: "tutor-lumian",
    label: "鹿眠（焦糖奶茶）",
    accent: "#7D5636",
    accentStrong: "#614127",
    accentSoft: "#F4EEE9",
    accentOnDark: "#DAB99E",
    onAccent: "#FFFFFF",
    themeColor: "#F8F4F0",
  },
  sufeiyu: {
    id: "sufeiyu",
    tutorId: "tutor-sufeiyu",
    label: "苏绯羽（绯羽酒红）",
    accent: "#8E204D",
    accentStrong: "#6F163B",
    accentSoft: "#F8E7EE",
    accentOnDark: "#EDA0BE",
    onAccent: "#FFFFFF",
    themeColor: "#FBF0F4",
  },
  panda: {
    id: "panda",
    tutorId: "tutor-panda",
    label: "团团（竹叶翠绿）",
    accent: "#1B732B",
    accentStrong: "#12581F",
    accentSoft: "#E3F5E6",
    accentOnDark: "#84E296",
    onAccent: "#FFFFFF",
    themeColor: "#EFF8F0",
  },
  rabbit: {
    id: "rabbit",
    tutorId: "tutor-rabbit",
    label: "绒绒（莓果蔷薇）",
    accent: "#B22A9E",
    accentStrong: "#8D1D7C",
    accentSoft: "#F9E8F6",
    accentOnDark: "#F29EE5",
    onAccent: "#FFFFFF",
    themeColor: "#FBF0F9",
  },
  hero: {
    id: "hero",
    tutorId: "tutor-hero",
    label: "星盾侠（星盾靛蓝）",
    accent: "#4E27BF",
    accentStrong: "#3B1B99",
    accentSoft: "#ECE7FA",
    accentOnDark: "#B9A3FF",
    onAccent: "#FFFFFF",
    themeColor: "#F2EFFC",
  },
  robot: {
    id: "robot",
    tutorId: "tutor-robot",
    label: "滴答（深海青钛）",
    accent: "#0A5366",
    accentStrong: "#063E4D",
    accentSoft: "#E0F1F5",
    accentOnDark: "#7CD4E8",
    onAccent: "#FFFFFF",
    themeColor: "#EDF6F8",
  },
  luzhixing: {
    id: "luzhixing",
    tutorId: "tutor-luzhixing",
    label: "陆知行（博物古铜金）",
    accent: "#5E3E00",
    accentStrong: "#462E00",
    accentSoft: "#F5EEE0",
    accentOnDark: "#E6BE68",
    onAccent: "#FFFFFF",
    themeColor: "#FAF4E8",
  },
  yuwanci: {
    id: "yuwanci",
    tutorId: "tutor-yuwanci",
    label: "虞晚瓷（松墨瓷青）",
    accent: "#12543B",
    accentStrong: "#0B3F2B",
    accentSoft: "#E2F2EC",
    accentOnDark: "#7ED4B2",
    onAccent: "#FFFFFF",
    themeColor: "#EDF7F3",
  },
  jimingge: {
    id: "jimingge",
    tutorId: "tutor-jimingge",
    label: "纪明歌（暮莓烟紫）",
    accent: "#732D7E",
    accentStrong: "#592062",
    accentSoft: "#F4E9F6",
    accentOnDark: "#DCA0E6",
    onAccent: "#FFFFFF",
    themeColor: "#F8F0FA",
  },
  neutral: {
    id: "neutral",
    tutorId: "neutral",
    label: "中性灰蓝",
    accent: "#5B6472",
    accentStrong: "#474F5B",
    accentSoft: "#ECEEF1",
    accentOnDark: "#BFC6D0",
    onAccent: "#FFFFFF",
    themeColor: "#F2F3F5",
  },
};

export const TUTOR_THEME_IDS: TutorThemeId[] = [
  "default",
  "xuechuan",
  "shenyan",
  "lanyue",
  "chutang",
  "qingheng",
  "lanyin",
  "lingyao",
  "xiaxingye",
  "guqingyan",
  "tangling",
  "lumian",
  "sufeiyu",
  "panda",
  "rabbit",
  "hero",
  "robot",
  "luzhixing",
  "yuwanci",
  "jimingge",
  "neutral",
];

export const BUILTIN_TUTOR_THEME_IDS: TutorThemeId[] = [
  "xuechuan",
  "shenyan",
  "lanyue",
  "chutang",
  "qingheng",
  "lanyin",
  "lingyao",
  "xiaxingye",
  "guqingyan",
  "tangling",
  "lumian",
  "sufeiyu",
  "panda",
  "rabbit",
  "hero",
  "robot",
  "luzhixing",
  "yuwanci",
  "jimingge",
];

export interface SurfacePalette {
  name: string;
  surfacePage: string;
  surfaceCard: string;
  textPrimary: string;
  textSecondary: string;
  textTertiary: string;
  borderControl: string;
  statuses: Array<{ name: string; fg: string; bg: string }>;
}

export const SURFACE_PALETTES: SurfacePalette[] = [
  {
    name: "desk",
    surfacePage: "#F6F5F2",
    surfaceCard: "#FFFFFF",
    textPrimary: "#1B2126",
    textSecondary: "#55606A",
    textTertiary: "#66707A",
    borderControl: "#868D94",
    statuses: [
      { name: "ok", fg: "#1E7B4D", bg: "#E6F4EC" },
      { name: "retry", fg: "#A8480F", bg: "#FDEEE3" },
      { name: "warn", fg: "#8A5A00", bg: "#FFF4D6" },
      { name: "danger", fg: "#B3261E", bg: "#FCEBEA" },
      { name: "info", fg: "#1F5FA8", bg: "#E7F0FB" },
    ],
  },
  {
    name: "stage",
    surfacePage: "#0E1116",
    surfaceCard: "#171B22",
    textPrimary: "#F3F5F7",
    textSecondary: "#A7B0BA",
    textTertiary: "#8C96A1",
    borderControl: "#6B7480",
    statuses: [
      { name: "ok", fg: "#5FCB93", bg: "#171B22" },
      { name: "retry", fg: "#F0A06A", bg: "#171B22" },
      { name: "warn", fg: "#E8B84A", bg: "#171B22" },
      { name: "danger", fg: "#F28B82", bg: "#171B22" },
      { name: "info", fg: "#7FB2F0", bg: "#171B22" },
    ],
  },
  {
    name: "paper-desk",
    surfacePage: "#FFFDF6",
    surfaceCard: "#FFFDF6",
    textPrimary: "#1F2A30",
    textSecondary: "#5A656C",
    textTertiary: "#606A71",
    borderControl: "#7D848B",
    statuses: [
      { name: "ok", fg: "#1E7B4D", bg: "#E6F4EC" },
      { name: "retry", fg: "#A8480F", bg: "#FDEEE3" },
      { name: "warn", fg: "#8A5A00", bg: "#FFF4D6" },
      { name: "danger", fg: "#B3261E", bg: "#FCEBEA" },
      { name: "info", fg: "#1F5FA8", bg: "#E7F0FB" },
    ],
  },
  {
    name: "paper-stage",
    surfacePage: "#F6F2E6",
    surfaceCard: "#F6F2E6",
    textPrimary: "#1F2A30",
    textSecondary: "#5A656C",
    textTertiary: "#606A71",
    borderControl: "#7D848B",
    statuses: [
      { name: "ok", fg: "#1E7B4D", bg: "#E6F4EC" },
      { name: "retry", fg: "#A8480F", bg: "#FDEEE3" },
      { name: "warn", fg: "#8A5A00", bg: "#FFF4D6" },
      { name: "danger", fg: "#B3261E", bg: "#FCEBEA" },
      { name: "info", fg: "#1F5FA8", bg: "#E7F0FB" },
    ],
  },
];

export type AudienceThemeBand = "primary" | "teen" | "adult";

export interface AudienceThemePalette {
  band: AudienceThemeBand;
  surfacePage: string;
  surfaceCard: string;
  surfaceSunken: string;
  textPrimary: string;
  textSecondary: string;
  textTertiary: string;
  borderControl: string;
  radiusSm: string;
  radiusMd: string;
  radiusLg: string;
  bodySize: string;
  motionBaseMs: number;
}

export const AUDIENCE_THEME_BANDS: AudienceThemeBand[] = ["primary", "teen", "adult"];

export const AUDIENCE_THEMES: Record<AudienceThemeBand, AudienceThemePalette> = {
  primary: {
    band: "primary",
    surfacePage: "#FBF7EE",
    surfaceCard: "#FFFDF8",
    surfaceSunken: "#F4ECDC",
    textPrimary: "#1F2224",
    textSecondary: "#51585F",
    textTertiary: "#60676E",
    borderControl: "#7B756A",
    radiusSm: "10px",
    radiusMd: "16px",
    radiusLg: "22px",
    bodySize: "1.0625rem",
    motionBaseMs: 240,
  },
  teen: {
    band: "teen",
    surfacePage: "#F4F6FA",
    surfaceCard: "#FFFFFF",
    surfaceSunken: "#EAEEF5",
    textPrimary: "#17202A",
    textSecondary: "#4C5866",
    textTertiary: "#5E6A78",
    borderControl: "#788394",
    radiusSm: "8px",
    radiusMd: "12px",
    radiusLg: "18px",
    bodySize: "1rem",
    motionBaseMs: 190,
  },
  adult: {
    band: "adult",
    surfacePage: "#F5F5F3",
    surfaceCard: "#FFFFFF",
    surfaceSunken: "#ECECE8",
    textPrimary: "#1A1E22",
    textSecondary: "#505860",
    textTertiary: "#616970",
    borderControl: "#7C8288",
    radiusSm: "4px",
    radiusMd: "8px",
    radiusLg: "12px",
    bodySize: "0.9375rem",
    motionBaseMs: 150,
  },
};

export function resolveAudienceThemeBand(themeBand?: string | null): AudienceThemeBand | null {
  if (themeBand === "primary" || themeBand === "teen" || themeBand === "adult") {
    return themeBand;
  }
  return null;
}

export function applyAudienceTheme(themeBand?: string | null, root?: HTMLElement): void {
  const target = root ?? (typeof document !== "undefined" ? document.documentElement : null);
  if (!target) return;
  const resolved = resolveAudienceThemeBand(themeBand);
  if (resolved) {
    target.dataset.audience = resolved;
  } else {
    delete target.dataset.audience;
  }
}

export function resolveTutorThemeId(theme?: string | null): TutorThemeId {
  if (theme && theme in TUTOR_THEMES) {
    return theme as TutorThemeId;
  }
  return "default";
}

export function applyTutorTheme(themeId: TutorThemeId, tutorId?: string, root?: HTMLElement): void {
  const target = root ?? (typeof document !== "undefined" ? document.documentElement : null);
  if (!target) return;
  const palette = TUTOR_THEMES[themeId] ?? TUTOR_THEMES.default;
  target.dataset.theme = palette.id;
  target.dataset.tutor = tutorId ?? palette.tutorId;
  target.style.setProperty("--accent", palette.accent);
  target.style.setProperty("--accent-strong", palette.accentStrong);
  target.style.setProperty("--accent-soft", palette.accentSoft);
  target.style.setProperty("--theme-accent-strong", palette.accentStrong);
  target.style.setProperty("--theme-accent-soft", palette.accentSoft);
  target.style.setProperty("--accent-on-dark", palette.accentOnDark);
  target.style.setProperty("--on-accent", palette.onAccent);
  if (typeof document !== "undefined" && !document.querySelector('[data-surface="stage"]')) {
    const meta = document.querySelector<HTMLMetaElement>('meta[name="theme-color"]');
    if (meta) meta.content = palette.themeColor;
  }
}
