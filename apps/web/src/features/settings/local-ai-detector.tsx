import { useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import {
  connectionsKey,
  errorCodeOf,
  publicMessage,
  rolesKey,
  voiceStatusKey,
} from "../../app/api";
import { Problem } from "../../app/ui";
import {
  ArrowUpRight,
  Badge,
  Button,
  Card,
  Check,
  CheckCircle2,
  Checkbox,
  Copy,
  Field,
  FolderOpen,
  RefreshCw,
  Select,
  Sparkles,
  Spinner,
  TextInput,
  XCircle,
  toast,
} from "../../ui";
import t from "../../locales/zh-CN.json";
import {
  ADAPTER_LOGIN_COMMANDS,
  fetchLocalEnvironmentScan,
  localAiCopy,
  quickConnectLocal,
  updateLocalCliPaths,
  type LocalCliDiagnostic,
  type LocalCliId,
  type LocalEnvironmentScanResponse,
  type LocalRoleKey,
  type LocalRoleTestResult,
  type LocalRuntimeDiagnostic,
  type QuickConnectSlotInput,
} from "./local-ai-copy";
import { runtimeStatusKey } from "./use-runtime-status";

function CopyCommandChip({ command }: { command: string }) {
  const [copied, setCopied] = useState(false);

  async function handleCopy() {
    try {
      await navigator.clipboard?.writeText(command);
      setCopied(true);
      setTimeout(() => setCopied(false), 1800);
    } catch {
      setCopied(false);
    }
  }

  return (
    <div className="flex flex-wrap items-center justify-between gap-2 rounded-md border border-line-subtle bg-surface-sunken px-3 py-1.5">
      <code className="break-all font-mono text-caption text-fg-primary">{command}</code>
      <Button
        type="button"
        variant="ghost"
        size="sm"
        leftIcon={copied ? <Check size={14} aria-hidden="true" /> : <Copy size={14} aria-hidden="true" />}
        onClick={() => void handleCopy()}
      >
        {copied ? localAiCopy.copied : localAiCopy.copyCommand}
      </Button>
    </div>
  );
}

export function CliErrorFixNotice({
  adapter,
  code,
  onOpenScanner,
}: {
  adapter?: string | null;
  code?: string | null;
  onOpenScanner?: () => void;
}) {
  if (!adapter || !code) return null;
  const info = ADAPTER_LOGIN_COMMANDS[adapter];
  if (!info) return null;

  if (code === "provider_cli_not_logged_in" || code === "provider_authentication_failed") {
    return (
      <div
        role="region"
        aria-label={localAiCopy.fixLoginTitle}
        data-testid="cli-error-fix-notice"
        className="grid gap-2 rounded-md border border-warn/40 bg-warn-soft px-3.5 py-2.5 text-caption text-fg-primary"
      >
        <strong className="font-semibold">{localAiCopy.fixLoginTitle}</strong>
        <CopyCommandChip command={info.loginCmd} />
      </div>
    );
  }

  if (code === "provider_unavailable") {
    return (
      <div
        role="region"
        aria-label={localAiCopy.fixUnavailableTitle}
        data-testid="cli-error-fix-notice"
        className="grid gap-2 rounded-md border border-warn/40 bg-warn-soft px-3.5 py-2.5 text-caption text-fg-primary"
      >
        <div className="flex flex-wrap items-center justify-between gap-2">
          <strong className="font-semibold">{localAiCopy.fixUnavailableTitle}</strong>
          {onOpenScanner ? (
            <Button type="button" variant="secondary" size="sm" onClick={onOpenScanner}>
              {localAiCopy.editPathToggle}
            </Button>
          ) : null}
        </div>
        <CopyCommandChip command={info.installCmd} />
      </div>
    );
  }

  if (code === "provider_configuration_error") {
    return (
      <p
        role="status"
        data-testid="cli-error-fix-notice"
        className="rounded-md border border-warn/40 bg-warn-soft px-3.5 py-2 text-caption text-fg-primary"
      >
        {localAiCopy.fixModelTitle}
      </p>
    );
  }

  return null;
}

function buildSlotsForCli(
  cli: LocalCliDiagnostic,
  chosenModel: string,
): Partial<Record<LocalRoleKey, QuickConnectSlotInput>> {
  const model = chosenModel.trim() || cli.recommended_models.live || cli.models[0] || "";
  if (!model) return {};
  const analysisModel =
    chosenModel.trim() || cli.recommended_models.analysis || model;
  const visionModel = chosenModel.trim() || cli.recommended_models.vision || model;
  const slots: Partial<Record<LocalRoleKey, QuickConnectSlotInput>> = {
    live: { preset_id: cli.preset_id, model, label: cli.label },
    analysis: { preset_id: cli.preset_id, model: analysisModel, label: cli.label },
    vision: { preset_id: cli.preset_id, model: visionModel, label: cli.label },
  };
  const checkerCandidate = cli.models.find((m) => m !== analysisModel);
  if (checkerCandidate) {
    slots.checker = { preset_id: cli.preset_id, model: checkerCandidate, label: cli.label };
  }
  return slots;
}

function buildSlotsForRuntime(
  rt: LocalRuntimeDiagnostic,
  chosenModel: string,
): Partial<Record<LocalRoleKey, QuickConnectSlotInput>> {
  const chatModels = rt.models.filter((m) => m.capabilities.includes("chat"));
  const primary = chosenModel.trim() || rt.recommended_models.live || chatModels[0]?.id || "";
  const slots: Partial<Record<LocalRoleKey, QuickConnectSlotInput>> = {};
  if (primary) {
    slots.live = { preset_id: rt.preset_id, base_url: rt.base_url, model: primary, label: rt.label };
    slots.analysis = {
      preset_id: rt.preset_id,
      base_url: rt.base_url,
      model: chosenModel.trim() || rt.recommended_models.analysis || primary,
      label: rt.label,
    };
    const distinctChecker = chatModels.find((m) => m.id !== slots.analysis?.model)?.id;
    if (distinctChecker) {
      slots.checker = {
        preset_id: rt.preset_id,
        base_url: rt.base_url,
        model: distinctChecker,
        label: rt.label,
      };
    }
  }
  const chosenMeta = rt.models.find((m) => m.id === primary);
  const visionModel =
    (chosenMeta?.capabilities.includes("vision") ? primary : null) ??
    rt.recommended_models.vision ??
    null;
  if (visionModel) {
    slots.vision = { preset_id: rt.preset_id, base_url: rt.base_url, model: visionModel, label: rt.label };
  }
  if (rt.recommended_models.embedding) {
    slots.embedding = {
      preset_id: rt.preset_id,
      base_url: rt.base_url,
      model: rt.recommended_models.embedding,
      label: rt.label,
    };
  }
  return slots;
}

export interface LocalAiDetectorProps {
  compact?: boolean;
  onApplied?: (results: LocalRoleTestResult[]) => void;
}

export function LocalAiDetector({ compact = false, onApplied }: LocalAiDetectorProps) {
  const queries = useQueryClient();
  const [scanData, setScanData] = useState<LocalEnvironmentScanResponse | null>(null);
  const [overwriteRoles, setOverwriteRoles] = useState(true);
  const [selectedCliModels, setSelectedCliModels] = useState<Partial<Record<LocalCliId, string>>>({});
  const [selectedRuntimeModels, setSelectedRuntimeModels] = useState<Record<string, string>>({});
  const [editingPathFor, setEditingPathFor] = useState<LocalCliId | null>(null);
  const [pathDraft, setPathDraft] = useState("");
  const [lastResults, setLastResults] = useState<LocalRoleTestResult[]>([]);

  const scanMutation = useMutation({
    mutationFn: () => fetchLocalEnvironmentScan(true),
    onSuccess: (data) => {
      setScanData(data);
    },
  });

  const savePathMutation = useMutation({
    mutationFn: async ({ cliId, path }: { cliId: LocalCliId; path: string | null }) => {
      await updateLocalCliPaths({ [cliId]: path });
      return fetchLocalEnvironmentScan(true);
    },
    onSuccess: (fresh) => {
      setScanData(fresh);
      setEditingPathFor(null);
      setPathDraft("");
      toast.success(t.common.saved);
    },
  });

  const connectMutation = useMutation({
    mutationFn: async (slots: Partial<Record<LocalRoleKey, QuickConnectSlotInput>>) =>
      quickConnectLocal({
        slots,
        overwrite_roles: overwriteRoles,
        run_test: true,
      }),
    onSuccess: async (res) => {
      setLastResults(res.test_results);
      await Promise.all([
        queries.invalidateQueries({ queryKey: connectionsKey }),
        queries.invalidateQueries({ queryKey: rolesKey }),
        queries.invalidateQueries({ queryKey: runtimeStatusKey }),
        queries.invalidateQueries({ queryKey: voiceStatusKey }),
      ]);
      toast.success(t.common.saved);
      const allOk = res.test_results.length > 0 && res.test_results.every((r) => r.ok);
      if (allOk) {
        onApplied?.(res.test_results);
      }
    },
  });

  function renderCliBadge(cli: LocalCliDiagnostic) {
    if (!cli.available_in_current_mode) {
      return <Badge tone="neutral">{localAiCopy.badgeOfflineBlocked}</Badge>;
    }
    if (cli.status_code === "vscode_shim_only") {
      return <Badge tone="warn">{localAiCopy.badgeShimOnly}</Badge>;
    }
    if (!cli.installed) {
      return <Badge tone="neutral">{localAiCopy.badgeNotInstalled}</Badge>;
    }
    if (cli.auth_state === "logged_in") {
      return <Badge tone="ok">{localAiCopy.badgeLoggedIn}</Badge>;
    }
    if (cli.auth_state === "logged_out") {
      return <Badge tone="warn">{localAiCopy.badgeLoggedOut}</Badge>;
    }
    return <Badge tone="info">{localAiCopy.badgeInstalled}</Badge>;
  }

  const planEntries = scanData
    ? (Object.entries(scanData.recommended_plan) as Array<[LocalRoleKey, NonNullable<LocalEnvironmentScanResponse["recommended_plan"][LocalRoleKey]>]>)
    : [];

  return (
    <Card
      padding={compact ? "md" : "lg"}
      className="grid gap-4 border-accent/30 bg-surface-card"
      data-testid="local-ai-detector"
    >
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="grid gap-0.5">
          <div className="flex flex-wrap items-center gap-2">
            <Sparkles size={16} className="text-accent-strong shrink-0" aria-hidden="true" />
            <h3 className="text-body font-semibold text-fg-primary">{localAiCopy.heading}</h3>
          </div>
          <p className="text-caption text-fg-secondary">{localAiCopy.subtitle}</p>
        </div>
        <Button
          type="button"
          variant={scanData ? "secondary" : "primary"}
          size="sm"
          className="w-full sm:w-auto min-h-11 sm:min-h-9"
          leftIcon={<RefreshCw size={15} aria-hidden="true" />}
          pending={scanMutation.isPending}
          onClick={() => scanMutation.mutate()}
          data-testid="scan-local-ai-btn"
        >
          {scanData ? localAiCopy.rescanButton : localAiCopy.scanButton}
        </Button>
      </div>

      {scanMutation.isPending && !scanData ? (
        <div className="flex items-center gap-2.5 py-2 text-ui text-fg-secondary" role="status">
          <Spinner size={16} />
          <span>{localAiCopy.scanning}</span>
        </div>
      ) : null}

      {scanMutation.isError ? (
        <Problem error={scanMutation.error} onRetry={() => scanMutation.mutate()} />
      ) : null}

      {scanData ? (
        <div className="grid gap-4" data-testid="local-ai-scan-results">
          {/* Recommended One-Click Plan */}
          {planEntries.length > 0 ? (
            <div
              className="grid gap-3 rounded-lg border border-accent/40 bg-accent-soft/35 p-3.5 sm:p-4"
              data-testid="local-ai-recommended-banner"
            >
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="grid gap-0.5">
                  <div className="flex flex-wrap items-center gap-2">
                    <strong className="text-ui font-semibold text-fg-primary">
                      {localAiCopy.recommendedTitle}
                    </strong>
                    {scanData.independent_checker_ready ? (
                      <Badge tone="ok">{localAiCopy.independentCheckerBadge}</Badge>
                    ) : null}
                  </div>
                  <p className="text-caption text-fg-secondary">{localAiCopy.recommendedHint}</p>
                </div>
                <Button
                  type="button"
                  variant="primary"
                  size="sm"
                  className="w-full sm:w-auto min-h-11 sm:min-h-9"
                  pending={connectMutation.isPending}
                  onClick={() => {
                    const slots: Partial<Record<LocalRoleKey, QuickConnectSlotInput>> = {};
                    for (const [role, slot] of planEntries) {
                      slots[role] = {
                        preset_id: slot.preset_id,
                        model: slot.model,
                        base_url: slot.base_url,
                        label: slot.label,
                      };
                    }
                    connectMutation.mutate(slots);
                  }}
                  data-testid="quick-connect-recommended-btn"
                >
                  {connectMutation.isPending ? localAiCopy.applying : localAiCopy.applyAndTest}
                </Button>
              </div>

              <div className="flex flex-wrap gap-1.5">
                {planEntries.map(([role, slot]) => {
                  const roleName =
                    t.runtimeMode.labels[role as keyof typeof t.runtimeMode.labels] ?? role;
                  return (
                    <span
                      key={role}
                      className="inline-flex items-center gap-1 rounded-md border border-line-subtle bg-surface-card px-2.5 py-1 text-caption text-fg-primary"
                    >
                      <strong className="font-semibold">{roleName}</strong>
                      <span className="text-fg-secondary">· {slot.label} ({slot.model})</span>
                    </span>
                  );
                })}
              </div>

              <Checkbox
                checked={overwriteRoles}
                onChange={(e) => setOverwriteRoles(e.target.checked)}
                label={localAiCopy.overwriteLabel}
              />
            </div>
          ) : null}

          {/* Live Test Results from Quick Connect */}
          {lastResults.length > 0 ? (
            <ul className="grid gap-2" data-testid="local-quick-test-results" aria-live="polite">
              {lastResults.map((entry) => {
                const roleName =
                  t.runtimeMode.labels[entry.role as keyof typeof t.runtimeMode.labels] ?? entry.role;
                const failReason = !entry.ok
                  ? (publicMessage({ code: entry.code, message: entry.message }) ?? t.common.error)
                  : "";
                return (
                  <li
                    key={entry.role}
                    className="flex flex-wrap items-center justify-between gap-2 rounded-md border border-line-subtle bg-surface-page px-3 py-2 text-caption"
                  >
                    <span className="inline-flex items-center gap-2 font-medium text-fg-primary">
                      {entry.ok ? (
                        <CheckCircle2 size={15} className="text-ok shrink-0" aria-hidden="true" />
                      ) : (
                        <XCircle size={15} className="text-danger shrink-0" aria-hidden="true" />
                      )}
                      <span>{roleName}</span>
                    </span>
                    <span className="text-fg-secondary">
                      {entry.ok
                        ? `${t.connectWizard.testPassed} · ${Math.round(entry.latency_ms)} ms`
                        : failReason}
                    </span>
                  </li>
                );
              })}
            </ul>
          ) : null}

          {connectMutation.isError ? (
            <div className="grid gap-2">
              <Problem error={connectMutation.error} />
              <CliErrorFixNotice
                adapter={planEntries[0]?.[1]?.adapter}
                code={errorCodeOf(connectMutation.error)}
              />
            </div>
          ) : null}

          {/* CLI Subscriptions Section */}
          <div className="grid gap-2.5">
            <h4 className="text-caption font-semibold uppercase tracking-wide text-fg-secondary">
              {localAiCopy.cliSectionTitle}
            </h4>
            <div className="grid gap-2.5 sm:grid-cols-2">
              {scanData.cli_subscriptions.map((cli) => {
                const chosenModel =
                  selectedCliModels[cli.cli_id] ??
                  cli.recommended_models.live ??
                  cli.models[0] ??
                  "";
                const isEditingPath = editingPathFor === cli.cli_id;
                const canConnect =
                  cli.installed && cli.available_in_current_mode && cli.auth_state !== "logged_out";

                return (
                  <div
                    key={cli.cli_id}
                    data-testid={`local-cli-card-${cli.cli_id}`}
                    className="grid content-between gap-2.5 rounded-lg border border-line-subtle bg-surface-page p-3.5"
                  >
                    <div className="grid gap-2">
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <strong className="text-ui font-semibold text-fg-primary">{cli.label}</strong>
                        {renderCliBadge(cli)}
                      </div>

                      {cli.executable_path ? (
                        <p className="break-all text-caption text-fg-tertiary">
                          {localAiCopy.pathLabel.replace("{path}", cli.executable_path)}
                          {cli.version ? ` · ${cli.version}` : ""}
                        </p>
                      ) : null}

                      {!cli.available_in_current_mode ? (
                        <p className="text-caption text-fg-secondary">{localAiCopy.offlineCliHint}</p>
                      ) : cli.status_code === "cli_not_logged_in" ? (
                        <div className="grid gap-1.5">
                          <p className="text-caption text-warn-text">{localAiCopy.loginHint}</p>
                          <CopyCommandChip command={cli.login_command} />
                        </div>
                      ) : cli.status_code === "vscode_shim_only" ? (
                        <div className="grid gap-1.5">
                          <p className="text-caption text-warn-text">{localAiCopy.shimHint}</p>
                          <CopyCommandChip command={cli.install_command} />
                        </div>
                      ) : !cli.installed ? (
                        <div className="grid gap-1.5">
                          <p className="text-caption text-fg-secondary">{localAiCopy.installHint}</p>
                          <CopyCommandChip command={cli.install_command} />
                        </div>
                      ) : null}

                      {canConnect && cli.models.length > 0 ? (
                        <Field label={localAiCopy.chooseModel}>
                          <Select
                            aria-label={`${cli.label} ${localAiCopy.chooseModel}`}
                            value={chosenModel}
                            options={cli.models.map((m) => ({ value: m, label: m }))}
                            onValueChange={(val) =>
                              setSelectedCliModels((prev) => ({ ...prev, [cli.cli_id]: val }))
                            }
                          />
                        </Field>
                      ) : null}

                      {isEditingPath ? (
                        <div className="grid gap-2 rounded-md border border-line-subtle bg-surface-card p-2.5">
                          <Field label={localAiCopy.customPathLabel}>
                            <TextInput
                              value={pathDraft}
                              placeholder={localAiCopy.customPathPlaceholder}
                              onChange={(e) => setPathDraft(e.target.value)}
                            />
                          </Field>
                          <div className="flex flex-wrap items-center gap-2">
                            <Button
                              type="button"
                              variant="primary"
                              size="sm"
                              pending={savePathMutation.isPending}
                              disabled={!pathDraft.trim()}
                              onClick={() =>
                                savePathMutation.mutate({ cliId: cli.cli_id, path: pathDraft.trim() })
                              }
                            >
                              {localAiCopy.savePath}
                            </Button>
                            {cli.custom_path ? (
                              <Button
                                type="button"
                                variant="secondary"
                                size="sm"
                                pending={savePathMutation.isPending}
                                onClick={() =>
                                  savePathMutation.mutate({ cliId: cli.cli_id, path: null })
                                }
                              >
                                {localAiCopy.clearPath}
                              </Button>
                            ) : null}
                            <Button
                              type="button"
                              variant="ghost"
                              size="sm"
                              onClick={() => {
                                setEditingPathFor(null);
                                setPathDraft("");
                              }}
                            >
                              {t.common.cancel}
                            </Button>
                          </div>
                          {savePathMutation.isError ? <Problem error={savePathMutation.error} /> : null}
                        </div>
                      ) : null}
                    </div>

                    <div className="flex flex-wrap items-center justify-between gap-2 pt-1">
                      <div className="flex flex-wrap items-center gap-2">
                        <Button
                          type="button"
                          variant="ghost"
                          size="sm"
                          leftIcon={<FolderOpen size={14} aria-hidden="true" />}
                          onClick={() => {
                            setEditingPathFor(isEditingPath ? null : cli.cli_id);
                            setPathDraft(cli.custom_path ?? cli.executable_path ?? "");
                            savePathMutation.reset();
                          }}
                        >
                          {localAiCopy.editPathToggle}
                        </Button>
                        <a
                          href={cli.install_url}
                          target="_blank"
                          rel="noreferrer"
                          className="inline-flex items-center gap-1 text-caption font-medium text-fg-secondary hover:text-accent-strong"
                        >
                          <span>{localAiCopy.openDocs}</span>
                          <ArrowUpRight size={13} aria-hidden="true" />
                        </a>
                      </div>

                      {canConnect ? (
                        <Button
                          type="button"
                          variant="secondary"
                          size="sm"
                          className="min-h-10 sm:min-h-8"
                          pending={connectMutation.isPending}
                          onClick={() => connectMutation.mutate(buildSlotsForCli(cli, chosenModel))}
                          data-testid={`quick-connect-cli-${cli.cli_id}`}
                        >
                          {localAiCopy.connectThisCli}
                        </Button>
                      ) : null}
                    </div>
                  </div>
                );
              })}
            </div>
          </div>

          {/* Local Runtimes Section */}
          <div className="grid gap-2.5">
            <h4 className="text-caption font-semibold uppercase tracking-wide text-fg-secondary">
              {localAiCopy.runtimeSectionTitle}
            </h4>
            <div className="grid gap-2.5 sm:grid-cols-2">
              {scanData.local_runtimes.map((rt) => {
                const chatModels = rt.models.filter((m) => m.capabilities.includes("chat"));
                const chosenModel =
                  selectedRuntimeModels[rt.runtime_id] ??
                  rt.recommended_models.live ??
                  chatModels[0]?.id ??
                  "";

                return (
                  <div
                    key={rt.runtime_id}
                    data-testid={`local-runtime-card-${rt.runtime_id}`}
                    className="grid content-between gap-2.5 rounded-lg border border-line-subtle bg-surface-page p-3.5"
                  >
                    <div className="grid gap-2">
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <strong className="text-ui font-semibold text-fg-primary">{rt.label}</strong>
                        {rt.reachable ? (
                          <Badge tone="ok">
                            {localAiCopy.badgeRunning.replace("{count}", String(rt.models.length))}
                          </Badge>
                        ) : (
                          <Badge tone="neutral">{localAiCopy.badgeStopped}</Badge>
                        )}
                      </div>
                      <p className="break-all text-caption text-fg-tertiary">{rt.base_url}</p>

                      {rt.reachable ? (
                        rt.models.length === 0 ? (
                          <p className="text-caption text-warn-text">{localAiCopy.noRuntimeModels}</p>
                        ) : (
                          <>
                            <div className="flex flex-wrap gap-1">
                              {rt.models.slice(0, 6).map((m) => (
                                <span
                                  key={m.id}
                                  className="inline-flex items-center gap-1 rounded-sm border border-line-subtle bg-surface-card px-2 py-0.5 text-caption text-fg-secondary"
                                >
                                  <span>{m.id}</span>
                                  {m.capabilities.includes("vision") ? (
                                    <span className="text-accent-strong">· {localAiCopy.tagVision}</span>
                                  ) : m.capabilities.includes("embedding") ? (
                                    <span className="text-ok-text">· {localAiCopy.tagEmbedding}</span>
                                  ) : null}
                                </span>
                              ))}
                            </div>
                            {chatModels.length > 0 ? (
                              <Field label={localAiCopy.chooseModel}>
                                <Select
                                  aria-label={`${rt.label} ${localAiCopy.chooseModel}`}
                                  value={chosenModel}
                                  options={chatModels.map((m) => ({ value: m.id, label: m.id }))}
                                  onValueChange={(val) =>
                                    setSelectedRuntimeModels((prev) => ({
                                      ...prev,
                                      [rt.runtime_id]: val,
                                    }))
                                  }
                                />
                              </Field>
                            ) : null}
                          </>
                        )
                      ) : (
                        <p className="text-caption text-fg-secondary">{localAiCopy.runtimeStoppedHint}</p>
                      )}
                    </div>

                    <div className="flex flex-wrap items-center justify-between gap-2 pt-1">
                      {rt.install_url ? (
                        <a
                          href={rt.install_url}
                          target="_blank"
                          rel="noreferrer"
                          className="inline-flex items-center gap-1 text-caption font-medium text-fg-secondary hover:text-accent-strong"
                        >
                          <span>{localAiCopy.openDocs}</span>
                          <ArrowUpRight size={13} aria-hidden="true" />
                        </a>
                      ) : (
                        <span />
                      )}

                      {rt.reachable && chatModels.length > 0 ? (
                        <Button
                          type="button"
                          variant="secondary"
                          size="sm"
                          className="min-h-10 sm:min-h-8"
                          pending={connectMutation.isPending}
                          onClick={() => connectMutation.mutate(buildSlotsForRuntime(rt, chosenModel))}
                          data-testid={`quick-connect-runtime-${rt.runtime_id}`}
                        >
                          {localAiCopy.connectThisRuntime}
                        </Button>
                      ) : null}
                    </div>
                  </div>
                );
              })}
            </div>
          </div>
        </div>
      ) : null}
    </Card>
  );
}
