import { useState } from "react";
import { useMutation, useQuery } from "@tanstack/react-query";
import {
  Badge,
  Button,
  Card,
  ChoiceCardGroup,
  Field,
  Play,
  RefreshCw,
  SegmentedControl,
  Shield,
  SkipForward,
  Square,
  TextInput,
  Users,
} from "../../ui";
import t from "../../locales/zh-CN.json";
import {
  advanceLanRoom,
  closeLanRoom,
  competeKeys,
  createLanRoom,
  getLanRoomState,
  joinLanRoomAsGuest,
  startLanRoom,
  submitLanRoomAnswer,
  type LanAnswerResult,
  type LanJoinResponse,
  type LanRoomClosed,
  type LanRoomCreated,
  type LanRoomState,
} from "./api";
import { formatDurationMs, normalizePromptOptions, parseLanQrUri } from "./compete-helpers";
import { QrSvgGraphic } from "./qr-svg-graphic";

const copy = t.compete.lanRoom;

export interface LanRoomPanelProps {
  courseId: string;
  initialMode?: "host" | "guest";
  initialRoomId?: string;
  initialJoinCode?: string;
}

export function LanRoomPanel({
  courseId,
  initialMode = "host",
  initialRoomId = "",
  initialJoinCode = "",
}: LanRoomPanelProps) {
  const [roleTab, setRoleTab] = useState<"host" | "guest">(initialMode);

  // Host state
  const [roomTitle, setRoomTitle] = useState("");
  const [maxItems, setMaxItems] = useState("6");
  const [hostedRoom, setHostedRoom] = useState<LanRoomCreated | null>(null);
  const [hostClosedInfo, setHostClosedInfo] = useState<LanRoomClosed | null>(null);

  // Guest state (strictly scoped to `guest:<room>` token — NO owner cookies!)
  const [guestRoomId, setGuestRoomId] = useState(initialRoomId);
  const [guestJoinCode, setGuestJoinCode] = useState(initialJoinCode);
  const [guestNickname, setGuestNickname] = useState("");
  const [guestSession, setGuestSession] = useState<LanJoinResponse | null>(null);
  const [answerDraft, setAnswerDraft] = useState<string>("");
  const [lastAnswer, setLastAnswer] = useState<LanAnswerResult | null>(null);
  const [guestRoomClosedNotice, setGuestRoomClosedNotice] = useState(false);

  const activeRoomId = roleTab === "host" ? hostedRoom?.room_id ?? "" : guestSession?.room_id ?? "";
  const activeGuestToken = roleTab === "guest" ? guestSession?.guest_token ?? null : null;

  const stateQuery = useQuery({
    queryKey: competeKeys.roomState(activeRoomId),
    queryFn: async () => {
      try {
        return await getLanRoomState(activeRoomId, { asGuestToken: activeGuestToken });
      } catch (err) {
        if (roleTab === "guest") {
          setGuestSession(null);
          setGuestRoomClosedNotice(true);
        }
        throw err;
      }
    },
    enabled: Boolean(activeRoomId),
    refetchInterval: activeRoomId ? 3000 : false,
    retry: false,
  });

  const liveState: LanRoomState | null =
    stateQuery.data ??
    (roleTab === "host" ? hostedRoom?.state ?? null : guestSession?.state ?? null);

  const createMutation = useMutation({
    mutationFn: () =>
      createLanRoom({
        space_id: courseId,
        title: roomTitle.trim() || copy.title,
        max_items: Math.max(1, Math.min(30, Number(maxItems) || 6)),
      }),
    onSuccess: (created) => {
      setHostedRoom(created);
      setHostClosedInfo(null);
    },
  });

  const startMutation = useMutation({
    mutationFn: () => startLanRoom(hostedRoom!.room_id),
    onSuccess: () => void stateQuery.refetch(),
  });

  const nextMutation = useMutation({
    mutationFn: () => advanceLanRoom(hostedRoom!.room_id),
    onSuccess: () => void stateQuery.refetch(),
  });

  const closeMutation = useMutation({
    mutationFn: () => closeLanRoom(hostedRoom!.room_id),
    onSuccess: (closed) => {
      setHostClosedInfo(closed);
      setHostedRoom(null);
      setGuestSession(null);
    },
  });

  const joinMutation = useMutation({
    mutationFn: () => {
      const parsed = parseLanQrUri(guestRoomId);
      const targetRoom = parsed ? parsed.roomId : guestRoomId.trim();
      const targetCode = parsed ? parsed.joinCode : guestJoinCode.trim();
      return joinLanRoomAsGuest(targetRoom, {
        join_code: targetCode || undefined,
        nickname: guestNickname.trim(),
      });
    },
    onSuccess: (joined) => {
      setGuestRoomClosedNotice(false);
      setGuestSession(joined);
      setLastAnswer(null);
      setAnswerDraft("");
    },
  });

  const answerMutation = useMutation({
    mutationFn: (dontKnow: boolean) => {
      const current = liveState?.current_item;
      if (!current || !activeRoomId) throw new Error("room_not_active");
      return submitLanRoomAnswer(
        activeRoomId,
        {
          item_id: current.item_id,
          answer: dontKnow ? null : answerDraft,
          dont_know: dontKnow,
          nickname: guestSession?.nickname ?? "",
        },
        { asGuestToken: activeGuestToken },
      );
    },
    onSuccess: (res) => {
      setLastAnswer(res);
      setAnswerDraft("");
      void stateQuery.refetch();
    },
  });

  const promptOptions = normalizePromptOptions(liveState?.current_item?.options);

  return (
    <div className="grid gap-4" data-testid="lan-room-panel">
      <Card padding="md" className="grid gap-4">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div className="grid gap-1">
            <h2 className="text-title font-semibold text-fg-primary">{copy.title}</h2>
            <p className="text-ui text-fg-secondary">{copy.subtitle}</p>
          </div>
          <SegmentedControl
            value={roleTab}
            onValueChange={setRoleTab}
            aria-label={copy.title}
            options={[
              { value: "host", label: copy.hostTab },
              { value: "guest", label: copy.guestTab },
            ]}
          />
        </div>

        <p className="inline-flex items-center gap-2 rounded-md border border-line-subtle bg-surface-page px-3 py-2 text-caption text-fg-secondary">
          <Shield size={14} aria-hidden="true" />
          <span>{copy.guestAuthNote}</span>
        </p>

        {roleTab === "host" ? (
          <div className="grid gap-4" data-testid="lan-room-host-view">
            {hostClosedInfo ? (
              <div
                role="status"
                data-room-closed="true"
                className="rounded-md border border-ok bg-ok-soft/40 px-3.5 py-2.5 text-ui text-ok-text"
              >
                {copy.closedNotice} ({hostClosedInfo.purged_participants} / {hostClosedInfo.revoked_tokens})
              </div>
            ) : null}

            {!hostedRoom ? (
              <div className="grid gap-3 sm:grid-cols-[1fr_8rem_auto] sm:items-end">
                <Field label={copy.title}>
                  <TextInput
                    value={roomTitle}
                    onChange={(event) => setRoomTitle(event.target.value)}
                    placeholder={copy.title}
                    maxLength={60}
                  />
                </Field>
                <Field label={t.compete.common.selectItems}>
                  <TextInput
                    type="number"
                    min={1}
                    max={30}
                    value={maxItems}
                    onChange={(event) => setMaxItems(event.target.value)}
                  />
                </Field>
                <Button
                  variant="primary"
                  pending={createMutation.isPending}
                  onClick={() => createMutation.mutate()}
                >
                  <span>{copy.createBtn}</span>
                </Button>
              </div>
            ) : (
              <div className="grid gap-4 rounded-lg border border-line-default bg-surface-page p-4">
                <div className="flex flex-wrap items-start justify-between gap-4">
                  <div className="grid gap-2">
                    <div className="flex flex-wrap items-center gap-2">
                      <Badge tone="accent">{hostedRoom.room_id}</Badge>
                      <Badge tone="info">
                        {copy.joinCodeLabel}: {hostedRoom.join_code}
                      </Badge>
                      <Badge tone="neutral" icon={<Users size={12} aria-hidden="true" />}>
                        {liveState?.participant_count ?? 0}
                      </Badge>
                    </div>
                    <code className="text-caption text-fg-secondary">{hostedRoom.qr_uri}</code>
                    <div className="flex flex-wrap items-center gap-2 pt-1">
                      {liveState?.status === "lobby" ? (
                        <Button
                          size="sm"
                          variant="primary"
                          pending={startMutation.isPending}
                          onClick={() => startMutation.mutate()}
                        >
                          <Play size={14} aria-hidden="true" />
                          <span>{t.compete.ghostRace.start}</span>
                        </Button>
                      ) : null}
                      {liveState?.status === "active" ? (
                        <Button
                          size="sm"
                          variant="primary"
                          pending={nextMutation.isPending}
                          onClick={() => nextMutation.mutate()}
                        >
                          <SkipForward size={14} aria-hidden="true" />
                          <span>{copy.questionTitle.replace("{index}", String((liveState.current_index ?? 0) + 2))}</span>
                        </Button>
                      ) : null}
                      <Button
                        size="sm"
                        variant="secondary"
                        onClick={() => void stateQuery.refetch()}
                        aria-label={t.compete.common.refresh}
                      >
                        <RefreshCw size={14} aria-hidden="true" />
                      </Button>
                      <Button
                        size="sm"
                        variant="danger"
                        pending={closeMutation.isPending}
                        onClick={() => closeMutation.mutate()}
                      >
                        <Square size={14} aria-hidden="true" />
                        <span>{copy.closeBtn}</span>
                      </Button>
                    </div>
                  </div>
                  <QrSvgGraphic
                    modules={hostedRoom.qr_modules}
                    svg={hostedRoom.qr_svg}
                    label={copy.joinCodeLabel}
                    className="cs-qr-frame"
                    data-testid="lan-room-qr"
                  />
                </div>
              </div>
            )}

            {createMutation.isError ? (
              <p role="alert" className="text-ui text-danger-text">
                {t.compete.common.error}
              </p>
            ) : null}
          </div>
        ) : (
          <div className="grid gap-4" data-testid="lan-room-guest-view" data-session-role="guest">
            {guestRoomClosedNotice ? (
              <div role="status" className="rounded-md border border-warn bg-warn-soft/50 px-3.5 py-2.5 text-ui text-warn-text">
                {copy.closedNotice}
              </div>
            ) : null}

            {!guestSession ? (
              <div className="grid gap-3 sm:grid-cols-3">
                <Field label={copy.roomCodePlaceholder}>
                  <TextInput
                    value={guestRoomId}
                    onChange={(event) => setGuestRoomId(event.target.value)}
                    placeholder={copy.roomCodePlaceholder}
                  />
                </Field>
                <Field label={copy.joinCodeLabel}>
                  <TextInput
                    value={guestJoinCode}
                    onChange={(event) => setGuestJoinCode(event.target.value)}
                    placeholder={copy.tokenPlaceholder}
                  />
                </Field>
                <Field label={copy.nicknameLabel}>
                  <TextInput
                    value={guestNickname}
                    onChange={(event) => setGuestNickname(event.target.value)}
                    placeholder={copy.nicknamePlaceholder}
                    maxLength={32}
                  />
                </Field>
                <div className="sm:col-span-3">
                  <Button
                    variant="primary"
                    pending={joinMutation.isPending}
                    disabled={!guestRoomId.trim()}
                    onClick={() => joinMutation.mutate()}
                  >
                    <span>{copy.joinBtn}</span>
                  </Button>
                </div>
              </div>
            ) : (
              <div className="flex flex-wrap items-center justify-between gap-2 rounded-md border border-line-subtle bg-surface-page px-3.5 py-2.5">
                <div className="flex flex-wrap items-center gap-2">
                  <Badge tone="accent" data-guest-role={guestSession.role}>
                    {guestSession.role}
                  </Badge>
                  <strong className="text-ui font-medium text-fg-primary">
                    {guestSession.nickname}
                  </strong>
                </div>
                <Button size="sm" variant="secondary" onClick={() => void stateQuery.refetch()}>
                  <RefreshCw size={14} aria-hidden="true" />
                  <span>{t.compete.common.refresh}</span>
                </Button>
              </div>
            )}

            {joinMutation.isError ? (
              <p role="alert" className="text-ui text-danger-text">
                {t.compete.common.error}
              </p>
            ) : null}
          </div>
        )}

        {liveState ? (
          <div className="grid gap-4 border-t border-line-subtle pt-4 lg:grid-cols-[1.2fr_1fr]">
            <div className="grid content-start gap-3">
              {liveState.current_item ? (
                <div className="grid gap-3 rounded-lg border border-line-default bg-surface-page p-4">
                  <div className="flex items-center justify-between gap-2">
                    <Badge tone="accent">
                      {copy.questionTitle.replace("{index}", String(liveState.current_index + 1))} / {liveState.total_items}
                    </Badge>
                    <span className="text-caption text-fg-secondary">{liveState.status}</span>
                  </div>
                  <p className="text-body font-medium text-fg-primary">{liveState.current_item.stem}</p>
                  {promptOptions.length > 0 ? (
                    <ChoiceCardGroup
                      options={promptOptions.map((opt) => ({
                        key: opt.key,
                        text: opt.text,
                      }))}
                      value={answerDraft}
                      onChange={(val) => setAnswerDraft(Array.isArray(val) ? val[0] ?? "" : val)}
                      label={copy.submitAnswer}
                    />
                  ) : (
                    <TextInput
                      value={answerDraft}
                      onChange={(event) => setAnswerDraft(event.target.value)}
                      aria-label={copy.submitAnswer}
                    />
                  )}
                  <div className="flex flex-wrap items-center gap-2">
                    <Button
                      variant="primary"
                      pending={answerMutation.isPending}
                      disabled={!answerDraft.trim()}
                      onClick={() => answerMutation.mutate(false)}
                    >
                      <span>{copy.submitAnswer}</span>
                    </Button>
                  </div>
                  {lastAnswer && lastAnswer.item_id === liveState.current_item.item_id ? (
                    <Badge tone={lastAnswer.verdict === "correct" ? "ok" : "retry"}>
                      {t.compete.verdicts[lastAnswer.verdict as keyof typeof t.compete.verdicts] ?? ""} ({lastAnswer.correct_count}/{lastAnswer.answered_count})
                    </Badge>
                  ) : null}
                </div>
              ) : (
                <div className="rounded-lg border border-line-subtle bg-surface-page p-4 text-ui text-fg-secondary">
                  {copy.waitingRoom}
                </div>
              )}
            </div>

            <div
              className="grid content-start gap-3 rounded-lg border border-line-subtle bg-surface-page p-4"
              data-testid="lan-scoreboard"
              data-no-last-place="true"
            >
              <div className="flex items-center justify-between gap-2">
                <h3 className="text-ui font-semibold text-fg-primary">{copy.scoreboardTitle}</h3>
                <Badge tone="neutral">
                  {copy.participantsTitle}: {liveState.scoreboard.total_participants}
                </Badge>
              </div>
              <p className="text-caption text-fg-secondary">{t.compete.noLastPlaceNote}</p>

              {liveState.scoreboard.self_progress ? (
                <div className="rounded-md border border-accent/30 bg-accent-soft/50 px-3 py-2 text-caption font-medium text-fg-primary">
                  {copy.selfProgress
                    .replace("{done}", String(liveState.scoreboard.self_progress.answered_count))
                    .replace("{total}", String(liveState.total_items))
                    .replace("{correct}", String(liveState.scoreboard.self_progress.correct_count))}
                </div>
              ) : null}

              <ul className="grid gap-1.5">
                {liveState.scoreboard.entries.map((entry) => (
                  <li
                    key={entry.participant_id}
                    className="flex items-center justify-between gap-2 rounded-md border border-line-subtle bg-surface-card px-3 py-2 text-caption"
                  >
                    <span className="font-medium text-fg-primary">
                      #{entry.rank} · {entry.nickname}
                    </span>
                    <span className="font-mono text-fg-secondary">
                      {entry.correct_count}/{entry.answered_count} · {formatDurationMs(entry.total_ms)}
                    </span>
                  </li>
                ))}
              </ul>
            </div>
          </div>
        ) : null}
      </Card>
    </div>
  );
}
