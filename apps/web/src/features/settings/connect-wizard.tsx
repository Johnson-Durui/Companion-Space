import { useRef, useState, type FormEvent } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import clsx from "clsx";
import {
  api,
  bodyOf,
  connectionsKey,
  errorCodeOf,
  fetchConnections,
  fetchRoles,
  publicMessage,
  rolesKey,
  voiceStatusKey,
} from "../../app/api";
import { Loading, Problem } from "../../app/ui";
import {
  ArrowLeft,
  ArrowUpRight,
  Badge,
  Button,
  Card,
  Checkbox,
  CheckCircle2,
  Dialog,
  Field,
  RefreshCw,
  SecretInput,
  SegmentedControl,
  Select,
  Spinner,
  Stepper,
  TextInput,
  XCircle,
  toast,
} from "../../ui";
import t from "../../locales/zh-CN.json";
import {
  LOCAL_CLI_ADAPTERS,
  NO_KEY_ADAPTERS,
  localAiCopy,
  probeUnsavedModels,
  type LocalRoleKey,
  type ProbeModelsResponse,
} from "./local-ai-copy";
import { CliErrorFixNotice, LocalAiDetector } from "./local-ai-detector";
import { useReadiness } from "./use-readiness";
import { runtimeStatusKey } from "./use-runtime-status";

const copy = t.connectWizard;
const CAP_KEYS = ["live", "analysis", "checker", "vision", "stt"] as const;
type Work = (typeof CAP_KEYS)[number];

type FilterMode = "free" | "fast" | "all";
type WizardStep = 1 | 2 | 3 | 4;

async function fetchPresets() {
  return bodyOf(await api.GET("/api/v2/providers/presets"));
}

type Preset = Awaited<ReturnType<typeof fetchPresets>>[number] & {
  requires_base_url?: boolean;
};
type RoleTestEntry = {
  role: string;
  ok: boolean;
  code?: string | null;
  latency_ms?: number | null;
  left_out?: string[];
};

const FREE_BASES = ["https://open.bigmodel.cn/", "https://api.siliconflow.cn/"];
const FAST_BASES = ["https://api.deepseek.com", "https://dashscope.aliyuncs.com/"];

function presetHasCap(preset: Preset, cap: (typeof CAP_KEYS)[number]): boolean {
  if (!preset.models.live && preset.id !== "moonshot") {
    // Local runtimes (Ollama / LM Studio / local-server) unlock live/analysis/checker/vision once a model is chosen
    if (!preset.requires_api_key && preset.id !== "custom") {
      return cap !== "stt";
    }
  }
  if (cap === "checker") return Boolean(preset.models.checker || preset.models.analysis);
  return Boolean(preset.models[cap]);
}

function isLocalSubscriptionPreset(preset: Preset): boolean {
  return !preset.requires_api_key && Boolean(preset.models.live);
}

function isZeroKeyLocalRuntime(preset: Preset): boolean {
  return !preset.requires_api_key && !preset.models.live && preset.id !== "custom";
}

function presetRequiresBaseUrl(preset: Preset): boolean {
  if (typeof preset.requires_base_url === "boolean") return preset.requires_base_url;
  return !LOCAL_CLI_ADAPTERS.has(preset.adapter);
}

function isFreePreset(preset: Preset): boolean {
  return (
    isLocalSubscriptionPreset(preset) ||
    isZeroKeyLocalRuntime(preset) ||
    FREE_BASES.some((prefix) => preset.base_url?.startsWith(prefix)) ||
    preset.free_tier_note.includes("免费")
  );
}

/** What a model refused. The app leaves it out from then on, and the learner should know. */
export function leftOutBy(results: RoleTestEntry[]): string[] {
  return results.filter((entry) => entry.left_out?.length).map((entry) =>
    t.settings.leftOut
      .replace("{role}", t.roles[entry.role as keyof typeof t.roles] ?? entry.role)
      .replace("{settings}", entry.left_out!.join("、")));
}

export interface ConnectWizardProps {
  onComplete?: () => void;
  onSkip?: () => void;
  skipLabel?: string;
  doneLabel?: string;
}

export function ConnectWizard({
  onComplete,
  onSkip,
  skipLabel,
  doneLabel = copy.done,
}: ConnectWizardProps) {
  const queries = useQueryClient();
  const presets = useQuery({ queryKey: ["presets"], queryFn: fetchPresets });
  const readiness = useReadiness();
  const roles = useQuery({ queryKey: rolesKey, queryFn: fetchRoles });
  const connections = useQuery({ queryKey: connectionsKey, queryFn: fetchConnections });

  const [step, setStep] = useState<WizardStep>(1);
  const [filter, setFilter] = useState<FilterMode>("free");
  const [selectedId, setSelectedId] = useState<string>("");
  const [apiKey, setApiKey] = useState("");
  const [label, setLabel] = useState("");
  const [baseUrl, setBaseUrl] = useState("");
  const [selectedModel, setSelectedModel] = useState("");
  const [modelPicked, setModelPicked] = useState(false);
  const [chosenWork, setChosenWork] = useState<Partial<Record<Work, boolean>>>({});
  const [probedData, setProbedData] = useState<ProbeModelsResponse | null>(null);
  const [testResults, setTestResults] = useState<RoleTestEntry[]>([]);
  const [testError, setTestError] = useState<unknown>(null);
  const cancelRef = useRef<AbortController | null>(null);

  const allPresets = presets.data ?? [];
  const filteredPresets =
    filter === "free"
      ? allPresets.filter(isFreePreset)
      : filter === "fast"
        ? allPresets.filter((entry) => FAST_BASES.some((prefix) => entry.base_url?.startsWith(prefix)))
        : allPresets;
  const visiblePresets = filteredPresets.length ? filteredPresets : allPresets;
  const chosenPreset =
    allPresets.find((entry) => entry.id === selectedId) ?? visiblePresets[0] ?? null;

  // A second service takes over only what the learner gives it. What nobody does yet is ticked beforehand.
  const inUse = roles.data ?? {};
  const asksForWork = Object.keys(inUse).length > 0;
  const anyModel = Boolean(chosenPreset && !chosenPreset.models.live && chosenPreset.id !== "moonshot");
  const possibleWork = chosenPreset
    ? CAP_KEYS.filter((cap) => (anyModel ? cap !== "stt" : presetHasCap(chosenPreset, cap)))
    : [];
  const doesWork = (cap: Work) => chosenWork[cap] ?? !inUse[cap];
  const nowDoneBy = (cap: Work) => {
    const services = Array.isArray(connections.data) ? connections.data : [];
    const service = services.find((entry) => entry.id === inUse[cap]?.connection_id);
    return service ? `${service.label} · ${inUse[cap]?.model}` : null;
  };

  const probeModels = useMutation({
    mutationFn: async () => {
      if (!chosenPreset) throw new Error("No provider selected");
      const needsUrl = presetRequiresBaseUrl(chosenPreset);
      const acceptsKey = !NO_KEY_ADAPTERS.has(chosenPreset.adapter);
      return probeUnsavedModels({
        preset_id: chosenPreset.id,
        base_url: needsUrl ? baseUrl.trim() || chosenPreset.base_url || null : null,
        api_key: acceptsKey ? apiKey.trim() : "",
      });
    },
    onSuccess: (res) => {
      setProbedData(res);
      const best = res.recommended_models.live ?? res.models[0] ?? "";
      if (best && !selectedModel.trim()) {
        setSelectedModel(best);
      }
    },
  });

  const saveAndTest = useMutation({
    mutationFn: async () => {
      if (!chosenPreset) throw new Error("No provider selected");
      const needsUrl = presetRequiresBaseUrl(chosenPreset);
      const acceptsKey = !NO_KEY_ADAPTERS.has(chosenPreset.adapter);
      const needsManualModel = !chosenPreset.models.live && chosenPreset.id !== "moonshot";

      const roleModels: Partial<Record<LocalRoleKey, string>> = {};
      const manualTrimmed = selectedModel.trim();
      if (needsManualModel && manualTrimmed) {
        roleModels.live = manualTrimmed;
        roleModels.analysis = manualTrimmed;
        const modelTags = probedData?.capabilities[manualTrimmed] ?? [];
        const visionPick = modelTags.includes("vision")
          ? manualTrimmed
          : probedData?.recommended_models.vision ?? (chosenWork.vision ? manualTrimmed : undefined);
        if (visionPick) {
          roleModels.vision = visionPick;
        }
        if (probedData?.recommended_models.checker && probedData.recommended_models.checker !== manualTrimmed) {
          roleModels.checker = probedData.recommended_models.checker;
        }
        if (probedData?.recommended_models.embedding) {
          roleModels.embedding = probedData.recommended_models.embedding;
        }
      } else if (!needsManualModel && manualTrimmed && modelPicked) {
        roleModels.live = manualTrimmed;
        roleModels.analysis = manualTrimmed;
        if (chosenPreset.models.vision) {
          roleModels.vision = manualTrimmed;
        }
      }

      const payload: Record<string, unknown> = {
        preset_id: chosenPreset.id,
        label: label.trim() || chosenPreset.label,
        base_url: needsUrl ? baseUrl.trim() || chosenPreset.base_url || null : null,
        api_key: acceptsKey ? apiKey.trim() : "",
      };
      if (Object.keys(roleModels).length > 0) {
        payload.role_models = roleModels;
      }
      if (asksForWork) {
        const offered: Partial<Record<LocalRoleKey, string | null>> = { ...chosenPreset.models, ...roleModels };
        payload.use_for = [
          ...possibleWork.filter(doesWork).filter((cap) => offered[cap] || (cap === "checker" && offered.analysis)),
          ...(offered.embedding && !inUse.embedding ? ["embedding"] : []),
        ];
      }

      const created = bodyOf(
        await api.POST("/api/v2/providers/connections", {
          body: payload as never,
        }),
      );
      await Promise.all([
        queries.invalidateQueries({ queryKey: connectionsKey }),
        queries.invalidateQueries({ queryKey: rolesKey }),
        queries.invalidateQueries({ queryKey: voiceStatusKey }),
        queries.invalidateQueries({ queryKey: runtimeStatusKey }),
      ]);

      setStep(3);
      setTestError(null);
      setTestResults([]);
      const controller = new AbortController();
      cancelRef.current = controller;
      try {
        const results = bodyOf(
          await api.POST("/api/v2/providers/connections/{connection_id}/test", {
            params: { path: { connection_id: created.id } },
            signal: controller.signal,
          }),
        );
        return results;
      } finally {
        cancelRef.current = null;
      }
    },
    onSuccess: (results) => {
      setApiKey("");
      setTestResults(results);
      toast.success(t.common.saved);
      const anyFailed = results.some((item) => !item.ok);
      if (!anyFailed) {
        setStep(4);
      }
    },
    onError: (error) => {
      if (error instanceof DOMException && error.name === "AbortError") {
        setStep(2);
        return;
      }
      setTestError(error);
    },
  });

  if (presets.isPending) return <Loading />;
  if (presets.isError) return <Problem error={presets.error} onRetry={() => void presets.refetch()} />;

  const wizardSteps = copy.steps.map((stepLabel, idx) => {
    const n = (idx + 1) as WizardStep;
    return {
      id: String(n),
      label: stepLabel,
      status: n < step ? ("done" as const) : n === step ? ("active" as const) : ("todo" as const),
    };
  });

  function choosePreset(preset: Preset) {
    setSelectedId(preset.id);
    setLabel(preset.label);
    setBaseUrl(preset.base_url ?? "");
    setApiKey("");
    setSelectedModel(preset.models.live ?? "");
    setModelPicked(false);
    setChosenWork({});
    setProbedData(null);
    probeModels.reset();
    saveAndTest.reset();
    setTestError(null);
    setTestResults([]);
    setStep(2);
  }

  function submitKey(event: FormEvent) {
    event.preventDefault();
    saveAndTest.mutate();
  }

  const missingLabels = [
    !readiness.canTeach ? copy.caps.live : null,
    !readiness.canAnalyze ? copy.caps.analysis : null,
  ].filter(Boolean);

  const needsManualModel = Boolean(
    chosenPreset && !chosenPreset.models.live && chosenPreset.id !== "moonshot",
  );
  const acceptsKey = Boolean(chosenPreset && !NO_KEY_ADAPTERS.has(chosenPreset.adapter));
  const needsUrl = Boolean(chosenPreset && presetRequiresBaseUrl(chosenPreset));
  const firstFailedCode =
    testResults.find((r) => !r.ok)?.code ?? errorCodeOf(testError) ?? errorCodeOf(saveAndTest.error);

  return (
    <div className="grid gap-5" data-testid="connect-wizard">
      <Stepper steps={wizardSteps} currentId={String(step)} compact aria-label={copy.title} />

      {step === 1 ? (
        <div className="grid gap-4">
          <LocalAiDetector
            compact
            onApplied={(results) => {
              setTestResults(results);
              setTestError(null);
              setStep(4);
            }}
          />

          <div className="flex flex-wrap items-center justify-between gap-3">
            <SegmentedControl<FilterMode>
              aria-label={copy.title}
              value={filter}
              onValueChange={setFilter}
              options={[
                { value: "free", label: copy.filterFree },
                { value: "fast", label: copy.filterFast },
                { value: "all", label: copy.filterAll },
              ]}
            />
            {onSkip ? (
              <Button variant="ghost" onClick={onSkip}>
                {skipLabel ?? t.onboarding.connectLater}
              </Button>
            ) : null}
          </div>

          <div className="grid gap-2.5 sm:gap-3 sm:grid-cols-2">
            {visiblePresets.map((preset) => (
              <button
                key={preset.id}
                type="button"
                data-testid={`preset-card-${preset.id}`}
                onClick={() => choosePreset(preset)}
                className={clsx(
                  "grid min-h-12 gap-2.5 sm:gap-3 rounded-lg border border-line-subtle bg-surface-card p-3.5 sm:p-4 text-left shadow-1",
                  "transition-[border-color,box-shadow,transform] duration-fast ease-out hover:border-accent hover:shadow-2 active:scale-[0.99]",
                )}
              >
                <div className="flex flex-wrap items-baseline justify-between gap-2">
                  <strong className="text-body font-semibold text-fg-primary">{preset.label}</strong>
                  <span className="flex flex-wrap items-center gap-2 text-caption">
                    {isLocalSubscriptionPreset(preset) ? (
                      <span className="font-semibold text-ok-text">{copy.localSubBadge}</span>
                    ) : isFreePreset(preset) ? (
                      <span className="font-semibold text-ok-text">{copy.freeBadge}</span>
                    ) : null}
                    {preset.cn_reachable ? (
                      <span className="text-fg-tertiary">{copy.cnBadge}</span>
                    ) : null}
                  </span>
                </div>
                <p className="text-ui text-fg-secondary">{preset.free_tier_note}</p>
                <div className="flex flex-wrap items-center gap-x-2 gap-y-0.5 border-t border-line-subtle/70 pt-2 text-caption">
                  {CAP_KEYS.map((cap, idx) => {
                    const supported = presetHasCap(preset, cap);
                    return (
                      <span key={cap} className="inline-flex items-center gap-2">
                        {idx > 0 ? <span aria-hidden="true" className="text-line-default">·</span> : null}
                        <span
                          className={clsx(
                            supported ? "font-medium text-fg-primary" : "text-fg-disabled",
                          )}
                        >
                          {copy.caps[cap]}
                        </span>
                      </span>
                    );
                  })}
                </div>
              </button>
            ))}
          </div>
        </div>
      ) : null}

      {step === 2 && chosenPreset ? (
        <form className="grid gap-4" onSubmit={submitKey}>
          <div className="flex items-center justify-between gap-2">
            <Button
              variant="ghost"
              size="sm"
              leftIcon={<ArrowLeft size={15} aria-hidden="true" />}
              onClick={() => setStep(1)}
            >
              {t.onboarding.back}
            </Button>
            <strong className="text-body font-semibold text-fg-primary">{chosenPreset.label}</strong>
          </div>

          <Card padding="md" data-key-guide="true" className="grid gap-3 bg-surface-sunken/50">
            <p className="text-ui font-semibold text-fg-primary">
              {chosenPreset.requires_api_key ? copy.guideTitle : copy.localGuideTitle}
            </p>
            <ol className="grid gap-1.5 pl-5 text-ui text-fg-secondary list-decimal">
              {(chosenPreset.key_guide?.length
                ? chosenPreset.key_guide
                : [copy.defaultGuide1, copy.defaultGuide2, copy.defaultGuide3]
              ).map((line, index) => (
                <li key={index}>{line}</li>
              ))}
            </ol>
            {chosenPreset.key_url ? (
              <div>
                <a
                  href={chosenPreset.key_url}
                  target="_blank"
                  rel="noreferrer"
                  className="inline-flex min-h-10 items-center gap-1.5 rounded-md border border-line-control bg-surface-card px-3.5 text-ui font-medium text-fg-primary hover:bg-surface-sunken"
                >
                  <span>{copy.openKeySite}</span>
                  <ArrowUpRight size={15} aria-hidden="true" />
                </a>
              </div>
            ) : null}
          </Card>

          {chosenPreset.requires_api_key ? (
            <Field label={copy.keyLabel} required>
              <SecretInput
                name="api_key"
                value={apiKey}
                onChange={(event) => setApiKey(event.target.value)}
                placeholder={copy.keyPlaceholder}
                showLabel={copy.showKey}
                hideLabel={copy.hideKey}
                required
              />
            </Field>
          ) : needsUrl ? (
            <div className="grid gap-3">
              <Field label={t.settings.baseUrl} required={!chosenPreset.base_url}>
                <TextInput
                  name="base_url"
                  type="url"
                  value={baseUrl}
                  onChange={(event) => setBaseUrl(event.target.value)}
                  placeholder={t.settings.customUrl}
                  required={!chosenPreset.base_url}
                />
              </Field>
              <p className="text-caption text-fg-secondary">{localAiCopy.optionalKeyHint}</p>
            </div>
          ) : (
            <p className="text-ui text-fg-secondary">{copy.noKeyNeeded}</p>
          )}

          {/* Model discovery & picker for presets without fixed model (Ollama / LM Studio / local-server / OpenRouter / custom) or CLI model switcher */}
          {needsManualModel || LOCAL_CLI_ADAPTERS.has(chosenPreset.adapter) ? (
            <div className="grid gap-2.5 rounded-md border border-line-subtle bg-surface-card p-3.5">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <span className="text-ui font-medium text-fg-primary">
                  {localAiCopy.pickModelLabel}
                </span>
                <Button
                  type="button"
                  variant="secondary"
                  size="sm"
                  leftIcon={<RefreshCw size={14} aria-hidden="true" />}
                  pending={probeModels.isPending}
                  onClick={() => probeModels.mutate()}
                  data-testid="wizard-probe-models-btn"
                >
                  {probeModels.isPending ? localAiCopy.probingModels : localAiCopy.probeModelsBtn}
                </Button>
              </div>

              {probedData && probedData.models.length > 0 ? (
                <Select
                  aria-label={localAiCopy.pickModelLabel}
                  value={selectedModel || probedData.models[0]}
                  options={probedData.models.map((m) => ({ value: m, label: m }))}
                  onValueChange={(model) => {
                    setSelectedModel(model);
                    setModelPicked(true);
                  }}
                />
              ) : null}

              {needsManualModel ? (
                <TextInput
                  name="model_id"
                  value={selectedModel}
                  onChange={(event) => setSelectedModel(event.target.value)}
                  placeholder={localAiCopy.pickModelPlaceholder}
                  required
                />
              ) : null}

              {probeModels.isError ? (
                <div className="grid gap-2">
                  <Problem error={probeModels.error} />
                  <CliErrorFixNotice
                    adapter={chosenPreset.adapter}
                    code={errorCodeOf(probeModels.error)}
                  />
                </div>
              ) : null}
            </div>
          ) : null}

          {asksForWork ? (
            <fieldset
              className="grid gap-2.5 rounded-md border border-line-subtle bg-surface-card p-3.5"
              data-testid="wizard-use-for"
            >
              <legend className="sr-only">{copy.useFor}</legend>
              <span aria-hidden="true" className="text-ui font-medium text-fg-primary">{copy.useFor}</span>
              <div className="grid gap-2 sm:grid-cols-2">
                {possibleWork.map((cap) => (
                  <Checkbox
                    key={cap}
                    name={`use_for_${cap}`}
                    label={copy.caps[cap]}
                    description={nowDoneBy(cap)
                      ? copy.nowDoneBy.replace("{service}", nowDoneBy(cap) ?? "")
                      : copy.nobodyYet}
                    checked={doesWork(cap)}
                    onChange={(event) => {
                      const { checked } = event.currentTarget;
                      setChosenWork((current) => ({ ...current, [cap]: checked }));
                    }}
                  />
                ))}
              </div>
              {possibleWork.some(doesWork) ? null : (
                <p className="text-caption text-fg-secondary" role="status">{copy.savedForLater}</p>
              )}
            </fieldset>
          ) : null}

          <details className="rounded-md border border-line-subtle bg-surface-card px-4 py-3">
            <summary className="cursor-pointer text-ui font-medium text-fg-secondary select-none">
              {copy.advanced}
            </summary>
            <div className="mt-3 grid gap-3 sm:grid-cols-2">
              <Field label={t.settings.name}>
                <TextInput
                  value={label}
                  onChange={(event) => setLabel(event.target.value)}
                  maxLength={120}
                />
              </Field>
              {needsUrl && chosenPreset.requires_api_key ? (
                <Field label={t.settings.baseUrl}>
                  <TextInput
                    type="url"
                    value={baseUrl}
                    onChange={(event) => setBaseUrl(event.target.value)}
                    placeholder={t.settings.customUrl}
                    required={!chosenPreset.base_url}
                  />
                </Field>
              ) : null}
              {!chosenPreset.requires_api_key && acceptsKey ? (
                <Field label={t.settings.apiKey}>
                  <SecretInput
                    name="api_key_optional"
                    value={apiKey}
                    onChange={(event) => setApiKey(event.target.value)}
                    placeholder={copy.keyPlaceholder}
                    showLabel={copy.showKey}
                    hideLabel={copy.hideKey}
                  />
                </Field>
              ) : null}
            </div>
          </details>

          <p className="text-caption text-fg-tertiary">{copy.testingNotice}</p>

          {saveAndTest.isError && step === 2 ? (
            <div className="grid gap-2">
              <Problem error={saveAndTest.error} />
              <CliErrorFixNotice
                adapter={chosenPreset.adapter}
                code={errorCodeOf(saveAndTest.error)}
              />
            </div>
          ) : null}

          <div className="flex flex-wrap items-center justify-end gap-2.5 sm:gap-3">
            {onSkip ? (
              <Button variant="ghost" className="min-h-11 sm:min-h-10" onClick={onSkip}>
                {skipLabel ?? t.onboarding.connectLater}
              </Button>
            ) : null}
            <Button
              type="submit"
              variant="primary"
              className="w-full sm:w-auto min-h-11 sm:min-h-10"
              pending={saveAndTest.isPending}
              disabled={
                (chosenPreset.requires_api_key && !apiKey.trim()) ||
                (needsManualModel && !selectedModel.trim())
              }
            >
              {copy.saveAndTest}
            </Button>
          </div>
        </form>
      ) : null}

      {step === 3 && chosenPreset ? (
        <Card padding="lg" className="grid gap-4">
          <div className="flex items-center gap-3">
            {saveAndTest.isPending ? <Spinner size={18} /> : null}
            <h3 className="text-title font-semibold text-fg-primary">{copy.testingTitle}</h3>
          </div>
          <p className="text-ui text-fg-secondary">{copy.testingNotice}</p>

          {testResults.length > 0 ? (
            <ul className="grid gap-2" aria-live="polite">
              {testResults.map((entry) => {
                const capLabel =
                  copy.caps[entry.role as keyof typeof copy.caps] ??
                  t.roles[entry.role as keyof typeof t.roles] ??
                  entry.role;
                const reason = !entry.ok
                  ? (publicMessage({ code: entry.code }) ?? t.common.error)
                  : "";
                return (
                  <li
                    key={entry.role}
                    className="flex items-center justify-between gap-3 rounded-md border border-line-subtle bg-surface-page px-3.5 py-2.5"
                  >
                    <span className="inline-flex items-center gap-2 text-ui font-medium text-fg-primary">
                      {entry.ok ? (
                        <CheckCircle2 size={17} className="text-ok" aria-hidden="true" />
                      ) : (
                        <XCircle size={17} className="text-danger" aria-hidden="true" />
                      )}
                      <span>{capLabel}</span>
                    </span>
                    <span className="text-caption text-fg-secondary">
                      {entry.ok ? copy.testPassed : reason || copy.testFailed}
                    </span>
                  </li>
                );
              })}
            </ul>
          ) : null}

          {testError ? <Problem error={testError} /> : null}
          {firstFailedCode ? (
            <CliErrorFixNotice adapter={chosenPreset.adapter} code={firstFailedCode} />
          ) : null}

          <div className="flex flex-wrap items-center justify-end gap-3">
            {saveAndTest.isPending ? (
              <Button
                variant="secondary"
                onClick={() => {
                  cancelRef.current?.abort();
                }}
              >
                {copy.cancelTest}
              </Button>
            ) : (
              <>
                <Button variant="secondary" onClick={() => setStep(2)}>
                  {chosenPreset.requires_api_key ? copy.checkKey : copy.checkSetup}
                </Button>
                <Button variant="primary" onClick={() => setStep(4)}>
                  {t.onboarding.continue}
                </Button>
              </>
            )}
          </div>
        </Card>
      ) : null}

      {step === 4 ? (
        <Card padding="lg" className="grid gap-4">
          <div className="grid gap-0.5">
            <h3 className="text-title font-semibold text-fg-primary">
              {readiness.readyForLessons ? copy.readyTitle : copy.partialTitle}
            </h3>
            <p className="text-ui text-fg-secondary">
              {readiness.readyForLessons
                ? copy.readyHint
                : copy.partialMissing.replace("{items}", missingLabels.join("、"))}
            </p>
          </div>

          <div className="flex flex-wrap gap-2">
            {(
              [
                ["live", readiness.canTeach],
                ["analysis", readiness.canAnalyze],
                ["checker", readiness.checkerSource === "assigned"],
                ["vision", readiness.canSeeImages],
                ["stt", readiness.canUseVoice],
              ] as const
            ).map(([cap, configured]) => {
              const result = testResults.find((entry) => entry.role === cap);
              const state = cap === "checker" && readiness.checkerSource === "analysis_fallback"
                ? "analysis_fallback"
                : result ? result.ok ? "tested" : "failed" : configured ? "configured" : "missing";
              return (
                <Badge key={cap} tone={state === "tested" ? "ok" : state === "failed" ? "warn" : "neutral"}>
                  {copy.caps[cap]} · {t.runtimeMode[state]}
                </Badge>
              );
            })}
          </div>
          {leftOutBy(testResults).map((line) => (
            <p key={line} className="text-caption text-fg-secondary">{line}</p>
          ))}
          {testError ? <Problem error={testError} /> : null}

          <div className="flex flex-wrap items-center justify-end gap-3 pt-2">
            {!readiness.readyForLessons ? (
              <Button variant="secondary" onClick={() => setStep(1)}>
                {copy.selectProvider}
              </Button>
            ) : null}
            <Button variant="primary" onClick={() => onComplete?.()}>
              {doneLabel}
            </Button>
          </div>
        </Card>
      ) : null}
    </div>
  );
}

export function ConnectWizardDialog({
  open,
  onOpenChange,
  onConnected,
}: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  onConnected?: () => void;
}) {
  return (
    <Dialog open={open} onOpenChange={onOpenChange} title={copy.title} size="lg">
      <ConnectWizard
        onComplete={() => {
          onConnected?.();
          onOpenChange(false);
        }}
        onSkip={() => onOpenChange(false)}
        skipLabel={t.common.cancel}
      />
    </Dialog>
  );
}
