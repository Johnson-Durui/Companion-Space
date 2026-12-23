import { useEffect, useMemo, useRef, useState, type DragEvent } from "react";
import { Link } from "react-router";
import clsx from "clsx";
import { ACTIVE_CLIP_SLOTS } from "@companion-space/avatar-engine/catalog";
import type { ClipSlot, InstantAction, TutorEmotion, TutorPose } from "@companion-space/avatar-engine/types";
import type { TutorVideoBoxHandle } from "@companion-space/avatar-engine/video-box";
import { tutorVideoCoordinator, type VideoPlaybackOwner } from "@companion-space/avatar-engine/video-coordinator";
import type { Character } from "../../app/api";
import {
  Award,
  Button,
  Check,
  Heart,
  Play,
  Plus,
  Sparkles,
} from "../../ui";
import t from "../../locales/zh-CN.json";
import { TeacherPreview } from "../characters/teacher-preview";
import { normalizeWordTimingStartMs } from "../characters/video-config";
import { silenceReason, useTutorSpeech } from "../voice/use-tutor-speech";

const copy = t.tutorsGallery;
const BUILTIN_RIG25D_IDS = new Set([
  "tutor-xuechuan",
  "tutor-luzhixing",
  "tutor-yuwanci",
  "tutor-jimingge",
]);

export type TutorTierFilter = "all" | "hd720" | "rig25d" | "sd576" | "puppet";

interface TutorAssetTierInfo {
  isPuppet: boolean;
  isHd720: boolean;
  hasRig25d: boolean;
  isSd576: boolean;
  isBuiltin: boolean;
  shortLabel: string;
  fullLabel: string;
}

function inspectTutorTier(character: Character): TutorAssetTierInfo {
  const video = character.video_avatar;
  const isBuiltin = character.pack_metadata?.source_kind === "builtin";
  // Without clips a tutor moves as a living portrait, or with the older layered rig.
  const usesPortrait = video?.preferred_tier === "puppet" && Boolean(video.puppet?.manifest_url?.includes("portrait.json"));
  const usesRig = video?.preferred_tier === "puppet" && Boolean(video.puppet?.manifest_url?.includes("rig25d"));
  const isPuppet = video?.preferred_tier === "puppet" && !usesRig && !usesPortrait;
  const clips = (video?.loop_pack?.clips ?? {}) as Record<string, string | undefined>;
  const clipUrls = Object.values(clips).filter((u): u is string => Boolean(u));
  const hasClips = !usesRig && !usesPortrait && clipUrls.length > 0;
  const canvasWidth = video?.loop_pack?.canvas?.width ?? 0;
  const isHd720 =
    !isPuppet &&
    hasClips &&
    (canvasWidth >= 700 || clipUrls.some((url) => url.toLowerCase().endsWith(".mp4")));
  const hasRig25d =
    !isPuppet &&
    (Boolean(video?.puppet?.manifest_url?.includes("rig25d")) ||
      (isBuiltin && isHd720 && BUILTIN_RIG25D_IDS.has(character.id)));
  const isSd576 = !isPuppet && hasClips && !isHd720;
  const labels = t.richUi;
  const [shortLabel, fullLabel] = usesPortrait
    ? [labels.tutorTierShortPortrait, labels.tutorTierFullPortrait]
    : isPuppet
    ? [labels.tutorTierShortPuppet, labels.tutorTierFullPuppet]
    : isHd720 && hasRig25d
      ? [labels.tutorTierShortHd25d, labels.tutorTierFullHd25d]
      : isHd720
        ? [labels.tutorTierShortHd, labels.tutorTierFullHd]
        : isSd576
          ? [labels.tutorTierShortSd, labels.tutorTierFullSd]
          : hasRig25d
            ? [labels.tutorTierRig25d, labels.tutorTierFullRig25d]
            : isBuiltin
              ? [labels.tutorTierShortStill, labels.tutorTierFullStill]
              : [labels.tutorTierShortCustom, labels.tutorTierFullCustom];
  return { isPuppet, isHd720, hasRig25d, isSd576, isBuiltin, shortLabel, fullLabel };
}

function prefersReducedMotion(): boolean {
  return (
    typeof window !== "undefined" &&
    typeof window.matchMedia === "function" &&
    window.matchMedia("(prefers-reduced-motion: reduce)").matches
  );
}

export interface TutorShowcaseProps {
  character: Character;
  isCurrent: boolean;
  choosing?: boolean;
  headingLevel?: "h1" | "h2";
  showEditLink?: boolean;
  /** Increment when user actively selects a tile to trigger choreographed intro */
  introSeq?: number;
  /** Optional greeting response shown right after user clicks "就选 {name}" */
  chosenGreeting?: string;
  /** Increment when user clicks "就选 {name}" so showcase speaks chosenGreeting in sync */
  chosenSpeakSeq?: number;
  onChoose: (character: Character) => void;
}

export function TutorShowcase({
  character,
  isCurrent,
  choosing = false,
  headingLevel = "h1",
  showEditLink = true,
  introSeq = 0,
  chosenGreeting = "",
  chosenSpeakSeq = 0,
  onChoose,
}: TutorShowcaseProps) {
  const videoRef = useRef<TutorVideoBoxHandle>(null);
  const speech = useTutorSpeech();
  const [pose, setPose] = useState<TutorPose>("idle_companion");
  const [emotion, setEmotion] = useState<TutorEmotion>("warm");
  const [gen, setGen] = useState(1);
  const genRef = useRef(1);
  const choreoRef = useRef(0);

  const [activeDemo, setActiveDemo] = useState<"speak" | "praise" | "comfort" | null>(null);

  const bumpGen = () => {
    genRef.current += 1;
    setGen(genRef.current);
    return genRef.current;
  };

  const telemetryCallbacks = {
    onLevel: (level: number) => videoRef.current?.pushSpeechLevel(level),
    onAudioTelemetry: (frame: Parameters<NonNullable<TutorVideoBoxHandle["pushAudioTelemetry"]>>[0]) =>
      videoRef.current?.pushAudioTelemetry?.(frame),
    onSpeechChunk: (chunk: Parameters<TutorVideoBoxHandle["pushSpeechChunk"]>[0]) =>
      videoRef.current?.pushSpeechChunk(chunk),
    onWordTimings: (
      timings: Parameters<NonNullable<TutorVideoBoxHandle["pushWordTimings"]>>[0],
      startAtMs: number,
    ) => videoRef.current?.pushWordTimings?.(timings, normalizeWordTimingStartMs(startAtMs)),
  };

  const quote = character.persona.catchphrases[0] || character.greeting || "";
  const styleLabel =
    t.learner.styles[character.default_style_id as keyof typeof t.learner.styles] ?? "";
  const styleDesc =
    copy.styleNotes[character.default_style_id as keyof typeof copy.styleNotes] ??
    styleLabel;
  const clips = (character.video_avatar?.loop_pack?.clips ?? {}) as Partial<Record<ClipSlot, string>>;
  const clipCount = ACTIVE_CLIP_SLOTS.filter((slot) => Boolean(clips[slot])).length;
  const hasIntroClip = Boolean((clips as Record<string, string | undefined>).intro_voice);
  const readyClipCount = clipCount > 0 ? clipCount : hasIntroClip ? 1 : 0;
  const totalClipSlots = ACTIVE_CLIP_SLOTS.length;
  const tierInfo = inspectTutorTier(character);
  const motionBadgeLabel = tierInfo.isPuppet
    ? t.richUi.tutorPuppetReady
    : readyClipCount > 0
      ? t.richUi.tutorMotionReady
          .replace("{ready}", String(readyClipCount))
          .replace("{total}", String(totalClipSlots))
      : tierInfo.isBuiltin
        ? null
        : t.richUi.tutorCustomAvatar;

  // Choreographed showcase on tutor selection:
  // Keep closed-mouth attentive nod while TTS synthesizes; switch to lecturing ONLY once audio is audible!
  useEffect(() => {
    if (introSeq === 0) return;
    let cancelled = false;
    const timers: number[] = [];
    const myChoreo = ++choreoRef.current;
    const isCurrentChoreo = () => !cancelled && choreoRef.current === myChoreo;

    const finishReaction = () => {
      if (!isCurrentChoreo()) return;
      const g = bumpGen();
      setPose("feedback_reaction");
      setEmotion("cheerful");
      videoRef.current?.triggerInstantAction("praise_thumbs_up", g);
      const tEnd = window.setTimeout(() => {
        if (!isCurrentChoreo()) return;
        bumpGen();
        setPose("idle_companion");
        setEmotion("warm");
      }, 1200);
      timers.push(tEnd);
    };

    const t0 = window.setTimeout(() => {
      if (!isCurrentChoreo()) return;
      const g0 = bumpGen();
      setPose("listening_empathy");
      setEmotion("warm");
      videoRef.current?.triggerInstantAction("empathy_nod", g0);

      if (quote) {
        void speech
          .speak(
            { characterId: character.id, text: quote },
            {
              ...telemetryCallbacks,
              onStart: () => {
                if (!isCurrentChoreo()) return;
                bumpGen();
                setPose("lecturing");
                setEmotion("warm");
              },
              onEnd: () => {
                finishReaction();
              },
            },
          )
          .then((played) => {
            if (!isCurrentChoreo() || played) return;
            bumpGen();
            setPose("idle_companion");
            setEmotion("warm");
          });
      } else {
        const tIdle = window.setTimeout(() => {
          if (!isCurrentChoreo()) return;
          bumpGen();
          setPose("idle_companion");
        }, 1200);
        timers.push(tIdle);
      }
    }, 0);
    timers.push(t0);

    return () => {
      cancelled = true;
      timers.forEach((id) => window.clearTimeout(id));
      if (choreoRef.current === myChoreo) {
        speech.stop();
      }
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [character.id, introSeq]);

  // Synchronized greeting speech when user clicks "就选 {name}"
  useEffect(() => {
    if (chosenSpeakSeq === 0 || !chosenGreeting) return;
    let cancelled = false;
    const myChoreo = ++choreoRef.current;
    const isCurrentChoreo = () => !cancelled && choreoRef.current === myChoreo;

    const t0 = window.setTimeout(() => {
      if (!isCurrentChoreo()) return;
      bumpGen();
      setPose("listening_empathy");
      setEmotion("warm");
      void speech
        .speak(
          { characterId: character.id, text: chosenGreeting },
          {
            ...telemetryCallbacks,
            onStart: () => {
              if (!isCurrentChoreo()) return;
              bumpGen();
              setPose("lecturing");
              setEmotion("cheerful");
            },
            onEnd: () => {
              if (!isCurrentChoreo()) return;
              bumpGen();
              setPose("idle_companion");
              setEmotion("warm");
            },
          },
        )
        .then((played) => {
          if (!isCurrentChoreo() || played) return;
          bumpGen();
          setPose("idle_companion");
          setEmotion("warm");
        });
    }, 0);

    return () => {
      cancelled = true;
      window.clearTimeout(t0);
      if (choreoRef.current === myChoreo) {
        speech.stop();
      }
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [character.id, chosenSpeakSeq, chosenGreeting]);

  function runDemo(
    demoKey: "speak" | "praise" | "comfort",
    nextPose: TutorPose,
    nextEmotion: TutorEmotion,
    action?: InstantAction,
  ) {
    setActiveDemo(demoKey);
    choreoRef.current += 1;
    speech.stop();
    const next = bumpGen();
    setPose(nextPose);
    setEmotion(nextEmotion);
    if (action) {
      videoRef.current?.triggerInstantAction(action, next);
    }
  }

  function replayQuote(allowBrowserFallback = false) {
    if (!quote) return;
    if (speech.speaking && !allowBrowserFallback) {
      choreoRef.current += 1;
      speech.stop();
      bumpGen();
      setPose("idle_companion");
      return;
    }
    const myChoreo = ++choreoRef.current;
    const isCurrentChoreo = () => choreoRef.current === myChoreo;
    bumpGen();
    setPose("idle_companion");
    void speech
      .speak(
        { characterId: character.id, text: quote, allowBrowserFallback },
        {
          ...telemetryCallbacks,
          onStart: () => {
            if (!isCurrentChoreo()) return;
            bumpGen();
            setPose("lecturing");
            setEmotion("warm");
          },
          onEnd: () => {
            if (!isCurrentChoreo()) return;
            bumpGen();
            setPose("idle_companion");
          },
        },
      )
      .then((played) => {
        if (!isCurrentChoreo() || played) return;
        bumpGen();
        setPose("idle_companion");
      });
  }

  const HeadingTag = headingLevel;
  const isSpeaking = speech.speaking;
  const resolvedSituation =
    isSpeaking || pose === "lecturing"
      ? "speaking"
      : pose === "listening_empathy"
        ? "listening"
        : pose === "feedback_reaction"
          ? "review"
          : "idle";

  return (
    <section
      data-theme={character.theme || "default"}
      data-testid="tutor-showcase"
      className="cs-hero-stage cs-enter-1 relative grid min-w-0 items-center gap-6 rounded-xl p-4 sm:p-5 md:grid-cols-[232px_1fr] md:gap-9 md:px-7 md:py-5"
    >
      {/* Decorative studio orbital arcs & coordinate markings */}
      <svg
        aria-hidden="true"
        viewBox="0 0 480 320"
        fill="none"
        className="pointer-events-none absolute -top-8 -right-10 hidden h-[340px] w-[480px] opacity-65 lg:block"
      >
        <circle cx="348" cy="158" r="136" stroke="var(--accent)" strokeOpacity="0.2" strokeDasharray="5 7" />
        <circle cx="348" cy="158" r="92" stroke="var(--accent)" strokeOpacity="0.26" />
        <circle cx="348" cy="158" r="48" stroke="var(--border-default)" strokeOpacity="0.55" strokeDasharray="2 5" />
        <path d="M180 248 C252 178 302 204 398 78" stroke="var(--accent)" strokeOpacity="0.26" strokeDasharray="3 5" />
        <circle cx="398" cy="78" r="4" fill="var(--accent)" fillOpacity="0.65" />
        <circle cx="256" cy="96" r="3" fill="var(--accent)" fillOpacity="0.48" />
      </svg>

      {/* Portrait Video Stage with Aura Halo */}
      <div className="relative z-10 mx-auto shrink-0">
        <div aria-hidden="true" className="cs-stage-aura" />
        <div
          data-testid="teacher-stage"
          className="relative aspect-[9/16] w-[148px] sm:w-[196px] md:w-[228px] overflow-hidden rounded-xl bg-surface-sunken shadow-3 ring-4 ring-surface-card"
        >
          <TeacherPreview
            key={character.id}
            character={character}
            pose={pose}
            situation={resolvedSituation}
            sentenceSeq={gen}
            emotion={emotion}
            gen={gen}
            videoRef={videoRef}
          />
          {isSpeaking ? (
            <span
              aria-live="polite"
              className="pointer-events-none absolute right-3 bottom-3 z-10 inline-flex items-center gap-1.5 rounded-full bg-scrim px-2.5 py-1 text-caption font-medium text-on-accent backdrop-blur-sm"
            >
              <span className="inline-flex h-2.5 items-end gap-0.5" aria-hidden="true">
                <span className="cs-eq-bar h-1.5 w-0.5 rounded-full bg-accent-on-dark" />
                <span className="cs-eq-bar h-2.5 w-0.5 rounded-full bg-accent-on-dark" />
                <span className="cs-eq-bar h-2 w-0.5 rounded-full bg-accent-on-dark" />
              </span>
              <span>{copy.introducing}</span>
            </span>
          ) : null}
        </div>
      </div>

      {/* Info & Actions — clean typographic hierarchy, zero pill clutter */}
      <div className="relative z-10 grid min-w-0 content-center gap-3.5">
        <div className="grid gap-1.5">
          <HeadingTag className="text-display font-semibold tracking-tight text-fg-primary">
            {character.name}
          </HeadingTag>
          <p className="flex flex-wrap items-center gap-x-2 gap-y-0.5 text-ui text-fg-secondary">
            {character.tagline ? (
              <span className="font-medium text-accent-strong">{character.tagline}</span>
            ) : null}
            {character.tagline && styleLabel ? <span aria-hidden="true" className="text-line-default">·</span> : null}
            {styleLabel ? <span>{styleLabel}</span> : null}
            <span aria-hidden="true" className="text-line-default">·</span>
            <span className="tabular-nums text-fg-tertiary">
              {tierInfo.fullLabel}
            </span>
            {motionBadgeLabel ? (
              <>
                <span aria-hidden="true" className="text-line-default">·</span>
                <span data-testid="tutor-motion-badge" className="tabular-nums text-fg-tertiary">
                  {motionBadgeLabel}
                </span>
              </>
            ) : null}
          </p>
          <p className="max-w-[58ch] text-body text-fg-secondary">{character.persona.relationship}</p>
        </div>

        {/* Representative quote bubble + play */}
        {quote ? (
          <div className="grid gap-1.5">
            <div className="flex max-w-[580px] items-center gap-3.5 rounded-tl-sm rounded-tr-xl rounded-br-xl rounded-bl-xl border border-line-subtle/90 bg-surface-card/95 px-4 py-3 text-body text-fg-primary shadow-2 backdrop-blur-sm">
              <button
                type="button"
                aria-label={t.voice.preview}
                disabled={speech.loading}
                onClick={() => replayQuote(false)}
                className="inline-flex h-11 w-11 sm:h-10 sm:w-10 shrink-0 items-center justify-center rounded-full bg-accent text-on-accent shadow-1 transition-transform duration-fast hover:scale-105 hover:bg-accent-strong active:scale-95"
              >
                <Play size={16} aria-hidden="true" />
              </button>
              <span className="min-w-0 flex-1 break-words font-medium">{quote}</span>
              <span aria-hidden="true" className="hidden sm:inline-flex h-4 items-end gap-0.5 px-1 opacity-70">
                <span className={clsx("w-0.5 rounded-full bg-accent", isSpeaking ? "cs-eq-bar h-3" : "h-1.5")} />
                <span className={clsx("w-0.5 rounded-full bg-accent", isSpeaking ? "cs-eq-bar h-4" : "h-3")} />
                <span className={clsx("w-0.5 rounded-full bg-accent", isSpeaking ? "cs-eq-bar h-2.5" : "h-2")} />
                <span className={clsx("w-0.5 rounded-full bg-accent", isSpeaking ? "cs-eq-bar h-3.5" : "h-1.5")} />
              </span>
            </div>
            {speech.unavailable ? (
              <div className="flex flex-wrap items-center gap-2 text-caption text-fg-tertiary">
                <p role="status" data-testid="tutor-speech-status">
                  {silenceReason(speech.degradedReason)}
                </p>
                <button
                  type="button"
                  data-testid="tutor-try-browser-speech"
                  onClick={() => replayQuote(true)}
                  className="font-medium text-fg-secondary underline-offset-4 hover:text-fg-primary hover:underline"
                >
                  {t.speech.tryBrowser}
                </button>
                <Link
                  to="/settings/tutor"
                  className="font-medium text-accent-strong hover:underline"
                >
                  {t.speech.fixVoice}
                </Link>
              </div>
            ) : speech.browserFallback ? (
              <div className="flex flex-wrap items-center gap-2 text-caption text-fg-tertiary">
                <p role="status" data-testid="tutor-speech-status">
                  {t.speech.browserFallback}
                </p>
                <Link
                  to="/settings/tutor"
                  className="font-medium text-accent-strong hover:underline"
                >
                  {t.speech.fixVoice}
                </Link>
              </div>
            ) : null}
          </div>
        ) : null}

        {/* Teaching style note + connected reaction preview segmented control */}
        <div className="grid max-w-[580px] gap-2.5 border-t border-line-subtle/80 pt-3">
          {styleDesc ? (
            <p className="text-ui text-fg-secondary">
              <strong className="mr-1.5 font-semibold text-fg-primary">{copy.howTeachTitle}</strong>
              {styleDesc}
            </p>
          ) : null}

          <div className="flex flex-wrap items-center gap-2.5 text-caption text-fg-tertiary">
            <span className="font-medium text-fg-secondary">{copy.tryReaction}</span>
            <div
              role="group"
              aria-label={copy.tryReaction}
              className="inline-flex items-center rounded-md border border-line-subtle bg-surface-sunken p-0.5"
            >
              <button
                type="button"
                aria-pressed={activeDemo === "speak"}
                onClick={() => runDemo("speak", "lecturing", "warm")}
                className={clsx(
                  "inline-flex min-h-10 sm:min-h-8 items-center gap-1.5 rounded-sm px-3 text-caption font-medium transition-colors duration-fast",
                  activeDemo === "speak"
                    ? "bg-surface-card text-accent-strong shadow-1"
                    : "text-fg-secondary hover:text-fg-primary",
                )}
              >
                <Sparkles size={12} aria-hidden="true" />
                <span>{copy.demoSpeak}</span>
              </button>
              <button
                type="button"
                aria-pressed={activeDemo === "praise"}
                onClick={() => runDemo("praise", "feedback_reaction", "cheerful", "praise_thumbs_up")}
                className={clsx(
                  "inline-flex min-h-10 sm:min-h-8 items-center gap-1.5 rounded-sm px-3 text-caption font-medium transition-colors duration-fast",
                  activeDemo === "praise"
                    ? "bg-surface-card text-accent-strong shadow-1"
                    : "text-fg-secondary hover:text-fg-primary",
                )}
              >
                <Award size={12} aria-hidden="true" />
                <span>{copy.demoPraise}</span>
              </button>
              <button
                type="button"
                aria-pressed={activeDemo === "comfort"}
                onClick={() => runDemo("comfort", "feedback_reaction", "warm", "gentle_encourage")}
                className={clsx(
                  "inline-flex min-h-10 sm:min-h-8 items-center gap-1.5 rounded-sm px-3 text-caption font-medium transition-colors duration-fast",
                  activeDemo === "comfort"
                    ? "bg-surface-card text-accent-strong shadow-1"
                    : "text-fg-secondary hover:text-fg-primary",
                )}
              >
                <Heart size={12} aria-hidden="true" />
                <span>{copy.demoComfort}</span>
              </button>
            </div>
          </div>
        </div>

        {/* Chosen greeting response */}
        {chosenGreeting ? (
          <p
            role="status"
            data-testid="tutor-greeting-response"
            className="max-w-[580px] rounded-md border border-accent/25 bg-accent-soft/75 px-3.5 py-2 text-ui font-medium text-accent-strong"
          >
            {character.name}：{chosenGreeting}
          </p>
        ) : null}

        {/* Primary CTA + Secondary edit link */}
        <div className="flex flex-wrap items-center gap-3 pt-1">
          {isCurrent ? (
            <span
              role="status"
              data-testid="current-tutor-badge"
              className="inline-flex min-h-11 items-center gap-2 rounded-md border border-accent/35 bg-accent-soft px-5 text-ui font-semibold text-accent-strong shadow-1"
            >
              <Check size={16} aria-hidden="true" />
              <span>{copy.currentTeacher}</span>
            </span>
          ) : (
            <Button
              variant="primary"
              size="lg"
              pending={choosing}
              onClick={() => onChoose(character)}
            >
              {copy.chooseMe.replace("{name}", character.name)}
            </Button>
          )}

          {showEditLink ? (
            <Link
              to={`/tutors/${encodeURIComponent(character.id)}?tab=persona`}
              className="inline-flex min-h-11 items-center rounded-md border border-line-subtle bg-surface-card/85 px-4 text-ui font-medium text-fg-secondary shadow-1 transition-colors duration-fast hover:bg-surface-sunken hover:text-fg-primary"
            >
              {copy.editPersona}
            </Link>
          ) : null}
        </div>
      </div>
    </section>
  );
}

function TutorTileCard({
  entry,
  selected,
  isCurrent,
  onSelect,
}: {
  entry: Character;
  selected: boolean;
  isCurrent: boolean;
  onSelect: () => void;
}) {
  const [hovered, setHovered] = useState(false);
  const videoRef = useRef<HTMLVideoElement>(null);
  const entryClips = entry.video_avatar?.loop_pack?.clips as Record<string, string | undefined> | undefined;
  const idleUrl = entryClips?.idle_breathe || entryClips?.intro_voice || "";
  const supportsFineHover =
    typeof window !== "undefined" &&
    typeof window.matchMedia === "function" &&
    window.matchMedia("(hover: hover) and (pointer: fine)").matches;
  const canHoverPlay = Boolean(idleUrl) && supportsFineHover && !prefersReducedMotion();
  const styleLabel =
    t.learner.styles[entry.default_style_id as keyof typeof t.learner.styles] ?? "";
  const tierInfo = inspectTutorTier(entry);

  useEffect(() => {
    if (!hovered || !canHoverPlay) return;
    const owner: VideoPlaybackOwner = {
      pause: () => videoRef.current?.pause(),
      resume: () => {
        void videoRef.current?.play().catch(() => undefined);
      },
      isVisible: () => true,
    };
    tutorVideoCoordinator.claim(owner);
    const el = videoRef.current;
    if (el) {
      void el.play().catch(() => undefined);
    }
    return () => {
      el?.pause();
      tutorVideoCoordinator.release(owner);
    };
  }, [hovered, canHoverPlay]);

  return (
    <button
      type="button"
      data-theme={entry.theme || "default"}
      data-testid={`tutor-tile-${entry.id}`}
      aria-pressed={selected}
      onClick={onSelect}
      onMouseEnter={() => setHovered(true)}
      onMouseLeave={() => setHovered(false)}
      onFocus={() => setHovered(true)}
      onBlur={() => setHovered(false)}
      className="group grid min-w-0 grid-cols-1 content-start gap-2 text-left"
    >
      <div
        className={clsx(
          "relative aspect-[9/13] w-full overflow-hidden rounded-lg bg-surface-sunken shadow-1 transition-[transform,box-shadow,outline-color] duration-base ease-out",
          "group-hover:-translate-y-1 group-hover:shadow-2",
          selected
            ? "outline-[3px] outline-offset-[3px] outline-accent shadow-2"
            : "outline-[3px] outline-offset-[3px] outline-transparent group-hover:outline-accent/45",
        )}
      >
        <img
          src={entry.appearance.src}
          alt=""
          decoding="async"
          loading="lazy"
          className="h-full w-full object-cover object-[center_16%] transition-transform duration-slow ease-out group-hover:scale-[1.03]"
        />
        {hovered && canHoverPlay ? (
          <video
            ref={videoRef}
            src={idleUrl}
            muted
            loop
            playsInline
            aria-hidden="true"
            className="absolute inset-0 h-full w-full object-cover object-[center_16%]"
          />
        ) : null}
      </div>
      <div className="grid min-w-0 gap-0.5 px-0.5">
        <div className="flex flex-wrap items-baseline justify-between gap-x-1.5 gap-y-0.5">
          <strong className="flex min-w-0 items-center gap-1.5 truncate text-body font-semibold text-fg-primary">
            <span className="truncate">{entry.name}</span>
            {isCurrent ? (
              <span className="shrink-0 text-caption font-semibold text-accent-strong">
                · {copy.currentTeacher}
              </span>
            ) : null}
          </strong>
          <span className="shrink-0 text-caption tabular-nums text-fg-tertiary">
            {tierInfo.shortLabel}
          </span>
        </div>
        <small className="flex items-center gap-1.5 truncate text-caption text-fg-tertiary">
          <span aria-hidden="true" className="h-1.5 w-1.5 shrink-0 rounded-full bg-accent" />
          <span className="truncate">{entry.tagline || styleLabel}</span>
        </small>
      </div>
    </button>
  );
}

export interface TutorRosterProps {
  characters: Character[];
  selectedId: string;
  currentId?: string | null;
  onSelect: (character: Character) => void;
  showImportTile?: boolean;
  onOpenImport?: () => void;
  onDropImportFile?: (file: File) => void;
}

export function TutorRoster({
  characters,
  selectedId,
  currentId,
  onSelect,
  showImportTile = true,
  onOpenImport,
  onDropImportFile,
}: TutorRosterProps) {
  const [dragging, setDragging] = useState(false);
  const [tierFilter, setTierFilter] = useState<TutorTierFilter>("all");

  const tierBuckets = useMemo(() => {
    const hd720: Character[] = [];
    const rig25d: Character[] = [];
    const sd576: Character[] = [];
    const puppet: Character[] = [];
    for (const entry of characters) {
      const info = inspectTutorTier(entry);
      if (info.isHd720) hd720.push(entry);
      if (info.hasRig25d) rig25d.push(entry);
      if (info.isSd576) sd576.push(entry);
      if (info.isPuppet) puppet.push(entry);
    }
    return { hd720, rig25d, sd576, puppet };
  }, [characters]);

  const visibleCharacters = useMemo(() => {
    if (tierFilter === "hd720") return tierBuckets.hd720;
    if (tierFilter === "rig25d") return tierBuckets.rig25d;
    if (tierFilter === "sd576") return tierBuckets.sd576;
    if (tierFilter === "puppet") return tierBuckets.puppet;
    return characters;
  }, [characters, tierBuckets, tierFilter]);

  const allTabs: Array<{ id: TutorTierFilter; label: string; count: number }> = [
    { id: "all", label: t.richUi.tutorTierAll, count: characters.length },
    { id: "hd720", label: t.richUi.tutorTierHd720, count: tierBuckets.hd720.length },
    { id: "rig25d", label: t.richUi.tutorTierRig25d, count: tierBuckets.rig25d.length },
    { id: "sd576", label: t.richUi.tutorTierSd576, count: tierBuckets.sd576.length },
    { id: "puppet", label: t.richUi.tutorTierPuppet, count: tierBuckets.puppet.length },
  ];
  const filterTabs = allTabs.filter((tab) => tab.id === "all" || tab.count > 0);

  function handleDragOver(event: DragEvent<HTMLButtonElement>) {
    event.preventDefault();
    setDragging(true);
  }

  function handleDragLeave(event: DragEvent<HTMLButtonElement>) {
    if (!event.currentTarget.contains(event.relatedTarget as Node | null)) {
      setDragging(false);
    }
  }

  function handleDrop(event: DragEvent<HTMLButtonElement>) {
    event.preventDefault();
    setDragging(false);
    const file = event.dataTransfer.files[0];
    if (file) onDropImportFile?.(file);
  }

  return (
    <section aria-label={copy.rosterLabel} className="cs-enter-2 grid min-w-0 gap-3.5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex flex-wrap items-baseline gap-2.5">
          <h2 className="text-title font-semibold text-fg-primary">{t.richUi.tutorRosterTitle}</h2>
          <span className="text-caption tabular-nums text-fg-tertiary">
            {t.richUi.tutorRosterMeta.replace("{count}", String(characters.length))}
          </span>
        </div>

        {filterTabs.length > 1 ? (
          <div
            role="tablist"
            aria-label={t.richUi.tutorTierFilter}
            data-testid="tutor-tier-filter"
            className="inline-flex flex-wrap items-center rounded-md border border-line-subtle bg-surface-sunken p-0.5"
          >
            {filterTabs.map((tab) => {
              const active = tierFilter === tab.id;
              return (
                <button
                  key={tab.id}
                  type="button"
                  role="tab"
                  aria-selected={active}
                  data-testid={`tutor-tier-tab-${tab.id}`}
                  onClick={() => setTierFilter(tab.id)}
                  className={clsx(
                    "min-h-9 rounded-sm px-2.5 text-caption font-medium tabular-nums transition-colors duration-fast sm:min-h-8",
                    active
                      ? "bg-surface-card text-accent-strong shadow-1"
                      : "text-fg-secondary hover:text-fg-primary",
                  )}
                >
                  {tab.label} ({tab.count})
                </button>
              );
            })}
          </div>
        ) : null}
      </div>

      <div className="grid grid-cols-2 gap-4 sm:grid-cols-3 md:grid-cols-4 lg:grid-cols-5">
        {visibleCharacters.map((entry) => (
          <TutorTileCard
            key={entry.id}
            entry={entry}
            selected={entry.id === selectedId}
            isCurrent={entry.id === currentId}
            onSelect={() => onSelect(entry)}
          />
        ))}

        {showImportTile && tierFilter === "all" ? (
          <button
            type="button"
            data-testid="import-tutor-tile"
            data-dragging={dragging || undefined}
            onClick={onOpenImport}
            onDragOver={handleDragOver}
            onDragLeave={handleDragLeave}
            onDrop={handleDrop}
            className="group grid min-w-0 content-start gap-2 text-left"
          >
            <div
              className={clsx(
                "grid aspect-[9/13] w-full place-items-center rounded-lg border-2 border-dashed p-3 transition-[border-color,background-color,transform] duration-fast group-hover:-translate-y-1",
                dragging
                  ? "border-accent bg-accent-soft/60 text-accent-strong"
                  : "border-line-default bg-surface-card/65 text-fg-tertiary group-hover:border-accent group-hover:bg-accent-soft/35 group-hover:text-accent-strong",
              )}
            >
              <span className="inline-flex h-12 w-12 items-center justify-center rounded-full bg-accent-soft/80 text-accent-strong shadow-1">
                <Plus size={24} aria-hidden="true" />
              </span>
            </div>
            <div className="grid min-w-0 gap-0.5 px-0.5">
              <strong className="truncate text-body font-semibold text-fg-primary">
                {copy.importTile}
              </strong>
              <small className="truncate text-caption text-fg-tertiary">{copy.importSub}</small>
            </div>
          </button>
        ) : null}
      </div>
    </section>
  );
}
