import { useCallback, useEffect, useRef, useState } from "react";
import clsx from "clsx";
import { ApiError, errorCodeOf, publicMessage } from "../../app/api";
import { Button } from "../../ui/button";
import { ExportImageButton } from "../../ui/export-image-button";
import {
  Award,
  Check,
  Clock,
  Copy,
  Eye,
  Flame,
  Heart,
  RefreshCw,
  Send,
  Shield,
  Smartphone,
  Sparkles,
  TrendingUp,
} from "../../ui/icons";
import {
  createParentPraise,
  fetchParentChangeLog,
  fetchParentOverview,
  fetchParentPairingStatus,
  fetchSessionIdentity,
  formatFeedbackCardForWeChat,
  issueParentPairingTicket,
  patchParentSettings,
  revokeParentSessions,
  type LessonFeedbackCard,
  type ParentOverviewResponse,
  type ParentPairingStatus,
  type ParentPraiseInput,
  type ParentPraiseResponse,
  type ParentSettings,
  type ParentSettingsPatchInput,
  type ProgressReport,
  type SessionIdentity,
  type SettingsChangeLogEntry,
  type SupervisionIntensity,
} from "./api";

export interface ParentPageProps {
  initialSession?: SessionIdentity | null;
  initialOverview?: ParentOverviewResponse | null;
  initialChangeLog?: SettingsChangeLogEntry[];
  initialPairing?: ParentPairingStatus | null;
  onSaveSettings?: (payload: ParentSettingsPatchInput) => Promise<ParentSettings>;
  onSendPraise?: (payload: ParentPraiseInput) => Promise<ParentPraiseResponse>;
  onIssuePairing?: () => Promise<ParentPairingStatus>;
  onRevokePairing?: () => Promise<{ revoked: number }>;
  className?: string;
}

const INTENSITY_OPTIONS: Array<{
  id: SupervisionIntensity;
  title: string;
  desc: string;
}> = [
  { id: "quiet", title: "轻声陪伴", desc: "仅记录节律，不主动打断" },
  { id: "standard", title: "标准提醒", desc: "离开偏久时由助教温和问候" },
  { id: "strict", title: "及时跟进", desc: "更灵敏的走神回拉与微检" },
];

const PRAISE_PRESETS = [
  "今天专注得很棒，继续保持！",
  "这周坚持打卡辛苦啦，为你骄傲！",
  "错题订正得很认真，给你点个大大的赞！",
];

const SETTING_KEY_LABELS: Record<string, string> = {
  supervision_intensity: "陪伴提醒强度",
  reward_pledge: "家庭激励约定",
  rest_22_enabled: "22:00 晚间休息提醒",
  eye_40_enabled: "40 分钟护眼提醒",
  parent_praise: "家长鼓励留言",
};

function QrMatrixSvg({ modules }: { modules: string[] }) {
  const size = modules.length;
  if (size === 0) return null;
  const quietZone = 2;
  const viewSize = size + quietZone * 2;
  const cells: Array<{ x: number; y: number }> = [];
  modules.forEach((row, y) => {
    for (let x = 0; x < row.length; x += 1) {
      const ch = row[x];
      if (ch === "#" || ch === "1" || ch === "X") {
        cells.push({ x: x + quietZone, y: y + quietZone });
      }
    }
  });
  return (
    <svg
      viewBox={`0 0 ${viewSize} ${viewSize}`}
      className="h-40 w-40 rounded-xl border border-line-subtle bg-surface-card p-2"
      role="img"
      aria-label="家长只读配对二维码"
      data-qr-matrix="true"
    >
      <rect x={0} y={0} width={viewSize} height={viewSize} fill="var(--surface-card)" />
      {cells.map((cell) => (
        <rect
          key={`${cell.x}-${cell.y}`}
          x={cell.x}
          y={cell.y}
          width={1}
          height={1}
          fill="var(--text-primary)"
        />
      ))}
    </svg>
  );
}

function FeedbackPosterCard({ card }: { card: LessonFeedbackCard }) {
  const cardRef = useRef<HTMLDivElement | null>(null);
  const [copiedText, setCopiedText] = useState(false);

  const mastered = Array.isArray(card.metrics.mastered_kps)
    ? card.metrics.mastered_kps.filter(Boolean)
    : [];
  const durationMinutes =
    typeof card.metrics.duration_minutes === "number"
      ? Math.round(card.metrics.duration_minutes)
      : null;
  const accuracyPct =
    typeof card.metrics.accuracy_pct === "number"
      ? Math.round(card.metrics.accuracy_pct)
      : null;
  const awayCount =
    typeof card.metrics.away_count === "number" ? card.metrics.away_count : 0;

  const handleCopyWeChat = async () => {
    const text = formatFeedbackCardForWeChat(card);
    try {
      if (navigator.clipboard && typeof navigator.clipboard.writeText === "function") {
        await navigator.clipboard.writeText(text);
      }
      setCopiedText(true);
      window.setTimeout(() => setCopiedText(false), 2200);
    } catch {
      setCopiedText(false);
    }
  };

  return (
    <article
      className="rounded-xl border border-line-subtle bg-surface-card p-4 shadow-1"
      data-feedback-card={card.id}
    >
      <div
        ref={cardRef}
        className="space-y-3 rounded-lg border border-line-subtle bg-surface-page p-4"
      >
        <div className="flex flex-wrap items-center justify-between gap-2">
          <span className="inline-flex items-center gap-1.5 rounded-full bg-accent-soft px-2.5 py-0.5 text-caption font-semibold text-accent-strong">
            <Sparkles className="h-3.5 w-3.5" aria-hidden="true" />
            晚间学习反馈卡
          </span>
          <span className="text-caption text-fg-tertiary">
            {card.created_at.slice(0, 16).replace("T", " ")}
          </span>
        </div>

        <p className="text-ui leading-relaxed text-fg-primary">{card.narrative}</p>

        <div className="grid grid-cols-3 gap-2 text-center">
          <div className="rounded-lg bg-surface-card px-2 py-2">
            <p className="text-caption text-fg-tertiary">专注时长</p>
            <p className="text-ui font-semibold text-fg-primary">
              {durationMinutes !== null ? `${durationMinutes} 分钟` : "已完成"}
            </p>
          </div>
          <div className="rounded-lg bg-surface-card px-2 py-2">
            <p className="text-caption text-fg-tertiary">练习正确率</p>
            <p className="text-ui font-semibold text-fg-primary">
              {accuracyPct !== null ? `${accuracyPct}%` : "—"}
            </p>
          </div>
          <div className="rounded-lg bg-surface-card px-2 py-2">
            <p className="text-caption text-fg-tertiary">中途离开</p>
            <p className="text-ui font-semibold text-fg-primary">{awayCount} 次</p>
          </div>
        </div>

        {mastered.length > 0 ? (
          <div className="flex flex-wrap gap-1.5">
            {mastered.map((kp) => (
              <span
                key={kp}
                className="rounded-full border border-line-subtle bg-surface-card px-2.5 py-0.5 text-caption text-fg-secondary"
              >
                {kp}
              </span>
            ))}
          </div>
        ) : null}
      </div>

      <div className="mt-3 flex flex-wrap items-center gap-2">
        <ExportImageButton
          targetRef={cardRef}
          filename={`feedback-${card.lesson_id}.png`}
          label="导出图片"
          copyLabel="复制图片"
          size="sm"
        />
        <Button
          type="button"
          size="sm"
          variant="secondary"
          leftIcon={
            copiedText ? (
              <Check className="h-3.5 w-3.5 text-ok-text" aria-hidden="true" />
            ) : (
              <Copy className="h-3.5 w-3.5" aria-hidden="true" />
            )
          }
          onClick={() => void handleCopyWeChat()}
          data-copy-wechat-btn={card.id}
        >
          {copiedText ? "已复制微信文字版" : "复制微信文字版"}
        </Button>
      </div>
    </article>
  );
}

function DeltaPill({
  label,
  value,
  unit = "",
  invertBetter = false,
}: {
  label: string;
  value: number | null | undefined;
  unit?: string;
  invertBetter?: boolean;
}) {
  if (typeof value !== "number" || Number.isNaN(value)) {
    return (
      <div className="rounded-lg bg-surface-sunken px-3 py-2">
        <p className="text-caption text-fg-tertiary">{label}</p>
        <p className="text-ui font-semibold text-fg-secondary">持平</p>
      </div>
    );
  }
  const positive = invertBetter ? value <= 0 : value >= 0;
  const sign = value > 0 ? "+" : "";
  return (
    <div className="rounded-lg bg-surface-sunken px-3 py-2">
      <p className="text-caption text-fg-tertiary">{label}</p>
      <p
        className={clsx(
          "text-ui font-semibold",
          positive ? "text-ok-text" : "text-warn-text",
        )}
      >
        {`${sign}${Number(value.toFixed(1))}${unit}`}
      </p>
    </div>
  );
}

function StageReportCard({ report }: { report: ProgressReport }) {
  const isStage4w =
    report.period_kind === "stage_4w" ||
    report.comparison.label === "month_ago_vs_now";
  const comparisonTitle = isStage4w ? "一个月前的你 vs 现在" : "上周 vs 本周";

  return (
    <article
      className="space-y-3 rounded-xl border border-line-subtle bg-surface-card p-4 shadow-1"
      data-report-kind={report.period_kind}
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex flex-wrap items-center gap-2">
          <TrendingUp className="h-4 w-4 text-accent-strong" aria-hidden="true" />
          <h3 className="text-ui font-semibold text-fg-primary">
            {isStage4w ? "四周阶段成长报告" : "每周学习周报"}
          </h3>
          <span className="rounded-full bg-accent-soft px-2.5 py-0.5 text-caption font-semibold text-accent-strong">
            {comparisonTitle}
          </span>
        </div>
        <span className="text-caption text-fg-tertiary">
          {report.period_start} ~ {report.period_end}
        </span>
      </div>

      <div className="grid grid-cols-2 gap-2 sm:grid-cols-4">
        <DeltaPill
          label="正确率变化"
          value={report.comparison.accuracy_delta}
          unit="%"
        />
        <DeltaPill
          label="掌握度提升"
          value={report.comparison.mastery_delta}
          unit="%"
        />
        <DeltaPill
          label="完成课次变化"
          value={report.comparison.lessons_delta}
          unit=" 节"
        />
        <DeltaPill
          label="作答耗时变化"
          value={report.comparison.latency_delta_ms}
          unit=" ms"
          invertBetter
        />
      </div>
    </article>
  );
}

export function ParentPage({
  initialSession = null,
  initialOverview = null,
  initialChangeLog,
  initialPairing = null,
  onSaveSettings = patchParentSettings,
  onSendPraise = createParentPraise,
  onIssuePairing = issueParentPairingTicket,
  onRevokePairing = revokeParentSessions,
  className,
}: ParentPageProps) {
  const [session, setSession] = useState<SessionIdentity | null>(initialSession);
  const [overview, setOverview] = useState<ParentOverviewResponse | null>(initialOverview);
  const [changeLog, setChangeLog] = useState<SettingsChangeLogEntry[]>(
    initialChangeLog ?? [],
  );
  const [pairing, setPairing] = useState<ParentPairingStatus | null>(initialPairing);
  const [loading, setLoading] = useState(!initialOverview || !initialSession);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const [noticeMessage, setNoticeMessage] = useState<string | null>(null);

  const [intensity, setIntensity] = useState<SupervisionIntensity>(
    initialOverview?.settings.supervision_intensity ?? "standard",
  );
  const [rewardPledge, setRewardPledge] = useState(
    initialOverview?.settings.reward_pledge ?? "",
  );
  const [rest22Enabled, setRest22Enabled] = useState(
    initialOverview?.settings.rest_22_enabled ?? false,
  );
  const [eye40Enabled, setEye40Enabled] = useState(
    initialOverview?.settings.eye_40_enabled ?? true,
  );
  const [savingSettings, setSavingSettings] = useState(false);

  const [praiseText, setPraiseText] = useState("");
  const [praiseFrom, setPraiseFrom] = useState("家长");
  const [sendingPraise, setSendingPraise] = useState(false);

  const [pairingBusy, setPairingBusy] = useState(false);
  const [copiedPairUrl, setCopiedPairUrl] = useState(false);

  const isReadOnly =
    session?.role === "parent_ro" || Boolean(session?.read_only);

  const loadAll = useCallback(async () => {
    setLoading(true);
    setErrorMessage(null);
    try {
      const [me, ov, log] = await Promise.all([
        fetchSessionIdentity(),
        fetchParentOverview(),
        fetchParentChangeLog(50).catch(() => []),
      ]);
      setSession(me);
      setOverview(ov);
      setChangeLog(log);
      setIntensity(ov.settings.supervision_intensity);
      setRewardPledge(ov.settings.reward_pledge);
      setRest22Enabled(ov.settings.rest_22_enabled);
      setEye40Enabled(ov.settings.eye_40_enabled);

      if (me.role !== "parent_ro" && !me.read_only) {
        const pairStatus = await fetchParentPairingStatus().catch(() => null);
        if (pairStatus) setPairing(pairStatus);
      }
    } catch (err) {
      const msg = publicMessage(err);
      setErrorMessage(
        err instanceof ApiError && msg
          ? msg
          : "暂时无法读取家长总览数据，请稍后重试。",
      );
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    if (initialSession && initialOverview) return;
    let cancelled = false;
    void Promise.all([
      fetchSessionIdentity(),
      fetchParentOverview(),
      fetchParentChangeLog(50).catch(() => []),
    ])
      .then(async ([me, ov, log]) => {
        if (cancelled) return;
        setSession(me);
        setOverview(ov);
        setChangeLog(log);
        setIntensity(ov.settings.supervision_intensity);
        setRewardPledge(ov.settings.reward_pledge);
        setRest22Enabled(ov.settings.rest_22_enabled);
        setEye40Enabled(ov.settings.eye_40_enabled);
        setErrorMessage(null);
        if (me.role !== "parent_ro" && !me.read_only) {
          const pairStatus = await fetchParentPairingStatus().catch(() => null);
          if (!cancelled && pairStatus) setPairing(pairStatus);
        }
      })
      .catch((err) => {
        if (cancelled) return;
        const msg = publicMessage(err);
        setErrorMessage(
          err instanceof ApiError && msg
            ? msg
            : "暂时无法读取家长总览数据，请稍后重试。",
        );
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [initialOverview, initialSession]);

  const handleSaveSettings = async (e: React.FormEvent) => {
    e.preventDefault();
    if (isReadOnly) return;
    setSavingSettings(true);
    setErrorMessage(null);
    setNoticeMessage(null);
    try {
      const updated = await onSaveSettings({
        supervision_intensity: intensity,
        reward_pledge: rewardPledge.trim(),
        rest_22_enabled: rest22Enabled,
        eye_40_enabled: eye40Enabled,
      });
      setOverview((prev) =>
        prev
          ? {
              ...prev,
              settings: updated,
              gentle_reminders: {
                ...prev.gentle_reminders,
                rest_22_enabled: updated.rest_22_enabled,
                eye_40_enabled: updated.eye_40_enabled,
                hard_lock: false,
              },
            }
          : prev,
      );
      setNoticeMessage("陪伴设置已保存并写入透明变更记录。");
    } catch (err) {
      setErrorMessage(publicMessage(err) ?? `保存失败（${errorCodeOf(err) ?? "unknown"}）`);
    } finally {
      setSavingSettings(false);
    }
  };

  const handleSendPraise = async (e: React.FormEvent) => {
    e.preventDefault();
    const trimmed = praiseText.trim();
    if (isReadOnly || !trimmed) return;
    setSendingPraise(true);
    setErrorMessage(null);
    setNoticeMessage(null);
    try {
      const res = await onSendPraise({
        message: trimmed,
        from_label: praiseFrom.trim() || "家长",
      });
      setOverview((prev) =>
        prev
          ? {
              ...prev,
              settings: {
                ...prev.settings,
                pending_praise: res.pending_praise,
              },
            }
          : prev,
      );
      setPraiseText("");
      setNoticeMessage("鼓励留言已入队，下节课开场将由老师转达给孩子。");
    } catch (err) {
      setErrorMessage(publicMessage(err) ?? "发送鼓励失败，请稍后重试。");
    } finally {
      setSendingPraise(false);
    }
  };

  const handleIssuePairing = async () => {
    if (isReadOnly) return;
    setPairingBusy(true);
    setErrorMessage(null);
    try {
      const status = await onIssuePairing();
      setPairing(status);
      setNoticeMessage("已生成新的家长只读配对码。");
    } catch (err) {
      setErrorMessage(publicMessage(err) ?? "生成配对码失败，请稍后重试。");
    } finally {
      setPairingBusy(false);
    }
  };

  const handleRevokePairing = async () => {
    if (isReadOnly) return;
    setPairingBusy(true);
    setErrorMessage(null);
    try {
      const res = await onRevokePairing();
      setPairing((prev) =>
        prev
          ? {
              ...prev,
              active_ticket: false,
              pair_url: null,
              pair_pin: null,
              qr_modules: [],
              active_parent_sessions: 0,
            }
          : prev,
      );
      setNoticeMessage(`已注销 ${res.revoked} 台家长只读设备会话。`);
    } catch (err) {
      setErrorMessage(publicMessage(err) ?? "注销家长设备失败，请稍后重试。");
    } finally {
      setPairingBusy(false);
    }
  };

  const handleCopyPairUrl = async () => {
    if (!pairing?.pair_url) return;
    try {
      if (navigator.clipboard && typeof navigator.clipboard.writeText === "function") {
        await navigator.clipboard.writeText(pairing.pair_url);
      }
      setCopiedPairUrl(true);
      window.setTimeout(() => setCopiedPairUrl(false), 2000);
    } catch {
      setCopiedPairUrl(false);
    }
  };

  if (loading && !overview) {
    return (
      <section className={clsx("mx-auto max-w-5xl p-4 sm:p-6", className)}>
        <div className="rounded-xl border border-line-subtle bg-surface-card p-6 text-ui text-fg-secondary shadow-1">
          正在加载家长看板与学习周报…
        </div>
      </section>
    );
  }

  return (
    <section
      className={clsx("mx-auto max-w-5xl space-y-6 overflow-x-clip p-4 sm:p-6", className)}
      data-parent-dashboard="true"
      data-parent-role={session?.role ?? "owner"}
      data-parent-readonly={isReadOnly ? "true" : "false"}
    >
      {/* Header */}
      <header className="flex flex-wrap items-start justify-between gap-3 rounded-xl border border-line-subtle bg-surface-card p-5 shadow-1">
        <div className="space-y-1">
          <div className="flex flex-wrap items-center gap-2">
            <h1 className="text-title font-bold text-fg-primary">家长陪伴看板</h1>
            {isReadOnly ? (
              <span
                className="inline-flex items-center gap-1 rounded-full bg-surface-sunken px-3 py-0.5 text-caption font-semibold text-fg-secondary"
                data-readonly-badge="true"
              >
                <Eye className="h-3.5 w-3.5" aria-hidden="true" />
                手机只读视图 · 仅查看报告
              </span>
            ) : (
              <span className="inline-flex items-center gap-1 rounded-full bg-accent-soft px-3 py-0.5 text-caption font-semibold text-accent-strong">
                <Shield className="h-3.5 w-3.5" aria-hidden="true" />
                本机完整权限 · 透明可查
              </span>
            )}
          </div>
          <p className="text-ui text-fg-secondary">
            清晰呈现每次晚间反馈、四周成长曲线与专注节律，所有提醒均温柔呈现、绝不硬锁学习。
          </p>
        </div>
        <Button
          type="button"
          variant="secondary"
          size="sm"
          leftIcon={<RefreshCw className="h-3.5 w-3.5" aria-hidden="true" />}
          onClick={() => void loadAll()}
        >
          刷新数据
        </Button>
      </header>

      {errorMessage ? (
        <div
          role="alert"
          className="rounded-lg border border-danger bg-danger-soft px-4 py-3 text-ui text-danger-text"
        >
          {errorMessage}
        </div>
      ) : null}

      {noticeMessage ? (
        <div
          role="status"
          className="rounded-lg border border-ok bg-ok-soft px-4 py-3 text-ui text-ok-text"
        >
          {noticeMessage}
        </div>
      ) : null}

      {/* 7-day summary strip (visible to both owner & parent_ro) */}
      {overview ? (
        <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
          <div className="rounded-xl border border-line-subtle bg-surface-card p-4 shadow-1">
            <div className="flex items-center gap-1.5 text-caption text-fg-tertiary">
              <Award className="h-3.5 w-3.5 text-accent-strong" aria-hidden="true" />
              本周打卡目标
            </div>
            <p className="mt-1 text-title font-bold text-fg-primary">
              {overview.rewards_summary.weekly_days_completed} /{" "}
              {overview.rewards_summary.weekly_goal_days} 天
            </p>
            <p className="mt-0.5 text-caption text-fg-secondary">
              {overview.rewards_summary.weekly_goal_reached
                ? "本周目标已达成"
                : "稳步推进中"}
            </p>
          </div>

          <div className="rounded-xl border border-line-subtle bg-surface-card p-4 shadow-1">
            <div className="flex items-center gap-1.5 text-caption text-fg-tertiary">
              <Flame className="h-3.5 w-3.5 text-warn-text" aria-hidden="true" />
              连续学习节律
            </div>
            <p className="mt-1 text-title font-bold text-fg-primary">
              {overview.rewards_summary.daily_streak} 天
            </p>
            <p className="mt-0.5 text-caption text-fg-secondary">
              连胜保护卡 {overview.rewards_summary.freeze_cards} 张
            </p>
          </div>

          <div className="rounded-xl border border-line-subtle bg-surface-card p-4 shadow-1">
            <div className="flex items-center gap-1.5 text-caption text-fg-tertiary">
              <Clock className="h-3.5 w-3.5 text-accent-strong" aria-hidden="true" />
              近 7 天专注记录
            </div>
            <p className="mt-1 text-title font-bold text-fg-primary">
              {overview.focus_summary_7d.lessons_tracked} 节课
            </p>
            <p className="mt-0.5 text-caption text-fg-secondary">
              离开 {overview.focus_summary_7d.away_count} 次 · 微检{" "}
              {overview.focus_summary_7d.micro_checks_count} 次
            </p>
          </div>

          <div className="rounded-xl border border-line-subtle bg-surface-card p-4 shadow-1">
            <div className="flex items-center gap-1.5 text-caption text-fg-tertiary">
              <Check className="h-3.5 w-3.5 text-ok-text" aria-hidden="true" />
              作业完成情况
            </div>
            <p className="mt-1 text-title font-bold text-fg-primary">
              {overview.homework_summary.completed + overview.homework_summary.checked} 项
            </p>
            <p className="mt-0.5 text-caption text-fg-secondary">
              待完成{" "}
              {overview.homework_summary.assigned + overview.homework_summary.in_progress} 项
            </p>
          </div>
        </div>
      ) : null}

      {/* Owner-only Pairing + Settings + Praise controls (omitted entirely for parent_ro) */}
      {!isReadOnly && overview ? (
        <div className="grid gap-6 lg:grid-cols-2" data-owner-controls="true">
          {/* Desktop-to-Phone Read-Only Parent Pairing */}
          <section className="space-y-4 rounded-xl border border-line-subtle bg-surface-card p-5 shadow-1">
            <div className="flex items-center justify-between gap-2">
              <div className="flex items-center gap-2">
                <Smartphone className="h-5 w-5 text-accent-strong" aria-hidden="true" />
                <h2 className="text-ui font-semibold text-fg-primary">
                  手机家长只读配对
                </h2>
              </div>
              <span className="text-caption text-fg-tertiary">
                已连设备：{pairing?.active_parent_sessions ?? 0} 台
              </span>
            </div>

            <p className="text-caption leading-relaxed text-fg-secondary">
              用手机扫码或打开局域网链接，即可获得家长只读视图（仅查看报告、反馈卡与变更记录，无法改动学习设置）。
            </p>

            {pairing?.active_ticket && pairing.pair_url ? (
              <div className="flex flex-col items-start gap-4 sm:flex-row sm:items-center">
                <QrMatrixSvg modules={pairing.qr_modules} />
                <div className="min-w-0 flex-1 space-y-2">
                  {pairing.pair_pin ? (
                    <div>
                      <span className="text-caption text-fg-tertiary">6 位配对码</span>
                      <p className="font-mono text-title font-bold tracking-widest text-fg-primary">
                        {pairing.pair_pin}
                      </p>
                    </div>
                  ) : null}
                  <p className="break-all rounded-lg bg-surface-sunken px-2.5 py-1.5 font-mono text-caption text-fg-secondary">
                    {pairing.pair_url}
                  </p>
                  <div className="flex flex-wrap gap-2">
                    <Button
                      type="button"
                      size="sm"
                      variant="secondary"
                      leftIcon={<Copy className="h-3.5 w-3.5" aria-hidden="true" />}
                      onClick={() => void handleCopyPairUrl()}
                    >
                      {copiedPairUrl ? "已复制链接" : "复制链接"}
                    </Button>
                    <Button
                      type="button"
                      size="sm"
                      variant="secondary"
                      disabled={pairingBusy}
                      onClick={() => void handleIssuePairing()}
                    >
                      刷新配对码
                    </Button>
                  </div>
                </div>
              </div>
            ) : (
              <div className="rounded-lg border border-dashed border-line-subtle bg-surface-sunken p-4 text-caption text-fg-secondary">
                当前尚未开启临时配对码，点击下方按钮即可即时生成。
              </div>
            )}

            <div className="flex flex-wrap items-center gap-2 pt-1">
              <Button
                type="button"
                size="sm"
                disabled={pairingBusy}
                onClick={() => void handleIssuePairing()}
                data-issue-pairing-btn="true"
              >
                生成家长只读配对码
              </Button>
              <Button
                type="button"
                size="sm"
                variant="ghost"
                disabled={pairingBusy}
                onClick={() => void handleRevokePairing()}
                data-revoke-pairing-btn="true"
              >
                注销所有家长设备
              </Button>
            </div>
          </section>

          {/* Praise Sender ("给孩子点个赞") */}
          <section className="space-y-4 rounded-xl border border-line-subtle bg-surface-card p-5 shadow-1">
            <div className="flex items-center gap-2">
              <Heart className="h-5 w-5 text-accent-strong" aria-hidden="true" />
              <h2 className="text-ui font-semibold text-fg-primary">
                给孩子点个赞
              </h2>
            </div>
            <p className="text-caption text-fg-secondary">
              留下一句鼓励的话，下次开课时专属老师会温柔念给孩子听。
            </p>

            <div className="flex flex-wrap gap-1.5">
              {PRAISE_PRESETS.map((preset) => (
                <button
                  key={preset}
                  type="button"
                  onClick={() => setPraiseText(preset)}
                  className="rounded-full border border-line-subtle bg-surface-page px-2.5 py-1 text-caption text-fg-secondary transition-colors duration-fast hover:border-accent hover:text-accent-strong"
                >
                  {preset}
                </button>
              ))}
            </div>

            <form onSubmit={(e) => void handleSendPraise(e)} className="space-y-3">
              <div className="grid gap-2 sm:grid-cols-3">
                <input
                  type="text"
                  value={praiseFrom}
                  onChange={(e) => setPraiseFrom(e.target.value)}
                  placeholder="称呼（如：妈妈）"
                  maxLength={40}
                  aria-label="留言称呼"
                  className="rounded-lg border border-line-control bg-surface-page px-3 py-2 text-ui text-fg-primary"
                />
                <input
                  type="text"
                  value={praiseText}
                  onChange={(e) => setPraiseText(e.target.value)}
                  placeholder="写一句想对孩子说的鼓励…"
                  maxLength={200}
                  aria-label="鼓励留言内容"
                  className="rounded-lg border border-line-control bg-surface-page px-3 py-2 text-ui text-fg-primary sm:col-span-2"
                />
              </div>
              <Button
                type="submit"
                size="sm"
                leftIcon={<Send className="h-3.5 w-3.5" aria-hidden="true" />}
                disabled={sendingPraise || !praiseText.trim()}
                data-send-praise-btn="true"
              >
                {sendingPraise ? "发送中…" : "发送鼓励"}
              </Button>
            </form>

            {overview.settings.pending_praise.length > 0 ? (
              <div className="space-y-1.5 border-t border-line-subtle pt-3">
                <p className="text-caption font-semibold text-fg-tertiary">
                  待下节课转达（{overview.settings.pending_praise.length} 条）
                </p>
                <ul className="space-y-1.5">
                  {overview.settings.pending_praise.map((item) => (
                    <li
                      key={item.id}
                      className="rounded-lg bg-surface-sunken px-3 py-2 text-caption text-fg-primary"
                    >
                      <span className="font-semibold text-accent-strong">
                        {item.from_label}：
                      </span>
                      {item.message}
                    </li>
                  ))}
                </ul>
              </div>
            ) : null}
          </section>

          {/* Supervision Intensity + Reward Pledge + Gentle Reminders */}
          <form
            onSubmit={(e) => void handleSaveSettings(e)}
            className="space-y-5 rounded-xl border border-line-subtle bg-surface-card p-5 shadow-1 lg:col-span-2"
            data-parent-settings-form="true"
          >
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h2 className="text-ui font-semibold text-fg-primary">
                陪伴强度、家庭约定与温和提醒
              </h2>
              <span className="text-caption text-fg-tertiary">
                仅温和提醒 · 永不强制锁屏
              </span>
            </div>

            <div className="grid gap-3 sm:grid-cols-3">
              {INTENSITY_OPTIONS.map((opt) => {
                const selected = intensity === opt.id;
                return (
                  <button
                    key={opt.id}
                    type="button"
                    onClick={() => setIntensity(opt.id)}
                    aria-pressed={selected}
                    data-intensity-option={opt.id}
                    className={clsx(
                      "rounded-lg border p-3 text-left transition-colors duration-fast",
                      selected
                        ? "border-accent bg-accent-soft text-accent-strong"
                        : "border-line-subtle bg-surface-page text-fg-primary hover:border-accent",
                    )}
                  >
                    <p className="text-ui font-semibold">{opt.title}</p>
                    <p className="mt-1 text-caption text-fg-secondary">{opt.desc}</p>
                  </button>
                );
              })}
            </div>

            <div className="space-y-1.5">
              <label
                htmlFor="parent-reward-pledge"
                className="block text-caption font-semibold text-fg-secondary"
              >
                达成每周目标后的家庭奖励约定（可选）
              </label>
              <input
                id="parent-reward-pledge"
                type="text"
                value={rewardPledge}
                onChange={(e) => setRewardPledge(e.target.value)}
                maxLength={500}
                placeholder="例如：本周打卡满 5 天，周末一起去公园骑车或看一场电影"
                className="w-full rounded-lg border border-line-control bg-surface-page px-3.5 py-2.5 text-ui text-fg-primary"
              />
            </div>

            <div className="grid gap-3 sm:grid-cols-2">
              <label className="flex cursor-pointer items-start gap-3 rounded-lg border border-line-subtle bg-surface-page p-3">
                <input
                  type="checkbox"
                  checked={rest22Enabled}
                  onChange={(e) => setRest22Enabled(e.target.checked)}
                  className="mt-0.5 h-4 w-4 accent-accent"
                />
                <span>
                  <span className="block text-ui font-semibold text-fg-primary">
                    22:00 晚间休息温和提醒
                  </span>
                  <span className="block text-caption text-fg-secondary">
                    到点弹出轻声晚安提示，不会强制关闭或锁屏。
                  </span>
                </span>
              </label>

              <label className="flex cursor-pointer items-start gap-3 rounded-lg border border-line-subtle bg-surface-page p-3">
                <input
                  type="checkbox"
                  checked={eye40Enabled}
                  onChange={(e) => setEye40Enabled(e.target.checked)}
                  className="mt-0.5 h-4 w-4 accent-accent"
                />
                <span>
                  <span className="block text-ui font-semibold text-fg-primary">
                    连续学习 40 分钟护眼伸展提醒
                  </span>
                  <span className="block text-caption text-fg-secondary">
                    温和提醒眺望远处与放松肩颈，随时可继续学习。
                  </span>
                </span>
              </label>
            </div>

            <div className="flex justify-end">
              <Button type="submit" disabled={savingSettings} data-save-settings-btn="true">
                {savingSettings ? "保存中…" : "保存陪伴设置"}
              </Button>
            </div>
          </form>
        </div>
      ) : null}

      {/* Read-only reminder & pledge summary when in parent_ro mode */}
      {isReadOnly && overview ? (
        <section className="space-y-3 rounded-xl border border-line-subtle bg-surface-card p-5 shadow-1">
          <h2 className="text-ui font-semibold text-fg-primary">当前陪伴约定</h2>
          <div className="flex flex-wrap gap-2 text-caption">
            <span className="rounded-full bg-surface-sunken px-3 py-1 text-fg-secondary">
              提醒强度：
              {INTENSITY_OPTIONS.find((o) => o.id === overview.settings.supervision_intensity)
                ?.title ?? overview.settings.supervision_intensity}
            </span>
            <span className="rounded-full bg-surface-sunken px-3 py-1 text-fg-secondary">
              22:00 晚间提醒：{overview.gentle_reminders.rest_22_enabled ? "已开启" : "未开启"}
            </span>
            <span className="rounded-full bg-surface-sunken px-3 py-1 text-fg-secondary">
              40 分钟护眼提醒：{overview.gentle_reminders.eye_40_enabled ? "已开启" : "未开启"}
            </span>
          </div>
          {overview.settings.reward_pledge ? (
            <p className="rounded-lg bg-accent-soft px-3.5 py-2.5 text-ui text-accent-strong">
              家庭约定：{overview.settings.reward_pledge}
            </p>
          ) : null}
        </section>
      ) : null}

      {/* Evening Lesson Feedback Cards */}
      <section className="space-y-3" aria-label="晚间学习反馈卡">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h2 className="text-ui font-semibold text-fg-primary">晚间学习反馈卡</h2>
          <span className="text-caption text-fg-tertiary">
            支持一键导出图片或复制微信文字版
          </span>
        </div>
        {overview && overview.recent_feedback_cards.length > 0 ? (
          <div className="grid gap-4 md:grid-cols-2">
            {overview.recent_feedback_cards.map((card) => (
              <FeedbackPosterCard key={card.id} card={card} />
            ))}
          </div>
        ) : (
          <div className="rounded-xl border border-dashed border-line-subtle bg-surface-card p-6 text-center text-ui text-fg-secondary">
            完成一节课后，这里会自动生成结构化的晚间反馈卡。
          </div>
        )}
      </section>

      {/* Weekly & 4-Week Stage Reports */}
      <section className="space-y-3" aria-label="周报与四周阶段报告">
        <h2 className="text-ui font-semibold text-fg-primary">
          学习周报与四周阶段成长报告
        </h2>
        {overview && overview.recent_reports.length > 0 ? (
          <div className="space-y-3">
            {overview.recent_reports.map((report) => (
              <StageReportCard key={report.id} report={report} />
            ))}
          </div>
        ) : (
          <div className="rounded-xl border border-dashed border-line-subtle bg-surface-card p-6 text-center text-ui text-fg-secondary">
            积累一周学习记录后，将展示前后对比的成长报告。
          </div>
        )}
      </section>

      {/* Transparent Settings Change Log */}
      <section className="space-y-3 rounded-xl border border-line-subtle bg-surface-card p-5 shadow-1">
        <div className="flex items-center justify-between gap-2">
          <h2 className="text-ui font-semibold text-fg-primary">透明设置变更记录</h2>
          <span className="text-caption text-fg-tertiary">
            共 {changeLog.length} 条记录
          </span>
        </div>
        {changeLog.length > 0 ? (
          <ul className="divide-y divide-line-subtle" data-change-log-list="true">
            {changeLog.map((entry) => (
              <li
                key={entry.id}
                className="flex flex-wrap items-center justify-between gap-2 py-2.5 text-caption"
              >
                <div className="space-y-0.5">
                  <span className="font-semibold text-fg-primary">
                    {SETTING_KEY_LABELS[entry.setting_key] ?? entry.setting_key}
                  </span>
                  <span className="ml-2 text-fg-secondary">
                    {entry.old_value ?? "初始"} → {entry.new_value ?? "已更新"}
                  </span>
                </div>
                <div className="flex items-center gap-2 text-fg-tertiary">
                  <span>操作角色：{entry.actor_role}</span>
                  <span>{entry.created_at.slice(0, 16).replace("T", " ")}</span>
                </div>
              </li>
            ))}
          </ul>
        ) : (
          <p className="text-caption text-fg-secondary">
            暂无设置修改记录；所有陪伴设置调整均会透明留痕。
          </p>
        )}
      </section>
    </section>
  );
}
