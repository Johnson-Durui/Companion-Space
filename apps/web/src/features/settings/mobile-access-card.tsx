import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Link } from "react-router";
import type { components } from "@companion-space/api-client/schema";
import { api, bodyOf } from "../../app/api";
import { Loading, Problem } from "../../app/ui";
import {
  ArrowRight,
  Badge,
  Button,
  Card,
  Check,
  Copy,
  Info,
  RefreshCw,
  Shield,
  Smartphone,
  Wifi,
  WifiOff,
  toast,
} from "../../ui";
import t from "../../locales/zh-CN.json";

const copy = t.mobileAccess;
export const mobileAccessKey = ["mobile-access"] as const;
export type MobileAccessStatus = components["schemas"]["MobileAccessStatus"];

async function fetchMobileAccess(): Promise<MobileAccessStatus> {
  return bodyOf(await api.GET("/api/v2/system/mobile-access"));
}

async function rotateMobilePairing(): Promise<MobileAccessStatus> {
  return bodyOf(await api.POST("/api/v2/system/mobile-access/rotate"));
}

async function revokeMobileSessions(): Promise<{ revoked: number }> {
  return bodyOf(await api.POST("/api/v2/system/mobile-access/revoke-sessions"));
}

async function copyToClipboard(text: string): Promise<boolean> {
  try {
    if (navigator.clipboard && window.isSecureContext) {
      await navigator.clipboard.writeText(text);
      return true;
    }
  } catch {
    // fallback below
  }
  try {
    const area = document.createElement("textarea");
    area.value = text;
    area.setAttribute("readonly", "true");
    area.style.position = "fixed";
    area.style.opacity = "0";
    document.body.appendChild(area);
    area.select();
    const ok = document.execCommand("copy");
    document.body.removeChild(area);
    return ok;
  } catch {
    return false;
  }
}

export function QrMatrixSvg({ modules, label }: { modules: string[]; label: string }) {
  const rows = modules.length;
  if (rows === 0) return null;
  const quiet = 4;
  const total = rows + quiet * 2;
  const segments: string[] = [];
  for (let y = 0; y < rows; y += 1) {
    const row = modules[y] ?? "";
    for (let x = 0; x < row.length; x += 1) {
      const ch = row[x];
      if (ch === "1" || ch === "#") {
        segments.push(`M${x + quiet},${y + quiet}h1v1h-1z`);
      }
    }
  }
  return (
    <div
      className="inline-flex items-center justify-center rounded-xl border border-line-subtle bg-white p-3 shadow-1"
      data-testid="mobile-qr-frame"
    >
      <svg
        role="img"
        aria-label={label}
        data-testid="mobile-qr-svg"
        viewBox={`0 0 ${total} ${total}`}
        width={196}
        height={196}
        shapeRendering="crispEdges"
        className="h-[188px] w-[188px] sm:h-[204px] sm:w-[204px]"
      >
        <rect width={total} height={total} fill="#FFFFFF" />
        <path d={segments.join("")} fill="#1B2126" />
      </svg>
    </div>
  );
}

function formatPin(pin: string): string {
  const digits = pin.replace(/\s+/g, "");
  return digits.length === 6 ? `${digits.slice(0, 3)} ${digits.slice(3)}` : digits;
}

function CopyableRow({
  label,
  value,
  buttonLabel,
  onCopy,
  copied,
}: {
  label: string;
  value: string;
  buttonLabel: string;
  onCopy: () => void;
  copied: boolean;
}) {
  return (
    <div className="grid gap-1.5 rounded-lg border border-line-subtle bg-surface-page p-3">
      <span className="text-caption font-medium text-fg-secondary">{label}</span>
      <div className="flex flex-col items-stretch gap-2 sm:flex-row sm:items-center sm:justify-between">
        <code className="min-w-0 flex-1 overflow-x-auto whitespace-nowrap rounded-sm bg-surface-sunken px-2.5 py-2 font-mono text-caption sm:text-ui text-fg-primary">
          {value}
        </code>
        <Button
          variant="secondary"
          size="sm"
          className="min-h-11 sm:min-h-9 shrink-0"
          leftIcon={copied ? <Check size={14} aria-hidden="true" /> : <Copy size={14} aria-hidden="true" />}
          onClick={onCopy}
        >
          {copied ? copy.copied : buttonLabel}
        </Button>
      </div>
    </div>
  );
}

export function MobileAccessCard() {
  const queries = useQueryClient();
  const [copiedId, setCopiedId] = useState<string | null>(null);

  const access = useQuery({
    queryKey: mobileAccessKey,
    queryFn: fetchMobileAccess,
    staleTime: 10_000,
  });

  const rotate = useMutation({
    mutationFn: rotateMobilePairing,
    onSuccess: (updated) => {
      queries.setQueryData(mobileAccessKey, updated);
      toast.success(copy.rotated);
    },
  });

  const revoke = useMutation({
    mutationFn: revokeMobileSessions,
    onSuccess: (result) => {
      void queries.invalidateQueries({ queryKey: mobileAccessKey });
      toast.success(copy.revokedNotice.replace("{count}", String(result.revoked)));
    },
  });

  async function handleCopy(id: string, value: string) {
    const ok = await copyToClipboard(value);
    if (ok) {
      setCopiedId(id);
      toast.success(copy.copied);
      window.setTimeout(() => {
        setCopiedId((current) => (current === id ? null : current));
      }, 2000);
    }
  }

  if (access.isPending) return <Loading />;
  if (access.isError) return <Problem error={access.error} onRetry={() => void access.refetch()} />;

  const data = access.data;
  const expiresMinutes =
    data.expires_in_seconds && data.expires_in_seconds > 0
      ? Math.max(1, Math.ceil(data.expires_in_seconds / 60))
      : null;

  const commands = [
    {
      id: "powershell",
      label: copy.commandPowershell,
      value: data.launch_commands?.powershell || ".\\start.ps1 -Mobile",
    },
    {
      id: "windows",
      label: copy.commandWindows,
      value: data.launch_commands?.windows || "start.bat --mobile",
    },
    {
      id: "posix",
      label: copy.commandPosix,
      value: data.launch_commands?.posix || "./start.sh --mobile",
    },
  ];

  return (
    <div className="grid gap-5" data-testid="mobile-access-card">
      <Card padding="lg" className="grid gap-5">
        <div className="flex flex-wrap items-start justify-between gap-3 border-b border-line-subtle pb-4">
          <div className="flex items-start gap-3">
            <span className="inline-flex h-10 w-10 shrink-0 items-center justify-center rounded-lg bg-accent-soft text-accent-strong">
              <Smartphone size={20} aria-hidden="true" />
            </span>
            <div className="grid gap-1">
              <h2 className="text-title font-semibold text-fg-primary">{copy.title}</h2>
              <p className="text-ui text-fg-secondary">{copy.subtitle}</p>
            </div>
          </div>
          <Badge tone={data.enabled ? "ok" : "neutral"}>
            {data.enabled ? (
              <span className="inline-flex items-center gap-1">
                <Wifi size={13} aria-hidden="true" />
                <span>{copy.statusEnabled}</span>
              </span>
            ) : (
              <span className="inline-flex items-center gap-1">
                <WifiOff size={13} aria-hidden="true" />
                <span>{copy.statusDisabled}</span>
              </span>
            )}
          </Badge>
        </div>

        {!data.enabled ? (
          <div className="grid gap-4">
            <p className="text-ui text-fg-secondary">{copy.disabledHint}</p>
            <div className="grid gap-2.5">
              {commands.map((cmd) => (
                <CopyableRow
                  key={cmd.id}
                  label={cmd.label}
                  value={cmd.value}
                  buttonLabel={copy.copyCommand}
                  copied={copiedId === cmd.id}
                  onCopy={() => void handleCopy(cmd.id, cmd.value)}
                />
              ))}
            </div>
          </div>
        ) : data.pair_url && data.pair_pin ? (
          <div className="grid items-start gap-5 md:grid-cols-[auto_minmax(0,1fr)]">
            <div className="grid justify-items-center gap-2">
              <QrMatrixSvg modules={data.qr_modules ?? []} label={copy.scanTitle} />
              <span className="text-caption font-medium text-fg-secondary">{copy.scanTitle}</span>
            </div>

            <div className="grid min-w-0 gap-3.5">
              <p className="text-ui text-fg-secondary">{copy.scanHint}</p>

              {data.base_url ? (
                <CopyableRow
                  label={copy.addressLabel}
                  value={data.base_url}
                  buttonLabel={copy.copyUrl}
                  copied={copiedId === "url"}
                  onCopy={() => void handleCopy("url", data.base_url ?? "")}
                />
              ) : null}

              <div className="grid gap-2 rounded-lg border border-accent/30 bg-accent-soft/45 p-3.5">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <span className="text-caption font-semibold text-accent-strong">{copy.pinLabel}</span>
                  {expiresMinutes ? (
                    <span className="text-caption text-fg-secondary">
                      {copy.pinExpires.replace("{min}", String(expiresMinutes))}
                    </span>
                  ) : null}
                </div>
                <div className="flex flex-wrap items-center justify-between gap-3">
                  <strong
                    data-testid="mobile-pair-pin"
                    className="font-mono text-headline font-bold tracking-[0.22em] text-fg-primary tabular-nums"
                  >
                    {formatPin(data.pair_pin)}
                  </strong>
                  <Button
                    variant={data.pairing_locked ? "primary" : "secondary"}
                    size="sm"
                    className="min-h-11 sm:min-h-9"
                    leftIcon={<RefreshCw size={14} aria-hidden="true" />}
                    pending={rotate.isPending}
                    onClick={() => rotate.mutate()}
                  >
                    {copy.rotateCode}
                  </Button>
                </div>
                {data.pairing_locked ? (
                  <p role="alert" className="text-caption font-medium text-warn-text">
                    {t.errors.pairing_rate_limited}
                  </p>
                ) : null}
              </div>

              <div className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-line-subtle bg-surface-page px-3.5 py-2.5">
                <span className="text-ui font-medium text-fg-primary">
                  {copy.activeSessions.replace("{count}", String(data.active_mobile_sessions))}
                </span>
                {data.active_mobile_sessions > 0 ? (
                  <Button
                    variant="danger"
                    size="sm"
                    className="min-h-11 sm:min-h-9"
                    pending={revoke.isPending}
                    onClick={() => revoke.mutate()}
                  >
                    {copy.revokeSessions}
                  </Button>
                ) : null}
              </div>
            </div>
          </div>
        ) : (
          <div className="grid gap-3">
            <div className="flex items-start gap-2.5 rounded-lg border border-line-subtle bg-surface-sunken/60 p-3.5 text-ui text-fg-secondary">
              <Shield size={18} className="mt-0.5 shrink-0 text-ok" aria-hidden="true" />
              <span>{copy.mobileViewingNote}</span>
            </div>
            {data.base_url ? (
              <CopyableRow
                label={copy.addressLabel}
                value={data.base_url}
                buttonLabel={copy.copyUrl}
                copied={copiedId === "url"}
                onCopy={() => void handleCopy("url", data.base_url ?? "")}
              />
            ) : null}
          </div>
        )}

        {rotate.isError ? <Problem error={rotate.error} /> : null}
        {revoke.isError ? <Problem error={revoke.error} /> : null}

        {!data.is_https && data.mic_requires_https_note ? (
          <div className="flex items-start gap-2.5 rounded-lg border border-info/25 bg-info-soft/75 px-3.5 py-2.5 text-caption text-info-text">
            <Info size={16} className="mt-0.5 shrink-0" aria-hidden="true" />
            <span>{copy.micHttpNote}</span>
          </div>
        ) : null}
      </Card>

      <Card padding="lg" className="grid gap-3">
        <h3 className="text-body font-semibold text-fg-primary">{copy.installTitle}</h3>
        <ul className="m-0 grid list-none gap-2 p-0 text-ui text-fg-secondary">
          <li className="rounded-md border border-line-subtle bg-surface-page px-3.5 py-2.5">
            {copy.installIos}
          </li>
          <li className="rounded-md border border-line-subtle bg-surface-page px-3.5 py-2.5">
            {copy.installAndroid}
          </li>
        </ul>
      </Card>
    </div>
  );
}

export function MobileAccessQuickCard() {
  return (
    <Card padding="lg" className="flex flex-wrap items-center justify-between gap-4">
      <div className="flex items-start gap-3">
        <span className="inline-flex h-10 w-10 shrink-0 items-center justify-center rounded-lg bg-accent-soft text-accent-strong">
          <Smartphone size={20} aria-hidden="true" />
        </span>
        <div className="grid gap-0.5">
          <h3 className="text-body font-semibold text-fg-primary">{copy.quickEntryTitle}</h3>
          <p className="text-ui text-fg-secondary">{copy.quickEntryHint}</p>
        </div>
      </div>
      <Link
        to="/settings/mobile"
        className="button quiet w-full sm:w-auto min-h-11"
      >
        <span>{copy.quickEntryAction}</span>
        <ArrowRight size={15} aria-hidden="true" />
      </Link>
    </Card>
  );
}
