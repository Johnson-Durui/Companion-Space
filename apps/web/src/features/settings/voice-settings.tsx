import { useEffect, useRef, useState, type FormEvent } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Link, useSearchParams } from "react-router";
import clsx from "clsx";
import { browserApiFetch } from "@companion-space/api-client";
import { api, bodyOf, charactersKey, fetchCharacters, fetchVoiceSettings, voiceSettingsKey, voiceStatusKey } from "../../app/api";
import { Loading, Problem } from "../../app/ui";
import {
  ArrowRight,
  Badge,
  Button,
  Card,
  Check,
  Dialog,
  Field,
  LevelMeter,
  Mic,
  Select,
  Slider,
  Square,
  Switch,
  TextInput,
  TutorAvatar,
  Volume2,
  useTransientSaved,
} from "../../ui";
import {
  classifyMicrophoneError,
  MicrophoneCapture,
  readSoundCuePrefs,
  SoundCuePlayer,
  writeSoundCuePrefs,
  type MicrophoneErrorKind,
} from "../../audio";
import t from "../../locales/zh-CN.json";
import { useActiveTutor, tutorGreeting } from "../tutors/use-active-tutor";
import {
  buildZeroShotVoiceSetting,
  EDGE_VOICE_CHOICES,
  GEMINI_ANIME_VOICE_CHOICES,
  SHORT_DRAMA_TTS_PRESETS,
  STUDIO_VOICE_REFERENCES,
} from "../tutors/voice-catalog";
import { silenceReason, useTutorSpeech } from "../voice/use-tutor-speech";
import { VoiceChoice, voiceChoiceKey } from "../voice/voice-choice";
import { RuntimeDataNotice } from "./runtime-data-notice";
import { useRuntimeStatus } from "./use-runtime-status";

const voiceEnginesKey = ["voice-engines"] as const;
const sttSettingsKey = ["stt-settings"] as const;

type EditableVoiceEngine = keyof typeof t.voiceSettings.engines;

interface EditableVoiceSetting {
  engine: EditableVoiceEngine;
  voice_id: string;
  model: string;
  rate: number;
  pitch: number;
  options: Record<string, string | number | boolean>;
}

interface VoiceEngineProbe {
  engine: string;
  ready: boolean;
  active_default: boolean;
  detail: string;
  model?: string | null;
  device?: string | null;
}

interface VoiceEnginesStatus {
  mode: "online" | "offline";
  active_engine: string;
  engines: VoiceEngineProbe[];
}

/** These choices have no list of voices behind them. */
const VOICELESS_ENGINES: EditableVoiceEngine[] = ["browser", "this_pc", "text"];

const defaultVoice: EditableVoiceSetting = {
  engine: "this_pc",
  voice_id: "",
  model: "",
  rate: 1,
  pitch: 0,
  options: {},
};

const ENGINE_OPTIONS = Object.entries(t.voiceSettings.engines).map(([value, label]) => ({
  value,
  label,
}));

const SHERPA_VOICE_OPTIONS = [
  { value: "auto", label: "auto · ZipVoice / Kokoro" },
  ...STUDIO_VOICE_REFERENCES.map((ref) => ({
    value: ref.cloneVoiceId,
    label: `${ref.name} · ${ref.cloneVoiceId} (ZipVoice)`,
  })),
  { value: "zf_001", label: "zf_001 · Kokoro Female #1" },
  { value: "zf_002", label: "zf_002 · Kokoro Female #2" },
  { value: "zf_003", label: "zf_003 · Kokoro Female #3" },
  { value: "zf_004", label: "zf_004 · Kokoro Female #4" },
  { value: "zf_005", label: "zf_005 · Kokoro Female #5" },
  { value: "zf_006", label: "zf_006 · Kokoro Female #6" },
  { value: "zf_007", label: "zf_007 · Kokoro Female #7" },
  { value: "zf_008", label: "zf_008 · Kokoro Female #8" },
  { value: "zf_017", label: "zf_017 · Kokoro Female #9" },
  { value: "zm_009", label: "zm_009 · Kokoro Male #1" },
  { value: "zm_010", label: "zm_010 · Kokoro Male #2" },
  { value: "zm_011", label: "zm_011 · Kokoro Male #3" },
  { value: "zm_012", label: "zm_012 · Kokoro Male #4" },
  { value: "zm_013", label: "zm_013 · Kokoro Male #5" },
  { value: "zm_014", label: "zm_014 · Kokoro Male #6" },
  { value: "zm_015", label: "zm_015 · Kokoro Male #7" },
];

const LOCAL_NEURAL_VOICE_OPTIONS = [
  { value: "Chelsie", label: "Chelsie" },
  { value: "Ethan", label: "Ethan" },
  { value: "Serena", label: "Serena" },
  { value: "Vivian", label: "Vivian" },
  { value: "Dylan", label: "Dylan" },
  ...STUDIO_VOICE_REFERENCES.map((ref) => ({
    value: ref.cloneVoiceId,
    label: `${ref.name} · ${ref.cloneVoiceId}`,
  })),
];

const EDGE_ONLY_OPTIONS = EDGE_VOICE_CHOICES.filter((c) => !c.id.startsWith("gemini_")).map((choice) => ({
  value: choice.id,
  label: `${choice.label} (${choice.note})`,
}));

const GEMINI_VOICE_OPTIONS = [
  { value: "gemini_auto", label: "gemini_auto" },
  ...GEMINI_ANIME_VOICE_CHOICES.map((choice) => ({
    value: choice.id,
    label: `${choice.label} (${choice.note})`,
  })),
];

const CUSTOM_VOICE_SENTINEL = "__custom__";

function engineLabel(engine: string): string {
  const map = t.voiceSettings.engines as Record<string, string>;
  return engine === "text" ? t.runtimeMode.textVoice : map[engine] ?? engine;
}

async function fetchVoiceEngines(): Promise<VoiceEnginesStatus> {
  const response = await browserApiFetch("/api/v2/voice/engines?refresh=true");
  if (!response.ok) {
    throw new Error(t.common.error);
  }
  return (await response.json()) as VoiceEnginesStatus;
}

type VoiceSettings = Awaited<ReturnType<typeof fetchVoiceSettings>>;
type Character = Awaited<ReturnType<typeof fetchCharacters>>[number];

function normalizeVoiceSetting(raw: unknown): EditableVoiceSetting {
  if (!raw || typeof raw !== "object") return { ...defaultVoice, options: {} };
  const record = raw as Record<string, unknown>;
  const rawEngine = typeof record.engine === "string" ? record.engine : "this_pc";
  const engine = (rawEngine in t.voiceSettings.engines ? rawEngine : "this_pc") as EditableVoiceEngine;
  const rawOptions =
    record.options && typeof record.options === "object" && !Array.isArray(record.options)
      ? ({ ...(record.options as Record<string, string | number | boolean>) })
      : {};
  return {
    engine,
    voice_id: typeof record.voice_id === "string" ? record.voice_id : "",
    model: typeof record.model === "string" ? record.model : "",
    rate: typeof record.rate === "number" && Number.isFinite(record.rate) ? record.rate : 1,
    pitch: typeof record.pitch === "number" && Number.isFinite(record.pitch) ? record.pitch : 0,
    options: rawOptions,
  };
}

function characterVoice(character: Character): EditableVoiceSetting {
  return normalizeVoiceSetting(character.voice);
}

function presetChoicesForEngine(engine: EditableVoiceEngine): Array<{ value: string; label: string }> {
  if (engine === "edge") return EDGE_ONLY_OPTIONS;
  if (engine === "local_sherpa_tts") return SHERPA_VOICE_OPTIONS;
  if (engine === "gemini_tts") return GEMINI_VOICE_OPTIONS;
  if (engine === "local_neural") return LOCAL_NEURAL_VOICE_OPTIONS;
  return [];
}

function EngineStatusStrip({ status, retry, checking }: {
  status: VoiceEnginesStatus | undefined;
  retry: () => void;
  checking: boolean;
}) {
  const runtime = t.runtimeMode;
  const neural = status?.engines.find((entry) => entry.engine === "local_neural");
  const loading = neural?.detail === "loading";
  const detail = neural?.detail === "error" ? runtime.errorVoice
    : neural?.detail === "offline_blocked" ? runtime.offlineBlockedVoice
      : neural?.detail === "sidecar_stopped" ? runtime.missingVoice : null;
  const featured = status?.engines.filter((item) =>
    ["local_sherpa_tts", "local_neural", "edge", "gemini_tts", "openai_compat"].includes(item.engine),
  ) ?? [];
  return (
    <div className="grid gap-2 rounded-lg border border-line-subtle bg-surface-page p-3.5" data-testid="voice-engine-status">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <span className="text-caption font-medium text-fg-secondary">{t.voiceSettings.engineStatusHeading}</span>
        <div className="flex flex-wrap items-center gap-2">
          {status ? <Badge tone="accent">{engineLabel(status.active_engine)}</Badge> : null}
          <Button size="sm" variant="secondary" pending={checking} onClick={retry}>
            {runtime.refresh}
          </Button>
        </div>
      </div>
      <div className="flex flex-wrap gap-2" aria-live="polite">
        {featured.map((item) => (
          <div
            key={item.engine}
            className="inline-flex items-center gap-1.5 rounded-md border border-line-subtle bg-surface-card px-2.5 py-1 text-caption"
          >
            <span className="font-medium text-fg-primary">{engineLabel(item.engine)}</span>
            <Badge tone={item.ready ? "ok" : "neutral"}>
              {item.ready ? t.voiceSettings.engineReady
                : item.engine === "local_neural" && loading ? runtime.warmingVoice
                  : t.voiceSettings.engineUnavailable}
            </Badge>
            {item.model ? (
              <span className="break-all text-fg-secondary">
                {[item.model, item.device === "cuda" ? "CUDA" : item.device?.toUpperCase()].filter(Boolean).join(" · ")}
              </span>
            ) : null}
          </div>
        ))}
      </div>
      {detail ? <p className="text-caption text-fg-secondary">{detail}</p> : null}
    </div>
  );
}

function VoiceEditor({
  target,
  initial,
  character,
  settings,
  enginesStatus,
}: {
  target: string;
  initial: EditableVoiceSetting;
  character?: Character;
  settings: VoiceSettings;
  enginesStatus?: VoiceEnginesStatus;
}) {
  const queries = useQueryClient();
  const [draft, setDraft] = useState<EditableVoiceSetting>(initial);
  const [customVoiceMode, setCustomVoiceMode] = useState(false);
  const [presetNotice, setPresetNotice] = useState(false);
  const { saved, notifySaved } = useTransientSaved(t.common.saved);
  const speech = useTutorSpeech();

  const choices = presetChoicesForEngine(draft.engine);
  const voiceMatchesChoice = choices.some((c) => c.value === draft.voice_id);
  const showCustomInput = !VOICELESS_ENGINES.includes(draft.engine) && (choices.length === 0 || customVoiceMode || !voiceMatchesChoice);

  const save = useMutation({
    mutationFn: async () =>
      bodyOf(
        await api.PUT("/api/v2/voice/settings", {
          body: {
            default: (target === "default" ? draft : (settings.default ?? null)) as unknown as VoiceSettings["default"],
            characters: (character?.id
              ? { ...(settings.characters ?? {}), [character.id]: draft }
              : (settings.characters ?? {})) as unknown as VoiceSettings["characters"],
          },
        }),
      ),
    onSuccess: (result) => {
      queries.setQueryData(voiceSettingsKey, result);
      void queries.invalidateQueries({ queryKey: voiceEnginesKey });
      void queries.invalidateQueries({ queryKey: voiceChoiceKey });
      setPresetNotice(false);
      notifySaved();
    },
  });

  const isDirty = JSON.stringify(draft) !== JSON.stringify(initial);

  async function handlePreview() {
    if (!character) return;
    if (isDirty) {
      await save.mutateAsync();
    }
    const sampleLine = character.greeting || character.persona.catchphrases?.[0] || tutorGreeting(character);
    void speech.speak({
      characterId: character.id,
      text: sampleLine,
    });
  }

  function applySherpaPreset() {
    setCustomVoiceMode(false);
    setDraft({
      engine: "local_sherpa_tts",
      voice_id: "auto",
      model: "",
      rate: draft.rate,
      pitch: 0,
      options: {},
    });
    setPresetNotice(true);
  }

  function applyCatalogPreset(presetId: string) {
    const built = buildZeroShotVoiceSetting(character?.id ?? "default", presetId, {
      rate: draft.rate,
      pitch: draft.pitch,
    });
    const nextEngine: EditableVoiceEngine =
      presetId === "geminiflow-native-tts"
        ? "gemini_tts"
        : (built.engine as EditableVoiceEngine);
    setCustomVoiceMode(false);
    setDraft({
      engine: nextEngine,
      voice_id: built.voice_id,
      model: built.model,
      rate: built.rate,
      pitch: built.pitch,
      options: { ...built.options },
    });
    setPresetNotice(true);
  }

  function handleEngineChange(next: string) {
    const nextEngine = next as EditableVoiceEngine;
    const nextChoices = presetChoicesForEngine(nextEngine);
    const nextVoiceId =
      VOICELESS_ENGINES.includes(nextEngine)
        ? ""
        : nextChoices.some((c) => c.value === draft.voice_id)
          ? draft.voice_id
          : (nextChoices[0]?.value ?? draft.voice_id);
    setCustomVoiceMode(false);
    setDraft({
      ...draft,
      engine: nextEngine,
      voice_id: nextVoiceId,
    });
  }

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    save.mutate();
  }

  const offline = enginesStatus?.mode === "offline";
  const featuredPresets = SHORT_DRAMA_TTS_PRESETS.filter((preset) => offline
    ? preset.id === "local-neural-qwen3"
    : ["local-neural-qwen3", "geminiflow-native-tts", "local-gpt-sovits", "siliconflow-cosyvoice2"].includes(preset.id),
  );
  const engineOptions = offline
    ? ENGINE_OPTIONS.filter((option) => ["local_neural", "local_sherpa_tts", "this_pc", "text"].includes(option.value))
    : ENGINE_OPTIONS;
  const sherpaReady = enginesStatus?.engines.some((e) => e.engine === "local_sherpa_tts" && e.ready);

  return (
    <div className="grid gap-5">
      <div className="grid gap-2.5">
        <div className="grid gap-0.5">
          <h4 className="text-ui font-semibold text-fg-primary">{t.voiceSettings.presetsHeading}</h4>
          <p className="text-caption text-fg-secondary">{t.voiceSettings.presetsHint}</p>
        </div>
        <div className="grid gap-2.5 sm:grid-cols-2 lg:grid-cols-3">
          <div
            className={clsx(
              "grid content-between gap-2.5 rounded-lg border p-3",
              draft.engine === "local_sherpa_tts"
                ? "border-accent bg-accent-soft/30"
                : "border-line-subtle bg-surface-page",
            )}
          >
            <div className="grid gap-1">
              <div className="flex items-center justify-between gap-2">
                <span className="text-ui font-medium text-fg-primary">
                  {t.voiceSettings.engines.local_sherpa_tts}
                </span>
                <Badge tone={sherpaReady ? "ok" : "neutral"}>
                  {sherpaReady ? t.voiceSettings.engineReady : t.voiceSettings.engineUnavailable}
                </Badge>
              </div>
              <span className="text-caption text-fg-secondary">ZipVoice Zero-Shot + Kokoro · 24 kHz</span>
            </div>
            <div>
              <Button type="button" variant="secondary" size="sm" onClick={applySherpaPreset}>
                {t.voiceSettings.applyPreset}
              </Button>
            </div>
          </div>

          {featuredPresets.map((preset) => {
            const isSelected =
              (preset.id === "geminiflow-native-tts" && draft.engine === "gemini_tts") ||
              (preset.engine === draft.engine && (!preset.model || preset.model === draft.model));
            return (
              <div
                key={preset.id}
                className={clsx(
                  "grid content-between gap-2.5 rounded-lg border p-3",
                  isSelected
                    ? "border-accent bg-accent-soft/30"
                    : "border-line-subtle bg-surface-page",
                )}
              >
                <div className="grid gap-1">
                  <span className="text-ui font-medium text-fg-primary">{preset.label}</span>
                  <span className="text-caption text-fg-secondary">{preset.note}</span>
                </div>
                <div>
                  <Button
                    type="button"
                    variant="secondary"
                    size="sm"
                    onClick={() => applyCatalogPreset(preset.id)}
                  >
                    {t.voiceSettings.applyPreset}
                  </Button>
                </div>
              </div>
            );
          })}
        </div>
        {presetNotice ? (
          <p className="text-caption text-accent-strong" role="status">
            {t.voiceSettings.presetApplied}
          </p>
        ) : null}
      </div>

      <form className="grid max-w-2xl gap-4" onSubmit={submit}>
        <div className="grid gap-4 sm:grid-cols-2">
          <Field label={t.voiceSettings.engine}>
            <Select
              aria-label={t.voiceSettings.engine}
              options={engineOptions}
              value={draft.engine}
              onValueChange={handleEngineChange}
            />
          </Field>

          {!VOICELESS_ENGINES.includes(draft.engine) ? (
            <Field label={t.voiceSettings.voiceId}>
              {choices.length > 0 ? (
                <div className="grid gap-2">
                  <Select
                    aria-label={t.voiceSettings.voiceId}
                    options={[
                      ...choices,
                      { value: CUSTOM_VOICE_SENTINEL, label: t.voiceSettings.voiceCustom },
                    ]}
                    value={showCustomInput ? CUSTOM_VOICE_SENTINEL : draft.voice_id}
                    onValueChange={(next) => {
                      if (next === CUSTOM_VOICE_SENTINEL) {
                        setCustomVoiceMode(true);
                      } else {
                        setCustomVoiceMode(false);
                        setDraft({ ...draft, voice_id: next });
                      }
                    }}
                  />
                  {showCustomInput ? (
                    <TextInput
                      value={draft.voice_id}
                      maxLength={240}
                      required
                      onChange={(event) => setDraft({ ...draft, voice_id: event.target.value })}
                    />
                  ) : null}
                </div>
              ) : (
                <TextInput
                  value={draft.voice_id}
                  maxLength={240}
                  required
                  onChange={(event) => setDraft({ ...draft, voice_id: event.target.value })}
                />
              )}
            </Field>
          ) : null}
        </div>

        {!["edge", "gpt_sovits", "local_sherpa_tts", ...VOICELESS_ENGINES].includes(draft.engine) ? (
          <Field label={t.voiceSettings.model}>
            <TextInput
              value={draft.model}
              maxLength={240}
              onChange={(event) => setDraft({ ...draft, model: event.target.value })}
            />
          </Field>
        ) : null}

        {draft.engine === "gpt_sovits" ? (
          <Field label={t.voiceSettings.localEndpoint}>
            <TextInput
              type="url"
              required
              value={String(draft.options?.base_url ?? "")}
              placeholder="http://127.0.0.1:9880"
              onChange={(event) =>
                setDraft({ ...draft, options: { ...draft.options, base_url: event.target.value } })
              }
            />
          </Field>
        ) : null}

        <div className="grid gap-2">
          <div className="flex items-center justify-between text-ui">
            <span className="font-medium text-fg-primary">{t.voiceSettings.rate}</span>
            <span className="tabular-nums text-fg-secondary">{draft.rate.toFixed(2)}×</span>
          </div>
          <Slider
            value={Math.round(draft.rate * 100)}
            min={60}
            max={160}
            step={5}
            aria-label={t.voiceSettings.rate}
            onValueChange={(val) => setDraft({ ...draft, rate: Number((val / 100).toFixed(2)) })}
          />
        </div>

        <div className="flex flex-wrap items-center gap-3 pt-1">
          <Button type="submit" variant="primary" pending={save.isPending}>
            {t.common.save}
          </Button>
          {character ? (
            <Button
              variant="secondary"
              disabled={save.isPending}
              pending={speech.loading}
              leftIcon={<Volume2 size={15} aria-hidden="true" />}
              onClick={() => void handlePreview()}
            >
              {t.voice.preview}
            </Button>
          ) : null}
          {speech.engine && !speech.unavailable ? (
            <Badge tone="neutral">
              {t.voiceSettings.engineBadge.replace("{engine}", engineLabel(speech.engine))}
            </Badge>
          ) : null}
          {saved ? (
            <span className="inline-flex items-center gap-1 text-ui font-medium text-ok-text">
              <Check size={15} aria-hidden="true" />
              {t.common.saved}
            </span>
          ) : null}
        </div>

        {speech.degradedFrom ? (
          <p className="text-caption text-warn-text" role="status">
            {t.voiceSettings.degradedNotice.replace("{from}", engineLabel(speech.degradedFrom))}
          </p>
        ) : null}
        {speech.unavailable ? (
          <p className="text-caption text-fg-secondary" role="status">
            {silenceReason(speech.degradedReason)}
          </p>
        ) : null}
        {save.isError ? <Problem error={save.error} /> : null}
      </form>
    </div>
  );
}

function SoundCuesCard() {
  const [prefs, setPrefs] = useState(() => readSoundCuePrefs());
  const previewPlayerRef = useRef<SoundCuePlayer | null>(null);

  useEffect(() => {
    const player = new SoundCuePlayer();
    previewPlayerRef.current = player;
    return () => {
      previewPlayerRef.current = null;
      void player.close();
    };
  }, []);

  const updatePrefs = (patch: Partial<{ enabled: boolean; volume: number }>) => {
    const next = writeSoundCuePrefs(patch);
    setPrefs(next);
    previewPlayerRef.current?.setPrefs(next);
  };

  return (
    <Card padding="lg" className="grid gap-4" data-testid="sound-cues-card">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="grid gap-0.5">
          <h3 className="text-body font-semibold text-fg-primary">{t.settings.tutorSoundCues}</h3>
          <p className="text-ui text-fg-secondary">{t.settings.tutorSoundCuesHint}</p>
        </div>
        <Switch
          checked={prefs.enabled}
          aria-label={t.settings.tutorSoundCues}
          onCheckedChange={(enabled) => {
            updatePrefs({ enabled });
            if (enabled) {
              previewPlayerRef.current?.unlock();
              previewPlayerRef.current?.play("connect");
            }
          }}
        />
      </div>

      {prefs.enabled ? (
        <div className="grid max-w-md gap-2 border-t border-line-subtle pt-3">
          <div className="flex items-center justify-between text-ui">
            <span className="font-medium text-fg-primary">{t.settings.tutorSoundCuesVolume}</span>
            <span className="tabular-nums text-fg-secondary">{Math.round(prefs.volume * 100)}%</span>
          </div>
          <Slider
            value={Math.round(prefs.volume * 100)}
            min={5}
            max={100}
            step={5}
            aria-label={t.settings.tutorSoundCuesVolume}
            onValueChange={(val) => updatePrefs({ volume: val / 100 })}
          />
        </div>
      ) : null}
    </Card>
  );
}

export function TutorVoiceSection() {
  const [params] = useSearchParams();
  const [selected, setSelected] = useState<string>();
  const { tutor: activeTutor } = useActiveTutor(true);
  const settings = useQuery({ queryKey: voiceSettingsKey, queryFn: fetchVoiceSettings });
  const characters = useQuery({ queryKey: charactersKey, queryFn: fetchCharacters });
  const engines = useQuery({
    queryKey: voiceEnginesKey,
    queryFn: fetchVoiceEngines,
    retry: false,
    refetchInterval: (query) => query.state.data?.engines.some((entry) => entry.detail === "loading") ? 2500 : false,
  });

  if (settings.isPending || characters.isPending) return <Loading />;
  if (settings.isError) return <Problem error={settings.error} onRetry={() => void settings.refetch()} />;
  if (characters.isError) return <Problem error={characters.error} onRetry={() => void characters.refetch()} />;

  const requested = selected ?? params.get("teacher") ?? activeTutor?.id;
  const target = characters.data.some((entry) => entry.id === requested) ? requested! : "default";
  const character = characters.data.find((entry) => entry.id === target);
  const activeEngine = engines.data?.active_engine;
  const hasSavedOverride =
    target === "default"
      ? Boolean(settings.data.default)
      : Boolean(settings.data.characters?.[target]);

  let initial: EditableVoiceSetting;
  if (target === "default") {
    initial = settings.data.default
      ? normalizeVoiceSetting(settings.data.default)
      : activeEngine && activeEngine in t.voiceSettings.engines
        ? {
            ...defaultVoice,
            engine: activeEngine as EditableVoiceEngine,
            voice_id: activeEngine === "local_neural" ? "Chelsie" : activeEngine === "edge" ? "zh-CN-XiaoxiaoNeural" : "auto",
            model: activeEngine === "local_neural" ? "qwen3-tts-0.6b-customvoice" : "",
            options: {},
          }
        : normalizeVoiceSetting(defaultVoice);
  } else if (settings.data.characters?.[target]) {
    initial = normalizeVoiceSetting(settings.data.characters[target]);
  } else if (
    !settings.data.default &&
    (activeEngine === "local_sherpa_tts" || activeEngine === "local_neural")
  ) {
    const ref = STUDIO_VOICE_REFERENCES.find((r) => r.id === target);
    initial = {
      engine: activeEngine,
      voice_id: ref?.cloneVoiceId ?? "auto",
      model: activeEngine === "local_neural" ? "qwen3-tts-0.6b-customvoice" : "",
      rate: character?.voice.rate ?? 1,
      pitch: 0,
      options: {},
    };
  } else if (character && settings.data.default?.engine === character.voice.engine) {
    initial = characterVoice(character);
  } else {
    // Without a setting of their own, a tutor follows the choice for all tutors.
    initial = normalizeVoiceSetting(settings.data.default ?? defaultVoice);
  }
  if (engines.data?.mode === "offline" && !["local_neural", "local_sherpa_tts", "this_pc", "text"].includes(initial.engine)) {
    initial = {
      ...initial,
      engine: "local_sherpa_tts",
      voice_id: "auto",
      model: "",
      options: {},
    };
  }
  const editorKey = hasSavedOverride ? target : `${target}:${initial.engine}:${initial.voice_id}`;

  const scopeOptions = [
    { value: "default", label: t.voiceSettings.defaultVoice },
    ...characters.data.map((entry) => ({ value: entry.id, label: entry.name })),
  ];

  return (
    <div className="grid gap-5">
      {activeTutor ? (
        <Card padding="lg" className="flex flex-wrap items-center justify-between gap-4">
          <div className="flex items-center gap-4">
            <TutorAvatar src={activeTutor.appearance.src} name={activeTutor.name} size="lg" />
            <div className="grid gap-1">
              <div className="flex items-center gap-2">
                <span className="text-caption font-medium text-fg-tertiary">{t.settings.tutorCurrent}</span>
                {activeTutor.tagline ? <Badge tone="accent">{activeTutor.tagline}</Badge> : null}
              </div>
              <h2 className="text-title font-semibold text-fg-primary">{activeTutor.name}</h2>
              {activeTutor.greeting ? (
                <p className="text-ui text-fg-secondary">{activeTutor.greeting}</p>
              ) : null}
            </div>
          </div>
          <Link
            to="/tutors"
            className="inline-flex min-h-10 items-center gap-1.5 rounded-md border border-line-default bg-surface-card px-3.5 text-ui font-medium text-fg-primary hover:bg-surface-sunken"
          >
            <span>{t.settings.tutorChange}</span>
            <ArrowRight size={15} aria-hidden="true" />
          </Link>
        </Card>
      ) : null}

      <Card padding="lg" className="grid gap-5">
        <div className="grid gap-1 border-b border-line-subtle pb-3">
          <h3 className="text-body font-semibold text-fg-primary">{t.settings.tutorVoiceHeading}</h3>
        </div>
        {engines.data?.mode === "online" ? <VoiceChoice characterId={character?.id} /> : null}
        <EngineStatusStrip status={engines.data} retry={() => void engines.refetch()} checking={engines.isFetching} />
        {engines.isError ? <Problem error={engines.error} onRetry={() => void engines.refetch()} /> : null}
        <div className="max-w-sm">
          <Field label={t.settings.tutorVoiceScope}>
            <Select
              aria-label={t.settings.tutorVoiceScope}
              options={scopeOptions}
              value={target}
              onValueChange={setSelected}
            />
          </Field>
        </div>
        <VoiceEditor
          key={editorKey}
          target={target}
          initial={initial}
          character={character}
          settings={settings.data}
          enginesStatus={engines.data}
        />
      </Card>

      <SoundCuesCard />
    </div>
  );
}

function RecognitionCards() {
  const copy = t.voiceSettings;
  const runtime = useRuntimeStatus();
  const offline = runtime.data?.mode === "offline";
  const queries = useQueryClient();
  const settings = useQuery({
    queryKey: sttSettingsKey,
    queryFn: async () => bodyOf(await api.GET("/api/v2/voice/stt")),
  });
  const save = useMutation({
    mutationFn: async (body: { engine: "openai_compat" | "local_sherpa"; download_model?: boolean }) =>
      bodyOf(await api.PUT("/api/v2/voice/stt", { body: { ...body, download_model: body.download_model ?? false } })),
    onSuccess(result) {
      queries.setQueryData(sttSettingsKey, result);
      void queries.invalidateQueries({ queryKey: voiceStatusKey });
    },
  });

  if (settings.isPending) return <Loading />;
  if (settings.isError) return <Problem error={settings.error} onRetry={() => void settings.refetch()} />;
  const current = settings.data;
  const local = current.engine === "local_sherpa";
  const size = String(Math.round((current.download_bytes ?? 163_000_000) / 1_000_000));

  return (
    <Card padding="lg" className="grid gap-4">
      <div className="grid gap-1 border-b border-line-subtle pb-3">
        <h3 className="text-body font-semibold text-fg-primary">{copy.recognition}</h3>
        <p className="text-ui text-fg-secondary">
          {copy.recognitionSelected.replace("{engine}", local ? copy.recognitionLocal : copy.recognitionOnline)}
        </p>
      </div>

      <div className="grid gap-3 sm:grid-cols-2">
        {!offline ? <div
          className={clsx(
            "grid content-between gap-3 rounded-lg border p-4",
            !local ? "border-accent bg-accent-soft/35" : "border-line-subtle bg-surface-page",
          )}
        >
          <div className="grid gap-1.5">
            <div className="flex items-center justify-between gap-2">
              <strong className="text-body font-semibold text-fg-primary">
                {t.settings.voiceCardOnline}
              </strong>
              {!local ? <Badge tone="ok">{t.settings.voiceActive}</Badge> : null}
            </div>
            <p className="text-ui text-fg-secondary">{t.settings.voiceCardOnlineHint}</p>
          </div>
          {local ? (
            <div>
              <Button
                variant="secondary"
                size="sm"
                pending={save.isPending && save.variables?.engine === "openai_compat"}
                onClick={() => save.mutate({ engine: "openai_compat" })}
              >
                {t.settings.voiceUseThis}
              </Button>
            </div>
          ) : null}
        </div> : null}

        <div
          className={clsx(
            "grid content-between gap-3 rounded-lg border p-4",
            local ? "border-accent bg-accent-soft/35" : "border-line-subtle bg-surface-page",
          )}
        >
          <div className="grid gap-1.5">
            <div className="flex items-center justify-between gap-2">
              <strong className="text-body font-semibold text-fg-primary">
                {t.settings.voiceCardOffline}
              </strong>
              {local ? <Badge tone="ok">{t.settings.voiceActive}</Badge> : null}
            </div>
            <p className="text-ui text-fg-secondary">
              {t.settings.voiceCardOfflineHint.replace("{size}", size)}{" "}
              <a
                href={current.license_url}
                target="_blank"
                rel="noreferrer"
                className="font-medium text-accent-strong underline underline-offset-2"
              >
                {copy.recognitionLicense}
              </a>
            </p>
          </div>
          <div>
            {offline && !current.local_model_available ? (
              <p className="text-caption text-fg-secondary">{t.runtimeMode.offlineSttMissing}</p>
            ) : !offline && (!local || !current.local_model_available) ? (
              <Button
                variant="secondary"
                size="sm"
                disabled={!current.local_runtime_available}
                pending={save.isPending && save.variables?.engine === "local_sherpa"}
                onClick={() =>
                  save.mutate({ engine: "local_sherpa", download_model: !current.local_model_available })
                }
              >
                {current.local_model_available
                  ? t.settings.voiceUseThis
                  : copy.recognitionDownload.replace("{size}", size)}
              </Button>
            ) : null}
          </div>
        </div>
      </div>

      {save.isPending && save.variables?.download_model ? (
        <p className="text-ui text-accent-strong" role="status">
          {copy.recognitionInstalling}
        </p>
      ) : null}
      {save.isError ? <Problem error={new Error(copy.recognitionFailed)} /> : null}

      <details
        data-advanced="true"
        className="rounded-md border border-line-subtle bg-surface-page px-4 py-3"
      >
        <summary className="cursor-pointer select-none text-ui font-medium text-fg-secondary">
          {t.settings.voiceTroubleshoot}
        </summary>
        <div className="mt-2 grid gap-2 text-caption text-fg-secondary">
          <p>{copy.recognitionRuntime}</p>
          <code className="block overflow-x-auto rounded-sm bg-surface-sunken px-3 py-2 text-fg-primary">
            python -m pip install -r services/api/requirements-local-stt.txt
          </code>
        </div>
      </details>
    </Card>
  );
}

function MicrophoneTestCard() {
  const status = useQuery({
    queryKey: voiceStatusKey,
    queryFn: async () => bodyOf(await api.GET("/api/v2/voice/status")),
  });
  const capture = useRef(new MicrophoneCapture());
  const frames = useRef<ArrayBuffer[]>([]);
  const frameCount = useRef(0);
  const [recording, setRecording] = useState(false);
  const [level, setLevel] = useState(0);
  const [result, setResult] = useState("");
  const [error, setError] = useState<unknown>();
  const [micErrKind, setMicErrKind] = useState<MicrophoneErrorKind | null>(null);
  const [helpOpen, setHelpOpen] = useState(false);

  useEffect(() => {
    const cap = capture.current;
    return () => {
      void cap.dispose();
    };
  }, []);

  async function start() {
    setError(undefined);
    setMicErrKind(null);
    setResult("");
    frames.current = [];
    frameCount.current = 0;
    try {
      await capture.current.start((frame) => {
        if (frames.current.length < 3000) frames.current.push(frame.pcm16);
        frameCount.current += 1;
        if (frameCount.current % 4 === 0) setLevel(frame.level);
      });
      setRecording(true);
    } catch (reason) {
      setMicErrKind(classifyMicrophoneError(reason));
    }
  }

  async function stop() {
    await capture.current.stop();
    setRecording(false);
    setLevel(0);
    try {
      const body = new Blob(
        frames.current.map((frame) => new Uint8Array(frame)),
        { type: "audio/pcm" },
      );
      const response = await browserApiFetch("/api/v2/voice/microphone-test", { method: "POST", body });
      const payload = (await response.json()) as {
        accepted?: boolean;
        text?: string;
        discard_reason?: string;
      };
      if (!response.ok) throw new Error(t.common.error);
      const discard = payload.discard_reason as keyof typeof t.voiceSettings.discard;
      setResult(
        payload.accepted
          ? (payload.text ?? "")
          : (t.voiceSettings.discard[discard] ?? t.voiceSettings.noSpeech),
      );
    } catch (reason) {
      setError(reason);
    } finally {
      frames.current = [];
    }
  }

  return (
    <Card padding="lg" className="grid gap-4">
      <div className="grid gap-1 border-b border-line-subtle pb-3">
        <h3 className="text-body font-semibold text-fg-primary">{t.voiceSettings.microphone}</h3>
        <RuntimeDataNotice roles={["stt"]} />
      </div>

      <div className="grid max-w-md gap-3">
        <LevelMeter
          value={recording ? Math.min(1, level * 4) : 0}
          label={t.voiceSettings.level}
        />
        <div className="flex flex-wrap items-center gap-3">
          <Button
            variant={recording ? "primary" : "secondary"}
            disabled={!recording && !status.data?.stt_configured}
            leftIcon={recording ? <Square size={14} /> : <Mic size={15} />}
            onClick={() => void (recording ? stop() : start())}
          >
            {recording ? t.voiceSettings.finishTest : t.voiceSettings.startTest}
          </Button>
          {recording ? (
            <span className="text-ui text-accent-strong" role="status">
              {t.voiceSettings.speakNow}
            </span>
          ) : null}
        </div>
      </div>

      {status.data && !status.data.stt_configured ? (
        <p className="text-ui text-fg-secondary">{t.voiceSettings.recognitionNotReady}</p>
      ) : null}
      {status.isError ? <Problem error={status.error} onRetry={() => void status.refetch()} /> : null}
      {result ? (
        <p className="rounded-md border border-line-subtle bg-accent-soft/40 px-3.5 py-2.5 text-ui text-fg-primary" role="status">
          {result}
        </p>
      ) : null}
      {micErrKind ? (
        <div role="alert" className="flex flex-wrap items-center justify-between gap-2 rounded-md border border-warn/30 bg-warn-soft p-3 text-ui text-warn-text">
          <span>
            {micErrKind === "permission_denied"
              ? t.classroom.micDeniedBody
              : micErrKind === "not_found"
                ? t.classroom.micNotFoundBody
                : t.classroom.micOtherBody}
          </span>
          {micErrKind === "permission_denied" ? (
            <Button variant="secondary" size="sm" onClick={() => setHelpOpen(true)}>
              {t.classroom.micHelpButton}
            </Button>
          ) : null}
        </div>
      ) : null}
      {error ? <Problem error={error} /> : null}

      <Dialog
        open={helpOpen}
        onOpenChange={setHelpOpen}
        title={t.classroom.micHelpTitle}
        description={t.classroom.micDeniedBody}
        size="sm"
        closeLabel={t.classroom.close}
      >
        <ol className="m-0 grid list-none gap-2.5 p-0 text-ui text-fg-primary">
          <li>{t.classroom.micHelpStep1}</li>
          <li>{t.classroom.micHelpStep2}</li>
          <li>{t.classroom.micHelpStep3}</li>
        </ol>
      </Dialog>
    </Card>
  );
}

export function MicAndRecognitionSection() {
  return (
    <div className="grid gap-5">
      <MicrophoneTestCard />
      <RecognitionCards />
    </div>
  );
}
