import { useEffect, useMemo, useState } from "react";
import clsx from "clsx";
import { Button } from "../../ui/button";
import { Award, BookOpen, Calendar, Check, Lock, Sparkles, Star } from "../../ui/icons";
import { TutorAvatar } from "../../ui/tutor-avatar";
import {
  FocusGrowthWidget,
  TutorPeek,
  TutorRoomBackdrop,
  type RoomDecorItem,
} from "../visuals";
import {
  createTimeCapsule,
  fetchRewardsCollection,
  fetchRewardsState,
  fetchTimeCapsules,
  updateRewardsSettings,
  type RewardsCollectionResponse,
  type RewardsStateResponse,
  type StickerProgressItem,
  type TimeCapsuleItem,
} from "./api";

export interface TutorCardMeta {
  tutorId: string;
  name: string;
  avatarUrl?: string | null;
  tagline?: string;
}

export interface CollectionPageProps {
  tutors?: TutorCardMeta[];
  initialState?: RewardsStateResponse | null;
  initialCollection?: RewardsCollectionResponse | null;
  initialCapsules?: TimeCapsuleItem[];
  onToggleGamification?: (enabled: boolean) => Promise<void> | void;
  onCreateCapsule?: (payload: {
    message: string;
    unlock_date: string;
  }) => Promise<TimeCapsuleItem>;
  className?: string;
}

type CollectionTab = "stickers" | "cards" | "decor" | "stories";

interface DeskDecorOption {
  id: RoomDecorItem;
  title: string;
  requirement: string;
  minUnlockedStickers: number;
}

const DESK_DECOR_OPTIONS: DeskDecorOption[] = [
  { id: "bookshelf", title: "暖木书架", requirement: "完成首节课程解锁", minUnlockedStickers: 0 },
  { id: "desk_lamp", title: "黄铜暖光台灯", requirement: "累计点亮 1 枚里程碑贴纸", minUnlockedStickers: 1 },
  { id: "plant", title: "窗台小绿植", requirement: "累计点亮 3 枚里程碑贴纸", minUnlockedStickers: 3 },
  { id: "star_globe", title: "观星天球仪", requirement: "累计点亮 6 枚里程碑贴纸", minUnlockedStickers: 6 },
  { id: "window_curtain", title: "晴窗纱帘", requirement: "累计点亮 9 枚里程碑贴纸", minUnlockedStickers: 9 },
];

function StickerGlyph({ slot, unlocked }: { slot: number; unlocked: boolean }) {
  const stroke = unlocked ? "var(--accent-strong)" : "var(--text-tertiary)";
  const fill = unlocked ? "var(--accent-soft)" : "var(--surface-sunken)";
  return (
    <svg viewBox="0 0 64 64" className="h-14 w-14" aria-hidden="true">
      <rect
        x="6"
        y="6"
        width="52"
        height="52"
        rx="16"
        fill={fill}
        stroke={stroke}
        strokeWidth="2"
        strokeDasharray={unlocked ? undefined : "4 3"}
      />
      {slot % 3 === 1 ? (
        <path
          d="M32 16l4 10 11 1.5-8 7.5 2 11-9-5-9 5 2-11-8-7.5 11-1.5z"
          fill={unlocked ? "var(--warn)" : "none"}
          stroke={stroke}
          strokeWidth="2"
          strokeLinejoin="round"
        />
      ) : slot % 3 === 2 ? (
        <>
          <circle cx="32" cy="32" r="13" fill="none" stroke={stroke} strokeWidth="2.2" />
          <ellipse
            cx="32"
            cy="32"
            rx="19"
            ry="7"
            fill="none"
            stroke={unlocked ? "var(--accent)" : stroke}
            strokeWidth="2"
            transform="rotate(-22 32 32)"
          />
          <circle cx="32" cy="32" r="4" fill={unlocked ? "var(--warn)" : stroke} />
        </>
      ) : (
        <path
          d="M21 34l7 7 15-16"
          fill="none"
          stroke={unlocked ? "var(--ok)" : stroke}
          strokeWidth="3.5"
          strokeLinecap="round"
          strokeLinejoin="round"
        />
      )}
    </svg>
  );
}

export function CollectionPage({
  tutors = [],
  initialState = null,
  initialCollection = null,
  initialCapsules,
  onToggleGamification,
  onCreateCapsule,
  className,
}: CollectionPageProps) {
  const [state, setState] = useState<RewardsStateResponse | null>(initialState);
  const [collection, setCollection] = useState<RewardsCollectionResponse | null>(initialCollection);
  const [capsules, setCapsules] = useState<TimeCapsuleItem[]>(initialCapsules ?? []);
  const [loading, setLoading] = useState<boolean>(!initialCollection);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [tab, setTab] = useState<CollectionTab>("stickers");
  const [selectedTutorId, setSelectedTutorId] = useState<string>("");
  const [equippedDecor, setEquippedDecor] = useState<RoomDecorItem[]>(["bookshelf", "desk_lamp"]);
  const [capsuleMessage, setCapsuleMessage] = useState("");
  const [capsuleDate, setCapsuleDate] = useState("");
  const [savingCapsule, setSavingCapsule] = useState(false);
  const [togglingGamification, setTogglingGamification] = useState(false);

  useEffect(() => {
    if (initialCollection) {
      return;
    }
    let cancelled = false;
    void Promise.all([
      fetchRewardsState().catch(() => null),
      fetchRewardsCollection(),
      fetchTimeCapsules(true).catch(() => []),
    ])
      .then(([nextState, nextCollection, nextCapsules]) => {
        if (cancelled) return;
        setState(nextState);
        setCollection(nextCollection);
        setCapsules(nextCapsules);
        setErrorMsg(null);
      })
      .catch((err) => {
        if (cancelled) return;
        setErrorMsg(err instanceof Error ? err.message : "加载收藏册失败");
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [initialCollection]);

  const tutorIds = useMemo(() => {
    if (!collection) return [];
    return Object.keys(collection.stickers);
  }, [collection]);

  const activeTutorId = selectedTutorId || tutorIds[0] || "";

  const tutorLookup = useMemo(() => {
    const map = new Map<string, TutorCardMeta>();
    for (const item of tutors) {
      map.set(item.tutorId, item);
    }
    if (collection) {
      for (const growth of collection.focus_growth) {
        if (!map.has(growth.tutor_id)) {
          map.set(growth.tutor_id, {
            tutorId: growth.tutor_id,
            name: growth.tutor_name,
          });
        }
      }
    }
    return map;
  }, [collection, tutors]);

  const allStickers = useMemo<StickerProgressItem[]>(() => {
    if (!collection) return [];
    return Object.values(collection.stickers).flat();
  }, [collection]);

  const unlockedStickerCount = useMemo(
    () => allStickers.filter((item) => item.unlocked).length,
    [allStickers],
  );

  const visibleStickers = useMemo(
    () => (collection && activeTutorId ? collection.stickers[activeTutorId] ?? [] : []),
    [activeTutorId, collection],
  );

  const gamificationVisible = collection?.gamification_visible ?? state?.gamification_visible ?? true;
  const sprintHidden = collection?.sprint_mode_hidden ?? state?.sprint_mode_hidden ?? false;

  const handleEnableGamification = async () => {
    setTogglingGamification(true);
    try {
      if (onToggleGamification) {
        await onToggleGamification(true);
      } else {
        const updated = await updateRewardsSettings({ gamification_enabled: true });
        setState(updated);
      }
      setCollection((prev) => (prev ? { ...prev, gamification_visible: true } : prev));
    } finally {
      setTogglingGamification(false);
    }
  };

  const handleCreateCapsule = async () => {
    if (!capsuleMessage.trim() || !capsuleDate) return;
    setSavingCapsule(true);
    try {
      const created = onCreateCapsule
        ? await onCreateCapsule({ message: capsuleMessage.trim(), unlock_date: capsuleDate })
        : await createTimeCapsule({ message: capsuleMessage.trim(), unlock_date: capsuleDate });
      setCapsules((prev) => [created, ...prev]);
      setCapsuleMessage("");
      setCapsuleDate("");
    } finally {
      setSavingCapsule(false);
    }
  };

  const toggleDecor = (item: DeskDecorOption) => {
    if (unlockedStickerCount < item.minUnlockedStickers) return;
    setEquippedDecor((prev) =>
      prev.includes(item.id) ? prev.filter((id) => id !== item.id) : [...prev, item.id],
    );
  };

  if (loading) {
    return (
      <div className="mx-auto max-w-5xl p-6 text-ui text-fg-secondary">
        正在打开里程碑收藏册…
      </div>
    );
  }

  if (errorMsg || !collection) {
    return (
      <div className="mx-auto max-w-3xl p-6">
        <TutorPeek
          variant="empty-state"
          tutorName="伴学老师"
          message={errorMsg ?? "暂时还没有收藏记录，完成第一堂课就能点亮第一枚贴纸。"}
        />
      </div>
    );
  }

  if (!gamificationVisible) {
    return (
      <div
        data-gamification-muted="true"
        className={clsx("mx-auto max-w-3xl px-4 py-8", className)}
      >
        <section className="rounded-xl border border-line-subtle bg-surface-card p-6 shadow-1 space-y-4">
          <div className="flex items-center gap-2 text-accent-strong">
            <Sparkles className="h-5 w-5" aria-hidden="true" />
            <h1 className="text-title font-semibold text-fg-primary">
              {sprintHidden ? "冲刺模式已静默收藏装饰" : "激励与收藏当前已静音"}
            </h1>
          </div>
          <p className="text-ui text-fg-secondary">
            {sprintHidden
              ? "当前课程处于考前冲刺节奏，收藏与装饰元素已自动隐藏，帮助你把注意力留给复习与模考。退出冲刺后随时可查看。"
              : "为了保持安静专注的书桌节奏，贴纸册、老师卡牌与微交互已默认关闭。你也可以随时自主开启。"}
          </p>
          {!sprintHidden ? (
            <Button
              variant="primary"
              size="md"
              pending={togglingGamification}
              onClick={() => void handleEnableGamification()}
            >
              开启贴纸与收藏册
            </Button>
          ) : null}
        </section>
      </div>
    );
  }

  const activeGrowth = collection.focus_growth.find((g) => g.tutor_id === activeTutorId);

  return (
    <TutorRoomBackdrop
      unlockedDecor={equippedDecor}
      className={clsx("min-h-full w-full overflow-x-clip", className)}
    >
      <div
        data-deterministic-only="true"
        className="mx-auto max-w-6xl space-y-6 px-4 py-6 sm:px-6"
      >
        {/* Header Summary */}
        <header className="flex flex-wrap items-center justify-between gap-4 rounded-xl border border-line-subtle bg-surface-card p-5 shadow-1">
          <div className="space-y-1">
            <div className="flex flex-wrap items-center gap-2">
              <span className="inline-flex items-center gap-1 rounded-full bg-ok-soft px-2.5 py-0.5 text-caption font-semibold text-ok-text">
                <Check className="h-3.5 w-3.5" aria-hidden="true" />
                全部按学习里程碑确定解锁
              </span>
              <span className="inline-flex items-center gap-1 rounded-full bg-accent-soft px-2.5 py-0.5 text-caption font-semibold text-accent-strong">
                Lv.{collection.level_info.level} · {collection.level_info.title}
              </span>
            </div>
            <h1 className="text-headline font-semibold text-fg-primary">里程碑收藏册</h1>
            <p className="text-ui text-fg-secondary">
              已解锁 {unlockedStickerCount} / {allStickers.length} 枚贴纸 ·{" "}
              {collection.achievements.filter((a) => a.unlocked).length} /{" "}
              {collection.achievements.length} 项成就
            </p>
          </div>

          <nav
            role="tablist"
            aria-label="收藏分区"
            className="flex flex-wrap gap-1.5 rounded-lg bg-surface-sunken p-1"
          >
            {(
              [
                ["stickers", "贴纸册"],
                ["cards", "老师卡牌"],
                ["decor", "书桌装扮"],
                ["stories", "剧情与时间胶囊"],
              ] as const
            ).map(([key, label]) => (
              <button
                key={key}
                type="button"
                role="tab"
                aria-selected={tab === key}
                onClick={() => setTab(key)}
                className={clsx(
                  "rounded-md px-3 py-1.5 text-ui font-medium transition-colors duration-fast",
                  tab === key
                    ? "bg-surface-card text-accent-strong shadow-1"
                    : "text-fg-secondary hover:text-fg-primary",
                )}
              >
                {label}
              </button>
            ))}
          </nav>
        </header>

        {/* Tab 1: Deterministic Milestone Sticker Book */}
        {tab === "stickers" ? (
          <section className="space-y-4">
            <div className="flex flex-wrap items-center gap-2">
              {tutorIds.map((tid) => {
                const meta = tutorLookup.get(tid);
                const list = collection.stickers[tid] ?? [];
                const owned = list.filter((s) => s.unlocked).length;
                return (
                  <button
                    key={tid}
                    type="button"
                    aria-pressed={activeTutorId === tid}
                    onClick={() => setSelectedTutorId(tid)}
                    className={clsx(
                      "inline-flex items-center gap-2 rounded-full border px-3 py-1.5 text-caption font-semibold transition-colors duration-fast",
                      activeTutorId === tid
                        ? "border-accent bg-accent-soft text-accent-strong"
                        : "border-line-subtle bg-surface-card text-fg-secondary hover:bg-surface-sunken",
                    )}
                  >
                    <span>{meta?.name ?? tid}</span>
                    <span className="opacity-75">
                      {owned}/{list.length}
                    </span>
                  </button>
                );
              })}
            </div>

            {activeGrowth ? (
              <FocusGrowthWidget
                title={activeGrowth.title}
                tutorName={activeGrowth.tutor_name}
                visualKind={activeGrowth.visual_kind}
                focusBlocks={activeGrowth.focus_blocks}
                stage={activeGrowth.stage}
                compact
              />
            ) : null}

            <div className="grid grid-cols-1 gap-3.5 sm:grid-cols-2 lg:grid-cols-4">
              {visibleStickers.map((sticker) => {
                const pct = Math.min(
                  100,
                  Math.round((sticker.current / Math.max(1, sticker.threshold)) * 100),
                );
                return (
                  <article
                    key={sticker.id}
                    data-sticker-id={sticker.id}
                    data-unlocked={sticker.unlocked ? "true" : "false"}
                    className={clsx(
                      "flex flex-col items-center gap-2.5 rounded-xl border p-4 text-center",
                      sticker.unlocked
                        ? "border-line-subtle bg-surface-card shadow-1"
                        : "border-dashed border-line-default bg-surface-sunken/70",
                    )}
                  >
                    <StickerGlyph slot={sticker.slot} unlocked={sticker.unlocked} />
                    <h2 className="text-ui font-semibold text-fg-primary">{sticker.title}</h2>
                    <p className="text-caption text-fg-secondary">{sticker.caption}</p>
                    {sticker.unlocked ? (
                      <span className="inline-flex items-center gap-1 rounded-full bg-ok-soft px-2.5 py-0.5 text-caption font-semibold text-ok-text">
                        <Check className="h-3 w-3" aria-hidden="true" />
                        已解锁
                      </span>
                    ) : (
                      <div className="w-full space-y-1 pt-1">
                        <div className="h-1.5 w-full overflow-hidden rounded-full bg-surface-card">
                          <div
                            className="h-full rounded-full bg-accent"
                            style={{ width: `${pct}%` }}
                          />
                        </div>
                        <span className="block text-caption font-medium text-accent-strong">
                          里程碑进度 {sticker.current} / {sticker.threshold}
                        </span>
                      </div>
                    )}
                  </article>
                );
              })}
            </div>
          </section>
        ) : null}

        {/* Tab 2: Tutor Collectible Cards (Uncropped Portraits) */}
        {tab === "cards" ? (
          <section className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
            {tutorIds.map((tid, idx) => {
              const meta = tutorLookup.get(tid);
              const list = collection.stickers[tid] ?? [];
              const owned = list.filter((s) => s.unlocked).length;
              const unlockedCard = owned >= 1;
              return (
                <article
                  key={tid}
                  data-tutor-card={tid}
                  className={clsx(
                    "overflow-hidden rounded-xl border bg-surface-card p-3 shadow-1 space-y-3",
                    unlockedCard ? "border-accent" : "border-line-subtle opacity-85",
                  )}
                >
                  <div className="relative aspect-[3/4] w-full overflow-hidden rounded-lg bg-surface-sunken">
                    {meta?.avatarUrl ? (
                      <img
                        src={meta.avatarUrl}
                        alt={meta.name}
                        decoding="async"
                        loading="lazy"
                        className="h-full w-full object-cover object-[50%_20%]"
                      />
                    ) : (
                      <div className="grid h-full w-full place-items-center">
                        <TutorAvatar name={meta?.name ?? tid} size="xl" ring={unlockedCard} />
                      </div>
                    )}
                    <span className="absolute top-2 left-2 rounded-sm bg-surface-card/90 px-2 py-0.5 text-caption font-semibold text-fg-primary">
                      NO.{String(idx + 1).padStart(2, "0")}
                    </span>
                  </div>
                  <div className="space-y-0.5">
                    <h2 className="text-body font-semibold text-fg-primary">
                      {meta?.name ?? tid}
                    </h2>
                    <p className="text-caption text-fg-secondary">
                      {unlockedCard
                        ? `已点亮 ${owned} / ${list.length} 枚同课贴纸`
                        : "完成 1 节同课后解锁纪念卡牌"}
                    </p>
                  </div>
                </article>
              );
            })}
          </section>
        ) : null}

        {/* Tab 3: Desk Decor Preview & Selector */}
        {tab === "decor" ? (
          <section className="grid grid-cols-1 gap-4 lg:grid-cols-2">
            <div className="overflow-hidden rounded-xl border border-line-subtle bg-surface-card p-4 shadow-1 space-y-3">
              <h2 className="text-body font-semibold text-fg-primary">老师房间书桌装扮预览</h2>
              <TutorRoomBackdrop
                timeOfDay="afternoon"
                unlockedDecor={equippedDecor}
                className="h-60 rounded-lg border border-line-subtle"
              >
                <div className="flex h-60 items-end p-4">
                  <span className="rounded-full bg-surface-card/90 px-3 py-1 text-caption font-medium text-fg-primary shadow-1">
                    当前摆放 {equippedDecor.length} 件物件
                  </span>
                </div>
              </TutorRoomBackdrop>
            </div>

            <div className="rounded-xl border border-line-subtle bg-surface-card p-4 shadow-1 space-y-3">
              <h2 className="text-body font-semibold text-fg-primary">按里程碑解锁的书桌物件</h2>
              <div className="grid gap-2.5">
                {DESK_DECOR_OPTIONS.map((item) => {
                  const unlocked = unlockedStickerCount >= item.minUnlockedStickers;
                  const active = equippedDecor.includes(item.id);
                  return (
                    <button
                      key={item.id}
                      type="button"
                      disabled={!unlocked}
                      onClick={() => toggleDecor(item)}
                      className={clsx(
                        "flex items-center justify-between gap-3 rounded-lg border px-3.5 py-2.5 text-left transition-colors duration-fast",
                        active
                          ? "border-accent bg-accent-soft text-accent-strong"
                          : unlocked
                            ? "border-line-subtle bg-surface-page text-fg-primary hover:bg-surface-sunken"
                            : "border-dashed border-line-default bg-surface-sunken/60 text-fg-tertiary cursor-not-allowed",
                      )}
                    >
                      <div>
                        <div className="text-ui font-semibold">{item.title}</div>
                        <div className="text-caption opacity-85">{item.requirement}</div>
                      </div>
                      <span className="inline-flex items-center gap-1 text-caption font-semibold">
                        {!unlocked ? (
                          <>
                            <Lock className="h-3.5 w-3.5" aria-hidden="true" />
                            待解锁
                          </>
                        ) : active ? (
                          "已摆放"
                        ) : (
                          "摆放"
                        )}
                      </span>
                    </button>
                  );
                })}
              </div>
            </div>
          </section>
        ) : null}

        {/* Tab 4: Story Chapters & Time Capsules */}
        {tab === "stories" ? (
          <section className="grid grid-cols-1 gap-5 lg:grid-cols-2">
            <div className="rounded-xl border border-line-subtle bg-surface-card p-5 shadow-1 space-y-3">
              <div className="flex items-center gap-2">
                <BookOpen className="h-4 w-4 text-accent-strong" aria-hidden="true" />
                <h2 className="text-body font-semibold text-fg-primary">伴学剧情章节</h2>
              </div>
              {collection.story_chapters.length === 0 ? (
                <p className="text-ui text-fg-secondary">
                  完成课程后会自动解锁老师的伴学故事章节，学完即可阅读。
                </p>
              ) : (
                <div className="space-y-2.5">
                  {collection.story_chapters.map((chapter) => {
                    const meta = tutorLookup.get(chapter.tutor_id);
                    return (
                      <article
                        key={`${chapter.tutor_id}-${chapter.chapter_no}`}
                        className="rounded-lg border border-line-subtle bg-surface-page p-3.5"
                      >
                        <div className="flex items-center justify-between gap-2">
                          <strong className="text-ui font-semibold text-fg-primary">
                            {meta?.name ?? chapter.tutor_id} · 第 {chapter.chapter_no} 章
                            {chapter.title ? `「${chapter.title}」` : ""}
                          </strong>
                          <span className="text-caption text-fg-tertiary">
                            {chapter.unlocked_at.slice(0, 10)}
                          </span>
                        </div>
                        {chapter.excerpt ? (
                          <p className="mt-1.5 text-caption text-fg-secondary">{chapter.excerpt}</p>
                        ) : null}
                      </article>
                    );
                  })}
                </div>
              )}
            </div>

            <div className="rounded-xl border border-line-subtle bg-surface-card p-5 shadow-1 space-y-4">
              <div className="flex items-center gap-2">
                <Calendar className="h-4 w-4 text-accent-strong" aria-hidden="true" />
                <h2 className="text-body font-semibold text-fg-primary">时间胶囊 · 写给未来的自己</h2>
              </div>

              <div className="space-y-2.5">
                <textarea
                  rows={3}
                  value={capsuleMessage}
                  onChange={(e) => setCapsuleMessage(e.target.value)}
                  placeholder="写一句给考后自己的话…"
                  className="w-full rounded-md border border-line-control bg-surface-page px-3 py-2 text-ui text-fg-primary"
                />
                <div className="flex flex-wrap items-center gap-2">
                  <input
                    type="date"
                    aria-label="开启日期"
                    value={capsuleDate}
                    onChange={(e) => setCapsuleDate(e.target.value)}
                    className="h-9 rounded-md border border-line-control bg-surface-page px-3 text-ui text-fg-primary"
                  />
                  <Button
                    variant="primary"
                    size="sm"
                    pending={savingCapsule}
                    disabled={!capsuleMessage.trim() || !capsuleDate}
                    onClick={() => void handleCreateCapsule()}
                  >
                    封存时间胶囊
                  </Button>
                </div>
              </div>

              <div className="space-y-2">
                {capsules.map((cap) => (
                  <article
                    key={cap.id}
                    data-capsule-unlocked={cap.is_unlocked ? "true" : "false"}
                    className="rounded-lg border border-line-subtle bg-surface-page p-3"
                  >
                    <div className="flex items-center justify-between text-caption text-fg-tertiary">
                      <span>开启日：{cap.unlock_date}</span>
                      <span>{cap.is_unlocked ? "已开启" : "封存中"}</span>
                    </div>
                    <p className="mt-1 text-ui text-fg-primary">
                      {cap.is_unlocked && cap.message
                        ? cap.message
                        : "到达开启日期后自动拆封。"}
                    </p>
                  </article>
                ))}
              </div>
            </div>
          </section>
        ) : null}

        {/* Achievements Strip */}
        <section className="rounded-xl border border-line-subtle bg-surface-card p-5 shadow-1 space-y-3">
          <div className="flex items-center gap-2">
            <Award className="h-4 w-4 text-accent-strong" aria-hidden="true" />
            <h2 className="text-body font-semibold text-fg-primary">阶段成就里程碑</h2>
          </div>
          <div className="grid grid-cols-1 gap-2.5 sm:grid-cols-2 lg:grid-cols-3">
            {collection.achievements.slice(0, 6).map((ach) => (
              <div
                key={ach.id}
                className={clsx(
                  "flex items-center gap-3 rounded-lg border px-3.5 py-2.5",
                  ach.unlocked
                    ? "border-ok bg-ok-soft/45"
                    : "border-line-subtle bg-surface-page",
                )}
              >
                <Star
                  className={clsx(
                    "h-4 w-4 shrink-0",
                    ach.unlocked ? "text-ok-text" : "text-fg-tertiary",
                  )}
                  aria-hidden="true"
                />
                <div className="min-w-0 flex-1">
                  <div className="truncate text-ui font-semibold text-fg-primary">{ach.title}</div>
                  <div className="truncate text-caption text-fg-secondary">{ach.description}</div>
                </div>
                <span className="text-caption font-semibold text-fg-tertiary">
                  {ach.current}/{ach.threshold}
                </span>
              </div>
            ))}
          </div>
        </section>
      </div>
    </TutorRoomBackdrop>
  );
}
