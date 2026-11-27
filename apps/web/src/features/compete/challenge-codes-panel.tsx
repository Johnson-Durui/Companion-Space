import { useState, type ChangeEvent } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Badge,
  Button,
  Card,
  Check,
  Copy,
  Download,
  Field,
  Play,
  Shield,
  TextInput,
  Textarea,
  Upload,
} from "../../ui";
import t from "../../locales/zh-CN.json";
import {
  competeKeys,
  exportChallenge,
  importChallenge,
  listChallenges,
  type ChallengeExportResponse,
  type ChallengeImportResponse,
  type GhostReplay,
} from "./api";
import {
  auditChallengeBundleZeroPii,
  containsPiiText,
  formatDurationMs,
  triggerJsonDownload,
} from "./compete-helpers";
import { QrSvgGraphic } from "./qr-svg-graphic";

const copy = t.compete.challenges;

export interface ChallengeCodesPanelProps {
  courseId: string;
  onStartImportedRace?: (replay: GhostReplay) => void;
}

export function ChallengeCodesPanel({
  courseId,
  onStartImportedRace,
}: ChallengeCodesPanelProps) {
  const queries = useQueryClient();
  const [itemIdsInput, setItemIdsInput] = useState("");
  const [nickname, setNickname] = useState("");
  const [exported, setExported] = useState<ChallengeExportResponse | null>(null);
  const [copiedCode, setCopiedCode] = useState(false);
  const [importText, setImportText] = useState("");
  const [imported, setImported] = useState<ChallengeImportResponse | null>(null);
  const [piiError, setPiiError] = useState(false);

  const historyQuery = useQuery({
    queryKey: competeKeys.challenges(courseId),
    queryFn: () => listChallenges(courseId),
    enabled: Boolean(courseId),
  });

  const exportMutation = useMutation({
    mutationFn: () => {
      const cleanedNickname = nickname.trim();
      if (cleanedNickname && containsPiiText(cleanedNickname)) {
        setPiiError(true);
        throw new Error("challenge_pii_rejected");
      }
      setPiiError(false);
      const itemIds = itemIdsInput
        .split(/[,\n\s]+/)
        .map((id) => id.trim())
        .filter(Boolean);
      const timeline = itemIds.map((itemId, idx) => ({
        item_id: itemId,
        elapsed_ms: 8000 + idx * 1200,
        is_correct: true,
      }));
      return exportChallenge({
        space_id: courseId,
        item_ids: itemIds,
        timeline,
        nickname: cleanedNickname || undefined,
      });
    },
    onSuccess: (res) => {
      setExported(res);
      void queries.invalidateQueries({ queryKey: competeKeys.challenges(courseId) });
    },
  });

  const importMutation = useMutation({
    mutationFn: () =>
      importChallenge({
        space_id: courseId,
        payload: importText.trim(),
      }),
    onSuccess: (res) => {
      setImported(res);
      void queries.invalidateQueries({ queryKey: competeKeys.challenges(courseId) });
    },
  });

  async function handleCopyCode(code: string) {
    try {
      await navigator.clipboard?.writeText(code);
      setCopiedCode(true);
      window.setTimeout(() => setCopiedCode(false), 2000);
    } catch {
      setCopiedCode(false);
    }
  }

  function handleFileImport(event: ChangeEvent<HTMLInputElement>) {
    const file = event.target.files?.[0];
    if (!file) return;
    const reader = new FileReader();
    reader.onload = () => {
      if (typeof reader.result === "string") {
        setImportText(reader.result);
      }
    };
    reader.readAsText(file);
  }

  const piiAudit = exported ? auditChallengeBundleZeroPii(exported.bundle) : null;

  return (
    <div className="grid gap-5 lg:grid-cols-2" data-testid="challenge-codes-panel">
      <Card padding="md" className="grid content-start gap-4">
        <div className="grid gap-1">
          <h2 className="text-title font-semibold text-fg-primary">{copy.exportTitle}</h2>
          <p className="text-ui text-fg-secondary">{copy.subtitle}</p>
        </div>

        <Field label={t.compete.common.selectItems}>
          <TextInput
            value={itemIdsInput}
            onChange={(event) => setItemIdsInput(event.target.value)}
            placeholder="item-1, item-2"
            aria-label={t.compete.common.selectItems}
          />
        </Field>

        <Field label={copy.nicknameLabel}>
          <TextInput
            value={nickname}
            onChange={(event) => {
              setNickname(event.target.value);
              setPiiError(containsPiiText(event.target.value));
            }}
            maxLength={32}
            aria-label={copy.nicknameLabel}
          />
        </Field>

        {piiError ? (
          <p role="alert" className="text-caption text-danger-text">
            {copy.zeroPiiNote}
          </p>
        ) : null}

        <Button
          variant="primary"
          pending={exportMutation.isPending}
          disabled={!itemIdsInput.trim() || piiError}
          onClick={() => exportMutation.mutate()}
        >
          <span>{copy.exportBtn}</span>
        </Button>

        {exportMutation.isError ? (
          <p role="alert" className="text-ui text-danger-text">
            {t.compete.common.error}
          </p>
        ) : null}

        {exported ? (
          <div
            data-testid="exported-challenge-preview"
            data-zero-pii={piiAudit?.clean ? "true" : "false"}
            className="grid gap-3 rounded-lg border border-line-default bg-surface-page p-4"
          >
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex flex-wrap items-center gap-2">
                <code className="rounded-sm bg-accent-soft px-2 py-1 font-mono text-ui font-semibold text-accent-strong">
                  {exported.code}
                </code>
                <Badge tone="ok" icon={<Shield size={12} aria-hidden="true" />}>
                  {exported.nickname}
                </Badge>
              </div>
              <span className="text-caption text-fg-secondary">
                {copy.itemCount.replace("{count}", String(exported.bundle.items.length))}
              </span>
            </div>

            <p className="text-caption text-ok-text">{copy.zeroPiiNote}</p>

            <div className="flex flex-wrap items-center gap-4">
              <QrSvgGraphic
                modules={exported.qr_modules}
                svg={exported.qr_svg}
                label={copy.qrLabel}
                className="cs-qr-frame"
                data-testid="challenge-qr-svg"
              />
              <div className="grid gap-2">
                <Button size="sm" variant="secondary" onClick={() => void handleCopyCode(exported.code)}>
                  {copiedCode ? <Check size={14} aria-hidden="true" /> : <Copy size={14} aria-hidden="true" />}
                  <span>{copiedCode ? copy.copied : copy.copyCode}</span>
                </Button>
                <Button
                  size="sm"
                  variant="secondary"
                  onClick={() =>
                    triggerJsonDownload(`${exported.code.toLowerCase()}.json`, exported.bundle)
                  }
                >
                  <Download size={14} aria-hidden="true" />
                  <span>{copy.downloadJson}</span>
                </Button>
              </div>
            </div>

            <pre
              data-testid="challenge-json-preview"
              className="max-h-40 overflow-auto rounded-md border border-line-subtle bg-surface-card p-2.5 text-caption text-fg-secondary"
            >
              {JSON.stringify(exported.bundle, null, 2)}
            </pre>
          </div>
        ) : null}
      </Card>

      <Card padding="md" className="grid content-start gap-4">
        <div className="grid gap-1">
          <h2 className="text-title font-semibold text-fg-primary">{copy.importTitle}</h2>
          <p className="text-ui text-fg-secondary">{copy.zeroPiiNote}</p>
        </div>

        <Field label={copy.importTitle}>
          <Textarea
            rows={6}
            value={importText}
            onChange={(event) => setImportText(event.target.value)}
            placeholder={copy.importPlaceholder}
            aria-label={copy.importTitle}
          />
        </Field>

        <div className="flex flex-wrap items-center gap-2">
          <label className="button quiet cursor-pointer">
            <Upload size={14} aria-hidden="true" />
            <span>JSON</span>
            <input
              type="file"
              accept=".json,application/json"
              className="sr-only"
              onChange={handleFileImport}
            />
          </label>
          <Button
            variant="primary"
            pending={importMutation.isPending}
            disabled={!importText.trim()}
            onClick={() => importMutation.mutate()}
          >
            <span>{copy.importBtn}</span>
          </Button>
        </div>

        {importMutation.isError ? (
          <p role="alert" className="text-ui text-danger-text">
            {t.compete.common.error}
          </p>
        ) : null}

        {imported ? (
          <div
            data-testid="imported-challenge-card"
            className="grid gap-3 rounded-lg border border-ok bg-ok-soft/40 p-4"
          >
            <div className="flex flex-wrap items-center justify-between gap-2">
              <strong className="text-ui font-semibold text-fg-primary">{copy.importReady}</strong>
              <Badge tone="ok">{imported.code}</Badge>
            </div>
            <p className="text-caption text-fg-secondary">
              {imported.nickname} · {copy.itemCount.replace("{count}", String(imported.bundle.items.length))} ·{" "}
              {formatDurationMs(imported.bundle.total_ms)}
            </p>
            {onStartImportedRace ? (
              <div>
                <Button
                  size="sm"
                  variant="primary"
                  onClick={() => onStartImportedRace(imported.ghost_replay)}
                >
                  <Play size={14} aria-hidden="true" />
                  <span>{t.compete.ghostRace.start}</span>
                </Button>
              </div>
            ) : null}
          </div>
        ) : null}

        {(historyQuery.data?.length ?? 0) > 0 ? (
          <ul className="grid gap-2 border-t border-line-subtle pt-3">
            {historyQuery.data!.slice(0, 5).map((entry) => (
              <li
                key={entry.id}
                className="flex flex-wrap items-center justify-between gap-2 rounded-md bg-surface-page px-3 py-2 text-caption"
              >
                <span className="font-mono font-medium text-fg-primary">
                  {entry.code} · {entry.nickname}
                </span>
                <span className="text-fg-secondary">
                  {entry.item_count} · {formatDurationMs(entry.total_ms)}
                </span>
              </li>
            ))}
          </ul>
        ) : null}
      </Card>
    </div>
  );
}
