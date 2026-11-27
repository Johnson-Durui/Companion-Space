import { useMemo, useRef, useState, type FormEvent } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Link, useParams, useSearchParams } from "react-router";
import { Loading, Problem } from "../../app/ui";
import {
  AlertTriangle,
  BarChart3,
  Badge,
  Button,
  Card,
  Checkbox,
  ChevronDown,
  ChevronUp,
  FileText,
  FileUp,
  Field,
  RefreshCw,
  SegmentedControl,
  Select,
  Shield,
  Sparkles,
  Tabs,
  TextInput,
  Textarea,
  TrendingUp,
  Upload,
  toast,
} from "../../ui";
import { ExportImageButton } from "../../ui/export-image-button";
import t from "../../locales/zh-CN.json";
import {
  analysisG2Keys,
  checkVersionGate,
  confirmPaperReview,
  createPracticeSummary,
  getAnalysisReport,
  getPaperReview,
  importOralBank,
  importQuestions,
  listOralBank,
  listPaperReviews,
  listPracticeSummaries,
  reverifyVersionGate,
  uploadPaperReview,
  type AnalysisReport,
  type PaperErrorTag,
  type PaperReview,
  type PaperReviewItem,
  type QuestionSourceKind,
  type RuleVersionStatus,
  type VersionGateItem,
} from "./api";

const copy = t.analysisG2;

type AnalysisTab =
  | "report"
  | "import"
  | "oralBank"
  | "practiceSummary"
  | "paperReview"
  | "versionGate";

const VALID_TABS: readonly AnalysisTab[] = [
  "report",
  "import",
  "oralBank",
  "practiceSummary",
  "paperReview",
  "versionGate",
];

const SOURCE_KIND_KEYS: readonly QuestionSourceKind[] = [
  "past_paper",
  "practice_exam",
  "practice",
  "homework",
  "error_set",
];

const ERROR_TAG_KEYS: readonly PaperErrorTag[] = [
  "concept",
  "calculation",
  "reading",
  "method",
  "careless",
  "time",
];

function isAnalysisTab(value: string | null): value is AnalysisTab {
  return value !== null && (VALID_TABS as readonly string[]).includes(value);
}

function ruleStatusTone(status: RuleVersionStatus): "ok" | "danger" | "neutral" {
  if (status === "superseded") return "danger";
  if (status === "current") return "ok";
  return "neutral";
}

function formatPct(value: number | null | undefined): string {
  if (typeof value !== "number" || !Number.isFinite(value)) return "0%";
  return `${Math.round(value * 100)}%`;
}

function resolveNotes(report: AnalysisReport): Array<{ kind: string; text: string }> {
  const out: Array<{ kind: string; text: string }> = [...(report.notes ?? [])];
  for (const note of report.breakpoint_notes ?? []) {
    const text = String(note.reason ?? note.note ?? note.text ?? "").trim();
    if (text) out.push({ kind: "breakpoint", text });
  }
  for (const note of report.region_notes ?? []) {
    const text = String(note.note ?? note.text ?? note.message ?? "").trim();
    if (text) out.push({ kind: "region", text });
  }
  return out;
}

export default function AnalysisPage() {
  const courseId = useParams().courseId ?? "";
  const [searchParams, setSearchParams] = useSearchParams();
  const paramTab = searchParams.get("tab");
  const activeTab: AnalysisTab = isAnalysisTab(paramTab) ? paramTab : "report";

  function handleTabChange(next: string) {
    if (!isAnalysisTab(next)) return;
    const updated = new URLSearchParams(searchParams);
    updated.set("tab", next);
    setSearchParams(updated, { replace: true });
  }

  const reportQuery = useQuery({
    queryKey: analysisG2Keys.report(courseId),
    queryFn: () => getAnalysisReport(courseId),
    enabled: Boolean(courseId),
  });

  const tabs = [
    {
      value: "report",
      label: copy.tabs.report,
      content: (
        <ExamReportTab
          courseId={courseId}
          report={reportQuery.data}
          isPending={reportQuery.isPending}
          error={reportQuery.error}
          onRetry={() => void reportQuery.refetch()}
        />
      ),
    },
    {
      value: "import",
      label: copy.tabs.import,
      content: <QuestionImportTab courseId={courseId} />,
    },
    {
      value: "oralBank",
      label: copy.tabs.oralBank,
      content: <OralBankTab courseId={courseId} />,
    },
    {
      value: "practiceSummary",
      label: copy.tabs.practiceSummary,
      content: <PracticeSummaryTab courseId={courseId} />,
    },
    {
      value: "paperReview",
      label: copy.tabs.paperReview,
      content: <PaperReviewTab courseId={courseId} />,
    },
    {
      value: "versionGate",
      label: copy.tabs.versionGate,
      content: (
        <VersionGateTab
          courseId={courseId}
          initialItems={reportQuery.data?.version_gate?.items ?? []}
        />
      ),
    },
  ];

  return (
    <div className="grid min-w-0 gap-5 py-4 sm:py-6" data-testid="analysis-g2-page">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="grid gap-1">
          <h1 className="text-headline font-semibold text-fg-primary">{copy.heading}</h1>
          <p className="text-ui text-fg-secondary">{copy.lead}</p>
        </div>
        <Button
          type="button"
          variant="ghost"
          size="sm"
          leftIcon={<RefreshCw size={14} aria-hidden="true" />}
          onClick={() => void reportQuery.refetch()}
        >
          {copy.refresh}
        </Button>
      </div>

      <Tabs value={activeTab} onValueChange={handleTabChange} items={tabs} />
    </div>
  );
}

function ExamReportTab({
  courseId,
  report,
  isPending,
  error,
  onRetry,
}: {
  courseId: string;
  report: AnalysisReport | undefined;
  isPending: boolean;
  error: unknown;
  onRetry: () => void;
}) {
  const reportRef = useRef<HTMLDivElement>(null);
  const [formulaOpen, setFormulaOpen] = useState(false);

  if (isPending) return <Loading />;
  if (error) return <Problem error={error} onRetry={onRetry} />;
  if (!report) {
    return (
      <Card padding="lg">
        <p className="text-ui text-fg-secondary">{copy.noPastPapers}</p>
      </Card>
    );
  }

  const hasPastPapers = report.has_past_papers ?? report.papers.length > 0;
  const priorShare = Math.max(0, Math.min(1, report.prior_share ?? 0.3));
  const pastShare = Math.max(0, Math.min(1, report.past_paper_share ?? 1 - priorShare));
  const sortedImprovement = [...(report.improvement_list ?? [])].sort(
    (a, b) => (b.leverage ?? b.gain ?? 0) - (a.leverage ?? a.gain ?? 0),
  );
  const notes = resolveNotes(report);

  return (
    <div className="grid gap-5" data-testid="analysis-report-tab">
      <div className="flex flex-wrap items-center justify-end gap-2">
        <ExportImageButton
          targetRef={reportRef}
          filename={`exam-report-${courseId}`}
          allowCopy
          label={copy.exportPng}
          copyLabel={copy.copyPng}
          labels={{
            downloaded: copy.exportDone,
            copied: copy.exportDone,
          }}
        />
      </div>

      <div ref={reportRef} className="grid gap-5">
        {/* Plain-language Summary + Expandable Formula + Prior Share */}
        <Card padding="lg" className="grid gap-4">
          <div className="flex flex-wrap items-start justify-between gap-3">
            <div className="grid gap-1.5">
              <div className="flex flex-wrap items-center gap-2">
                <BarChart3 size={16} className="text-accent-strong" aria-hidden="true" />
                <h2 className="text-title font-semibold text-fg-primary">{copy.summaryTitle}</h2>
                {report.version_gate?.enabled ? (
                  <>
                    {report.version_gate.superseded_count > 0 ? (
                      <Badge tone="danger" data-rule-status="superseded">
                        {`${copy.versionStatus.superseded} ${report.version_gate.superseded_count}`}
                      </Badge>
                    ) : null}
                    {report.version_gate.unknown_count > 0 ? (
                      <Badge tone="neutral" data-rule-status="unknown">
                        {`${copy.versionStatus.unknown} ${report.version_gate.unknown_count}`}
                      </Badge>
                    ) : null}
                  </>
                ) : null}
              </div>
              <p className="text-body text-fg-primary">
                {report.summary_text || (hasPastPapers ? copy.formulaText : copy.noPastPapers)}
              </p>
            </div>
            <Button
              type="button"
              variant="ghost"
              size="sm"
              rightIcon={
                formulaOpen ? <ChevronUp size={14} aria-hidden="true" /> : <ChevronDown size={14} aria-hidden="true" />
              }
              onClick={() => setFormulaOpen((prev) => !prev)}
              data-testid="analysis-formula-toggle"
            >
              {formulaOpen ? copy.formulaHide : copy.formulaToggle}
            </Button>
          </div>

          {report.stale_papers ? (
            <div
              role="status"
              data-testid="analysis-stale-warning"
              className="flex items-center gap-2 rounded-md border border-warn/40 bg-warn-soft px-3.5 py-2.5 text-ui text-warn-text"
            >
              <AlertTriangle size={16} className="shrink-0" aria-hidden="true" />
              <span>{copy.staleWarning}</span>
            </div>
          ) : null}

          {formulaOpen ? (
            <div
              data-testid="analysis-formula-panel"
              className="grid gap-2 rounded-md border border-line-subtle bg-surface-sunken/60 p-3.5 text-caption text-fg-secondary"
            >
              <p>{copy.formulaText}</p>
              <code className="font-mono text-fg-primary">
                {report.formula?.expression || "w_p = 0.5^(delta_p / H) * r_p * b_p"}
              </code>
              {report.formula ? (
                <div className="flex flex-wrap gap-3 tabular-nums">
                  {report.formula.half_life != null ? <span>{`H = ${report.formula.half_life}`}</span> : null}
                  {report.formula.unit ? <span>{`unit = ${report.formula.unit}`}</span> : null}
                  {report.formula.anchor != null ? <span>{`anchor = ${report.formula.anchor}`}</span> : null}
                </div>
              ) : null}
            </div>
          ) : null}

          {/* Prior Share vs Past Paper Share Bar */}
          <div className="grid gap-1.5" data-testid="analysis-prior-share">
            <div className="flex flex-wrap justify-between gap-2 text-caption text-fg-secondary tabular-nums">
              <span>{`${copy.pastPaperShareLabel}: ${formatPct(pastShare)}`}</span>
              <span>{`${copy.priorShareLabel}: ${formatPct(priorShare)}`}</span>
            </div>
            <div className="flex h-2.5 overflow-hidden rounded-full bg-surface-sunken">
              <span className="h-full bg-accent" style={{ width: `${Math.round(pastShare * 100)}%` }} />
              <span className="h-full bg-line-control/50" style={{ width: `${Math.round(priorShare * 100)}%` }} />
            </div>
          </div>
        </Card>

        {/* High-Leverage Improvement List: weight * (1 - mastery) */}
        <Card padding="lg" className="grid gap-4" data-testid="analysis-improvement-list">
          <div className="grid gap-1">
            <div className="flex items-center gap-2">
              <Sparkles size={16} className="text-accent-strong" aria-hidden="true" />
              <h2 className="text-title font-semibold text-fg-primary">{copy.improvementTitle}</h2>
            </div>
            <p className="text-caption text-fg-secondary">{copy.improvementHint}</p>
          </div>

          {sortedImprovement.length > 0 ? (
            <ol className="grid gap-2.5">
              {sortedImprovement.map((entry, idx) => {
                const kpTitle = entry.kp_name ?? entry.name ?? entry.kp_id;
                const gainVal = entry.leverage ?? entry.gain ?? entry.weight * (1 - entry.mastery);
                return (
                  <li
                    key={entry.kp_id}
                    className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-line-subtle bg-surface-page px-4 py-3"
                  >
                    <div className="grid min-w-0 gap-1">
                      <strong className="truncate text-ui font-semibold text-fg-primary">
                        {`${idx + 1}. ${kpTitle}`}
                      </strong>
                      <div className="flex flex-wrap items-center gap-2 text-caption text-fg-secondary tabular-nums">
                        <Badge tone="accent">
                          {copy.improvementGain.replace("{score}", (gainVal * 100).toFixed(1))}
                        </Badge>
                        <span>{copy.weightPct.replace("{pct}", String(Math.round(entry.weight * 100)))}</span>
                        <span>{copy.masteryPct.replace("{pct}", String(Math.round(entry.mastery * 100)))}</span>
                      </div>
                    </div>
                    <Link className="button quiet text-caption" to={`/courses/${courseId}/practice?kp=${entry.kp_id}`}>
                      {copy.practiceThisKp}
                    </Link>
                  </li>
                );
              })}
            </ol>
          ) : (
            <p className="text-ui text-fg-secondary">{copy.emptySection}</p>
          )}
        </Card>

        {/* Per-Paper Weight Breakdown Table */}
        <Card padding="lg" className="grid gap-3" data-testid="analysis-paper-table">
          <h2 className="text-title font-semibold text-fg-primary">{copy.perPaperTitle}</h2>
          {report.papers.length > 0 ? (
            <div className="overflow-x-auto">
              <table className="w-full border-collapse text-left text-caption">
                <thead>
                  <tr className="border-b border-line-subtle text-fg-tertiary">
                    <th className="py-2 pr-3 font-medium">{copy.colPaper}</th>
                    <th className="py-2 pr-3 font-medium">{copy.colYear}</th>
                    <th className="py-2 pr-3 font-medium">{copy.colRegion}</th>
                    <th className="py-2 pr-3 font-medium">{copy.colRecency}</th>
                    <th className="py-2 pr-3 font-medium">{copy.colRegionFactor}</th>
                    <th className="py-2 pr-3 font-medium">{copy.colBreakpoint}</th>
                    <th className="py-2 font-medium">{copy.colWeight}</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-line-subtle/70 tabular-nums">
                  {report.papers.map((paper, idx) => {
                    const finalW = paper.effective_weight ?? paper.weight ?? 0;
                    return (
                      <tr key={paper.paper_id ?? paper.id ?? String(idx)}>
                        <td className="py-2 pr-3 font-medium text-fg-primary">{paper.name}</td>
                        <td className="py-2 pr-3 text-fg-secondary">
                          {[paper.year, paper.sitting].filter(Boolean).join(" / ") || "-"}
                        </td>
                        <td className="py-2 pr-3 text-fg-secondary">
                          {[paper.region, paper.paper_variant].filter(Boolean).join(" / ") || "-"}
                        </td>
                        <td className="py-2 pr-3">{paper.recency_factor.toFixed(2)}</td>
                        <td className="py-2 pr-3">{paper.region_factor.toFixed(2)}</td>
                        <td className="py-2 pr-3">{paper.breakpoint_factor.toFixed(2)}</td>
                        <td className="py-2 font-semibold text-accent-strong">{finalW.toFixed(3)}</td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          ) : (
            <p className="text-ui text-fg-secondary">{copy.emptySection}</p>
          )}
        </Card>

        {/* Top / Rising / Falling KPs + Novel Patterns + Breakpoint/Region Notes */}
        <div className="grid gap-4 md:grid-cols-2">
          <Card padding="md" className="grid gap-3">
            <div className="flex items-center gap-2">
              <TrendingUp size={15} className="text-accent-strong" aria-hidden="true" />
              <h3 className="text-ui font-semibold text-fg-primary">{copy.topKpsTitle}</h3>
            </div>
            {report.top_kps.length > 0 ? (
              <ul className="grid gap-2">
                {report.top_kps.map((kp) => (
                  <li
                    key={kp.kp_id}
                    className="flex items-center justify-between gap-2 rounded-md bg-surface-page px-3 py-2 text-caption"
                  >
                    <span className="truncate font-medium text-fg-primary">{kp.name}</span>
                    <span className="shrink-0 tabular-nums text-accent-strong">
                      {copy.weightPct.replace("{pct}", String(Math.round(kp.weight * 100)))}
                    </span>
                  </li>
                ))}
              </ul>
            ) : (
              <p className="text-caption text-fg-secondary">{copy.emptySection}</p>
            )}
          </Card>

          <Card padding="md" className="grid gap-3">
            <h3 className="text-ui font-semibold text-fg-primary">{copy.risingKpsTitle}</h3>
            {report.rising_kps.length > 0 ? (
              <div className="flex flex-wrap gap-1.5">
                {report.rising_kps.map((kp) => (
                  <Badge key={kp.kp_id} tone="ok">{kp.name}</Badge>
                ))}
              </div>
            ) : (
              <p className="text-caption text-fg-secondary">{copy.emptySection}</p>
            )}

            <h3 className="pt-2 text-ui font-semibold text-fg-primary">{copy.fallingKpsTitle}</h3>
            {report.falling_kps.length > 0 ? (
              <div className="flex flex-wrap gap-1.5">
                {report.falling_kps.map((kp) => (
                  <Badge key={kp.kp_id} tone="neutral">{kp.name}</Badge>
                ))}
              </div>
            ) : (
              <p className="text-caption text-fg-secondary">{copy.emptySection}</p>
            )}
          </Card>

          <Card padding="md" className="grid gap-3">
            <h3 className="text-ui font-semibold text-fg-primary">{copy.novelPatternsTitle}</h3>
            {report.novel_patterns.length > 0 ? (
              <ul className="grid gap-2 text-caption text-fg-primary">
                {report.novel_patterns.map((pat, idx) => (
                  <li key={`${pat.kp_id ?? pat.label ?? idx}-${idx}`} className="rounded-md bg-surface-page px-3 py-2">
                    <div className="font-medium">{pat.kp_name ?? pat.label ?? "-"}</div>
                    {pat.novel_types?.length ? (
                      <div className="text-fg-secondary">{pat.novel_types.join(" / ")}</div>
                    ) : pat.detail ? (
                      <div className="text-fg-secondary">{pat.detail}</div>
                    ) : null}
                  </li>
                ))}
              </ul>
            ) : (
              <p className="text-caption text-fg-secondary">{copy.emptySection}</p>
            )}
          </Card>

          <Card padding="md" className="grid gap-3">
            <h3 className="text-ui font-semibold text-fg-primary">{copy.notesTitle}</h3>
            {notes.length > 0 ? (
              <ul className="grid gap-2 text-caption text-fg-secondary">
                {notes.map((note, idx) => (
                  <li key={`${note.kind}-${idx}`} className="rounded-md border border-line-subtle px-3 py-2">
                    {note.text}
                  </li>
                ))}
              </ul>
            ) : (
              <p className="text-caption text-fg-secondary">{copy.emptySection}</p>
            )}
          </Card>
        </div>
      </div>
    </div>
  );
}

function QuestionImportTab({ courseId }: { courseId: string }) {
  const queries = useQueryClient();
  const [sourceKind, setSourceKind] = useState<QuestionSourceKind>("past_paper");
  const [title, setTitle] = useState("");
  const [year, setYear] = useState("");
  const [sitting, setSitting] = useState("");
  const [region, setRegion] = useState("");
  const [variant, setVariant] = useState("");
  const [setNo, setSetNo] = useState("");
  const [content, setContent] = useState("");
  const [file, setFile] = useState<File | null>(null);
  const [resultText, setResultText] = useState("");

  const mutate = useMutation({
    mutationFn: () =>
      importQuestions(courseId, {
        source_kind: sourceKind,
        title: title.trim() || file?.name || sourceKind,
        content,
        file,
        year: year.trim() ? Number(year) : null,
        sitting: sitting.trim() || null,
        region: region.trim() || null,
        paper_variant: variant.trim() || null,
        set_no: setNo.trim() || null,
      }),
    onSuccess: (res) => {
      const added =
        res.newly_mapped_count ??
        res.added_count ??
        (res.cache_hit ? 0 : (res.items_count ?? res.item_count ?? 0));
      const reused =
        res.reused_mappings_count ??
        res.reused_count ??
        (res.cache_hit ? (res.items_count ?? res.item_count ?? 0) : 0);
      const msg = copy.importSuccess
        .replace("{added}", String(added))
        .replace("{reused}", String(reused));
      setResultText(msg);
      toast.success(msg);
      void queries.invalidateQueries({ queryKey: analysisG2Keys.report(courseId) });
    },
  });

  function handleSubmit(event: FormEvent) {
    event.preventDefault();
    if (!content.trim() && !file) return;
    mutate.mutate();
  }

  return (
    <Card padding="lg" className="grid gap-4" data-testid="analysis-import-tab">
      <div className="grid gap-1">
        <h2 className="text-title font-semibold text-fg-primary">{copy.importTitle}</h2>
        <p className="text-ui text-fg-secondary">{copy.importHint}</p>
      </div>

      <form className="grid gap-4" onSubmit={handleSubmit}>
        <div className="grid gap-3 sm:grid-cols-2">
          <Field label={copy.sourceKindLabel}>
            <Select
              value={sourceKind}
              onValueChange={(val) => setSourceKind(val as QuestionSourceKind)}
              options={SOURCE_KIND_KEYS.map((key) => ({
                value: key,
                label: copy.sourceKinds[key],
              }))}
            />
          </Field>
          <Field label={copy.metaTitle}>
            <TextInput value={title} onChange={(e) => setTitle(e.target.value)} maxLength={120} />
          </Field>
        </div>

        <div className="grid gap-3 sm:grid-cols-3 lg:grid-cols-5">
          <Field label={copy.metaYear}>
            <TextInput type="number" min="1990" max="2040" value={year} onChange={(e) => setYear(e.target.value)} />
          </Field>
          <Field label={copy.metaSitting}>
            <TextInput value={sitting} onChange={(e) => setSitting(e.target.value)} maxLength={32} />
          </Field>
          <Field label={copy.metaRegion}>
            <TextInput value={region} onChange={(e) => setRegion(e.target.value)} maxLength={32} />
          </Field>
          <Field label={copy.metaVariant}>
            <TextInput value={variant} onChange={(e) => setVariant(e.target.value)} maxLength={32} />
          </Field>
          <Field label={copy.metaSetNo}>
            <TextInput value={setNo} onChange={(e) => setSetNo(e.target.value)} maxLength={16} />
          </Field>
        </div>

        <Field label={copy.importFileLabel}>
          <input
            type="file"
            accept=".pdf,.txt,.md,.docx,.png,.jpg,.jpeg,.webp"
            onChange={(e) => setFile(e.target.files?.[0] ?? null)}
            className="text-caption text-fg-secondary"
          />
        </Field>

        <Field label={copy.metaContent}>
          <Textarea
            rows={5}
            value={content}
            onChange={(e) => setContent(e.target.value)}
            placeholder={copy.metaContentPlaceholder}
          />
        </Field>

        {resultText ? (
          <p role="status" className="text-ui font-medium text-ok-text">
            {resultText}
          </p>
        ) : null}
        {mutate.isError ? <Problem error={mutate.error} /> : null}

        <div className="flex justify-end">
          <Button
            type="submit"
            variant="primary"
            leftIcon={<FileUp size={15} aria-hidden="true" />}
            pending={mutate.isPending}
            disabled={!content.trim() && !file}
          >
            {mutate.isPending ? copy.importing : copy.importSubmit}
          </Button>
        </div>
      </form>
    </Card>
  );
}

function OralBankTab({ courseId }: { courseId: string }) {
  const queries = useQueryClient();
  const [currentOnly, setCurrentOnly] = useState(true);
  const [season, setSeason] = useState("");
  const [part, setPart] = useState("p1");
  const [rawPrompts, setRawPrompts] = useState("");

  const bank = useQuery({
    queryKey: [...analysisG2Keys.oralBank(courseId), currentOnly],
    queryFn: () => listOralBank(courseId, currentOnly),
    enabled: Boolean(courseId),
  });

  const addPrompts = useMutation({
    mutationFn: () => {
      const prompts = rawPrompts
        .split(/\r?\n/)
        .map((line) => line.trim())
        .filter(Boolean);
      return importOralBank(courseId, {
        season: season.trim() || undefined,
        part,
        prompts,
      });
    },
    onSuccess: () => {
      setRawPrompts("");
      toast.success(t.common.saved);
      void queries.invalidateQueries({ queryKey: analysisG2Keys.oralBank(courseId) });
    },
  });

  const items = bank.data?.items ?? [];

  return (
    <div className="grid gap-4" data-testid="analysis-oral-bank-tab">
      <Card padding="lg" className="grid gap-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="grid gap-1">
            <h2 className="text-title font-semibold text-fg-primary">{copy.oralTitle}</h2>
            <p className="text-ui text-fg-secondary">{copy.oralHint}</p>
          </div>
          <SegmentedControl<string>
            aria-label={copy.oralTitle}
            value={currentOnly ? "current" : "all"}
            onValueChange={(val) => setCurrentOnly(val === "current")}
            options={[
              { value: "current", label: copy.oralCurrentSeason },
              { value: "all", label: copy.oralAllSeasons },
            ]}
          />
        </div>

        <form
          className="grid gap-3"
          onSubmit={(e) => {
            e.preventDefault();
            if (!rawPrompts.trim()) return;
            addPrompts.mutate();
          }}
        >
          <div className="grid gap-3 sm:grid-cols-2">
            <Field label={copy.oralSeasonLabel}>
              <TextInput
                value={season}
                onChange={(e) => setSeason(e.target.value)}
                placeholder={copy.oralSeasonPlaceholder}
              />
            </Field>
            <Field label={copy.oralPartLabel}>
              <Select
                value={part}
                onValueChange={setPart}
                options={[
                  { value: "p1", label: "Part 1" },
                  { value: "p2", label: "Part 2" },
                  { value: "p3", label: "Part 3" },
                ]}
              />
            </Field>
          </div>
          <Field label={copy.oralInputLabel}>
            <Textarea rows={4} value={rawPrompts} onChange={(e) => setRawPrompts(e.target.value)} />
          </Field>
          {addPrompts.isError ? <Problem error={addPrompts.error} /> : null}
          <div className="flex justify-end">
            <Button type="submit" variant="primary" pending={addPrompts.isPending} disabled={!rawPrompts.trim()}>
              {copy.oralImportBtn}
            </Button>
          </div>
        </form>
      </Card>

      <Card padding="lg" className="grid gap-3">
        {bank.isPending ? <Loading /> : null}
        {bank.isError ? <Problem error={bank.error} onRetry={() => void bank.refetch()} /> : null}
        {!bank.isPending && items.length === 0 ? (
          <p className="text-ui text-fg-secondary">{copy.oralEmpty}</p>
        ) : (
          <ul className="grid gap-2">
            {items.map((item) => (
              <li
                key={item.id}
                className="flex flex-wrap items-center justify-between gap-2 rounded-md border border-line-subtle bg-surface-page px-3.5 py-2.5 text-ui"
              >
                <span className="text-fg-primary">{item.prompt_text ?? item.prompt ?? ""}</span>
                <div className="flex items-center gap-1.5">
                  <Badge tone={item.is_current_season ? "accent" : "neutral"}>{item.season}</Badge>
                  <Badge tone="neutral">{item.part}</Badge>
                </div>
              </li>
            ))}
          </ul>
        )}
      </Card>
    </div>
  );
}

function PracticeSummaryTab({ courseId }: { courseId: string }) {
  const queries = useQueryClient();
  const summaries = useQuery({
    queryKey: analysisG2Keys.practiceSummaries(courseId),
    queryFn: () => listPracticeSummaries(courseId),
    enabled: Boolean(courseId),
  });

  const runSummary = useMutation({
    mutationFn: () => createPracticeSummary(courseId),
    onSuccess: () => {
      toast.success(t.common.saved);
      void queries.invalidateQueries({ queryKey: analysisG2Keys.practiceSummaries(courseId) });
    },
  });

  const list = summaries.data ?? [];

  return (
    <div className="grid gap-4" data-testid="analysis-practice-summary-tab">
      <Card padding="lg" className="flex flex-wrap items-center justify-between gap-3">
        <div className="grid gap-1">
          <h2 className="text-title font-semibold text-fg-primary">{copy.practiceSumTitle}</h2>
          <p className="text-caption text-fg-secondary">{copy.practiceSumNote}</p>
        </div>
        <Button
          type="button"
          variant="primary"
          pending={runSummary.isPending}
          onClick={() => runSummary.mutate()}
        >
          {runSummary.isPending ? copy.practiceSumRunning : copy.practiceSumRun}
        </Button>
      </Card>

      {runSummary.isError ? <Problem error={runSummary.error} /> : null}
      {summaries.isPending ? <Loading /> : null}
      {summaries.isError ? <Problem error={summaries.error} onRetry={() => void summaries.refetch()} /> : null}

      {!summaries.isPending && list.length === 0 ? (
        <Card padding="lg">
          <p className="text-ui text-fg-secondary">{copy.practiceSumEmpty}</p>
        </Card>
      ) : (
        list.map((summary) => {
          const covered = summary.stats?.covered_kps ?? summary.covered_kps ?? [];
          const uncovered = summary.stats?.uncovered_kps ?? summary.uncovered_kps ?? [];
          const acc = summary.stats?.accuracy?.accuracy_rate ?? summary.accuracy ?? null;
          const methods = summary.summary?.methods ?? summary.methods ?? [];
          const traps = summary.summary?.error_traps ?? summary.error_traps ?? summary.traps ?? [];
          return (
            <Card key={summary.id} padding="lg" className="grid gap-4">
              <div className="flex flex-wrap items-center gap-2">
                {typeof acc === "number" ? (
                  <Badge tone="accent">{`${copy.practiceSumAccuracy}: ${formatPct(acc)}`}</Badge>
                ) : null}
                <Badge tone="neutral">{`${copy.practiceSumCoverage}: ${covered.length}`}</Badge>
              </div>

              {uncovered.length > 0 ? (
                <div className="grid gap-1.5">
                  <h3 className="text-ui font-semibold text-fg-primary">{copy.practiceSumUncovered}</h3>
                  <div className="flex flex-wrap gap-1.5">
                    {uncovered.map((kp) => (
                      <Badge key={kp.kp_id} tone="warn">{kp.kp_name ?? kp.name ?? kp.kp_id}</Badge>
                    ))}
                  </div>
                </div>
              ) : null}

              <div className="grid gap-4 md:grid-cols-2">
                <div className="grid gap-2">
                  <h3 className="text-ui font-semibold text-fg-primary">{copy.practiceSumMethods}</h3>
                  {methods.map((method, idx) => {
                    const citedIds = method.cited_item_ids ?? method.item_ids ?? [];
                    return (
                      <div key={`${method.title}-${idx}`} className="grid gap-1 rounded-md border border-line-subtle bg-surface-page p-3">
                        <strong className="text-ui font-medium text-fg-primary">{method.title}</strong>
                        <p className="text-caption text-fg-secondary">{method.detail ?? method.description ?? ""}</p>
                        <div className="flex flex-wrap gap-1 pt-1">
                          <span className="text-caption text-fg-tertiary">{copy.practiceSumCited}</span>
                          {citedIds.map((id) => (
                            <Badge key={id} tone="neutral">{id}</Badge>
                          ))}
                        </div>
                      </div>
                    );
                  })}
                </div>
                <div className="grid gap-2">
                  <h3 className="text-ui font-semibold text-fg-primary">{copy.practiceSumTraps}</h3>
                  {traps.map((trap, idx) => {
                    const citedIds = trap.cited_item_ids ?? trap.item_ids ?? [];
                    return (
                      <div key={`${trap.title}-${idx}`} className="grid gap-1 rounded-md border border-danger/25 bg-danger-soft/30 p-3">
                        <strong className="text-ui font-medium text-fg-primary">{trap.title}</strong>
                        <p className="text-caption text-fg-secondary">{trap.detail ?? trap.description ?? ""}</p>
                        <div className="flex flex-wrap gap-1 pt-1">
                          <span className="text-caption text-fg-tertiary">{copy.practiceSumCited}</span>
                          {citedIds.map((id) => (
                            <Badge key={id} tone="danger">{id}</Badge>
                          ))}
                        </div>
                      </div>
                    );
                  })}
                </div>
              </div>
            </Card>
          );
        })
      )}
    </div>
  );
}

function PaperReviewTab({ courseId }: { courseId: string }) {
  const queries = useQueryClient();
  const [title, setTitle] = useState("");
  const [file, setFile] = useState<File | null>(null);
  const [content, setContent] = useState("");
  const [visionChoice, setVisionChoice] = useState("default");
  const [maskHeader, setMaskHeader] = useState(false);
  const [selectedReviewId, setSelectedReviewId] = useState<string | null>(null);

  const reviewsQuery = useQuery({
    queryKey: analysisG2Keys.paperReviews(courseId),
    queryFn: () => listPaperReviews(courseId),
    enabled: Boolean(courseId),
  });

  const visionSelectOptions = useMemo(() => {
    const opts: Array<{ value: string; label: string; connectionId?: string | null; model?: string | null }> = [];
    const vo = reviewsQuery.data?.vision_options;
    if (vo?.default_vision) {
      opts.push({
        value: "default",
        label: `${copy.visionDefaultOption} (${vo.default_vision.label})`,
        connectionId: vo.default_vision.connection_id,
        model: vo.default_vision.model ?? null,
      });
    } else {
      opts.push({ value: "default", label: copy.visionDefaultOption, connectionId: null, model: null });
    }
    const locals = vo?.local_connections ?? vo?.local_options ?? [];
    if (locals.length > 0) {
      for (const local of locals) {
        opts.push({
          value: `local:${local.connection_id}`,
          label: `${copy.visionLocalOption} (${local.label})`,
          connectionId: local.connection_id,
          model: local.model ?? null,
        });
      }
    } else {
      opts.push({ value: "local", label: copy.visionLocalOption, connectionId: null, model: null });
    }
    return opts;
  }, [reviewsQuery.data?.vision_options]);

  const upload = useMutation({
    mutationFn: () => {
      const selectedOpt = visionSelectOptions.find((entry) => entry.value === visionChoice);
      return uploadPaperReview(courseId, {
        title: title.trim() || file?.name || copy.paperReviewTitle,
        file,
        content,
        vision_connection_id: selectedOpt?.connectionId ?? null,
        vision_model: selectedOpt?.model ?? null,
        mask_header: maskHeader,
      });
    },
    onSuccess: (created) => {
      setTitle("");
      setFile(null);
      setContent("");
      setSelectedReviewId(created.id);
      toast.success(t.common.saved);
      void queries.invalidateQueries({ queryKey: analysisG2Keys.paperReviews(courseId) });
    },
  });

  const reviews = useMemo(() => reviewsQuery.data?.reviews ?? [], [reviewsQuery.data?.reviews]);
  const activeReview: PaperReview | null = useMemo(
    () => reviews.find((entry) => entry.id === selectedReviewId) ?? reviews[0] ?? null,
    [reviews, selectedReviewId],
  );

  return (
    <div className="grid gap-5" data-testid="analysis-paper-review-tab">
      <Card padding="lg" className="grid gap-4">
        <div className="grid gap-1">
          <h2 className="text-title font-semibold text-fg-primary">{copy.paperReviewTitle}</h2>
          <p className="text-ui text-fg-secondary">{copy.paperReviewHint}</p>
        </div>

        <form
          className="grid gap-3.5"
          onSubmit={(e) => {
            e.preventDefault();
            if (!file && !content.trim()) return;
            upload.mutate();
          }}
        >
          <div className="grid gap-3 sm:grid-cols-2">
            <Field label={copy.metaTitle}>
              <TextInput value={title} onChange={(e) => setTitle(e.target.value)} maxLength={120} />
            </Field>
            <Field label={copy.visionProviderLabel}>
              <Select
                value={visionChoice}
                onValueChange={setVisionChoice}
                options={visionSelectOptions.map((opt) => ({ value: opt.value, label: opt.label }))}
              />
            </Field>
          </div>

          <input
            type="file"
            accept="image/*,.pdf"
            onChange={(e) => setFile(e.target.files?.[0] ?? null)}
            className="text-caption text-fg-secondary"
          />

          <Textarea
            rows={3}
            value={content}
            onChange={(e) => setContent(e.target.value)}
            placeholder={copy.metaContentPlaceholder}
          />

          <Checkbox
            checked={maskHeader}
            onChange={(e) => setMaskHeader(e.target.checked)}
            label={copy.maskHeaderToggle}
          />

          {upload.isError ? <Problem error={upload.error} /> : null}

          <div className="flex justify-end">
            <Button
              type="submit"
              variant="primary"
              leftIcon={<Upload size={15} aria-hidden="true" />}
              pending={upload.isPending}
              disabled={!file && !content.trim()}
            >
              {upload.isPending ? copy.uploadingPaper : copy.uploadPaperBtn}
            </Button>
          </div>
        </form>
      </Card>

      {reviews.length > 0 ? (
        <div className="flex flex-wrap gap-2">
          {reviews.map((review) => (
            <Button
              key={review.id}
              type="button"
              size="sm"
              variant={activeReview?.id === review.id ? "primary" : "secondary"}
              onClick={() => setSelectedReviewId(review.id)}
            >
              <FileText size={13} aria-hidden="true" />
              <span>{review.title}</span>
            </Button>
          ))}
        </div>
      ) : !reviewsQuery.isPending ? (
        <Card padding="md">
          <p className="text-ui text-fg-secondary">{copy.paperEmpty}</p>
        </Card>
      ) : null}

      {activeReview ? (
        <PaperReviewChecklist key={activeReview.id} courseId={courseId} review={activeReview} />
      ) : null}
    </div>
  );
}

function PaperReviewChecklist({ courseId, review }: { courseId: string; review: PaperReview }) {
  const queries = useQueryClient();
  const detailQuery = useQuery({
    queryKey: analysisG2Keys.paperReview(courseId, review.id),
    queryFn: () => getPaperReview(courseId, review.id),
    enabled: review.items === undefined,
  });

  const [confirmedReview, setConfirmedReview] = useState<PaperReview | null>(null);
  const [editsById, setEditsById] = useState<Record<string, Partial<PaperReviewItem>>>({});

  const baseItems = useMemo(
    () => confirmedReview?.items ?? review.items ?? detailQuery.data?.items ?? [],
    [confirmedReview?.items, review.items, detailQuery.data?.items],
  );
  const draftItems = useMemo(
    () => baseItems.map((row) => ({ ...row, ...(editsById[row.id] ?? {}) })),
    [baseItems, editsById],
  );

  const confirm = useMutation({
    mutationFn: () =>
      confirmPaperReview(
        courseId,
        review.id,
        draftItems.map((item) => ({
          item_id: item.item_id ?? item.id,
          earned_score: item.earned_score ?? item.score ?? null,
          score: item.score ?? item.earned_score ?? null,
          is_correct: item.is_correct,
          student_confirmed: item.student_confirmed,
          self_explanation: item.self_explanation ?? null,
          error_category:
            item.error_category ??
            item.error_tag ??
            item.suggested_error_category ??
            item.suggested_error_tag ??
            null,
        })),
      ),
    onSuccess: (updated) => {
      setConfirmedReview(updated);
      setEditsById({});
      queries.setQueryData(analysisG2Keys.paperReview(courseId, review.id), updated);
      toast.success(t.common.saved);
      void queries.invalidateQueries({ queryKey: analysisG2Keys.paperReviews(courseId) });
    },
  });

  function updateItem(id: string, patch: Partial<PaperReviewItem>) {
    setEditsById((prev) => ({ ...prev, [id]: { ...(prev[id] ?? {}), ...patch } }));
  }

  return (
    <Card padding="lg" className="grid gap-4" data-testid="paper-review-checklist">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h3 className="text-title font-semibold text-fg-primary">{copy.confirmChecklistTitle}</h3>
        {review.provider_label ? <Badge tone="info">{review.provider_label}</Badge> : null}
      </div>

      {review.items === undefined && detailQuery.isPending ? (
        <Loading />
      ) : detailQuery.isError ? (
        <Problem error={detailQuery.error} onRetry={() => void detailQuery.refetch()} />
      ) : draftItems.length === 0 ? (
        <p className="text-ui text-fg-secondary">{copy.emptySection}</p>
      ) : (
        <div className="grid gap-3">
          {draftItems.map((item) => {
            const scoreVal = item.earned_score ?? item.score;
            const currentErrTag =
              item.error_category ??
              item.error_tag ??
              item.suggested_error_category ??
              item.suggested_error_tag ??
              "concept";
            return (
              <div key={item.id} className="grid gap-3 rounded-lg border border-line-subtle bg-surface-page p-3.5">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex flex-wrap items-center gap-2">
                    <strong className="text-ui font-semibold text-fg-primary">
                      {`#${item.item_no ?? item.no ?? item.id}`}
                    </strong>
                    {item.kp_name ? <Badge tone="neutral">{item.kp_name}</Badge> : null}
                    <Badge tone={item.verifier_status === "verified" ? "ok" : "warn"}>
                      {item.verifier_status === "verified" ? copy.verifiedBadge : copy.unverifiedBadge}
                    </Badge>
                  </div>
                  <Checkbox
                    checked={item.student_confirmed}
                    onChange={(e) => updateItem(item.id, { student_confirmed: e.target.checked })}
                    label={copy.confirmedBadge}
                  />
                </div>

                {item.stem ? <p className="text-caption text-fg-secondary">{item.stem}</p> : null}

                <div className="grid gap-3 sm:grid-cols-3">
                  <Field label={copy.itemScoreLabel}>
                    <TextInput
                      type="number"
                      step="any"
                      value={scoreVal != null ? String(scoreVal) : ""}
                      onChange={(e) => {
                        const next = e.target.value.trim() === "" ? null : Number(e.target.value);
                        updateItem(item.id, { score: next, earned_score: next });
                      }}
                    />
                  </Field>
                  <div className="grid gap-1">
                    <span className="text-caption font-medium text-fg-secondary">{copy.itemCorrectLabel}</span>
                    <SegmentedControl<string>
                      aria-label={item.item_no ?? item.no ?? item.id}
                      value={item.is_correct ? "correct" : "wrong"}
                      onValueChange={(val) => updateItem(item.id, { is_correct: val === "correct" })}
                      options={[
                        { value: "correct", label: copy.itemCorrectLabel },
                        { value: "wrong", label: copy.itemWrongLabel },
                      ]}
                    />
                  </div>
                  <Field label={copy.errorTagLabel}>
                    <Select
                      value={currentErrTag}
                      onValueChange={(val) =>
                        updateItem(item.id, {
                          error_category: val as PaperErrorTag,
                          error_tag: val as PaperErrorTag,
                        })
                      }
                      options={ERROR_TAG_KEYS.map((key) => ({
                        value: key,
                        label: copy.errorTags[key],
                      }))}
                    />
                  </Field>
                </div>

                {!item.is_correct ? (
                  <Field label={copy.selfExplainLabel}>
                    <TextInput
                      value={item.self_explanation ?? ""}
                      placeholder={copy.selfExplainPlaceholder}
                      onChange={(e) => updateItem(item.id, { self_explanation: e.target.value })}
                    />
                  </Field>
                ) : null}
              </div>
            );
          })}

          {confirm.isError ? <Problem error={confirm.error} /> : null}

          <div className="flex justify-end">
            <Button type="button" variant="primary" pending={confirm.isPending} onClick={() => confirm.mutate()}>
              {copy.confirmItemsBtn}
            </Button>
          </div>
        </div>
      )}
    </Card>
  );
}

function normalizeVersionGateItem(item: VersionGateItem): VersionGateItem & { rule_status: RuleVersionStatus } {
  return {
    ...item,
    rule_status: item.rule_status ?? item.new_rule_status ?? "unknown",
  };
}

function mergeVersionGateItems(
  existing: VersionGateItem[],
  incoming: VersionGateItem[],
): Array<VersionGateItem & { rule_status: RuleVersionStatus }> {
  const byKey = new Map<string, VersionGateItem & { rule_status: RuleVersionStatus }>();
  const order: string[] = [];
  for (const raw of existing) {
    const norm = normalizeVersionGateItem(raw);
    const key = norm.item_id ?? norm.id ?? "";
    if (!key) continue;
    byKey.set(key, norm);
    order.push(key);
  }
  for (const raw of incoming) {
    const norm = normalizeVersionGateItem(raw);
    const key = norm.item_id ?? norm.id ?? "";
    if (!key) continue;
    const prev = byKey.get(key);
    if (prev) {
      byKey.set(key, { ...prev, ...norm, rule_status: norm.rule_status });
    } else {
      byKey.set(key, norm);
      order.push(key);
    }
  }
  return order.map((key) => byKey.get(key)!);
}

function VersionGateTab({
  courseId,
  initialItems,
}: {
  courseId: string;
  initialItems: VersionGateItem[];
}) {
  const queries = useQueryClient();
  const [items, setItems] = useState<Array<VersionGateItem & { rule_status: RuleVersionStatus }>>(() =>
    initialItems.map(normalizeVersionGateItem),
  );
  const [currentText, setCurrentText] = useState("");

  const displayedItems = items.length > 0 ? items : initialItems.map(normalizeVersionGateItem);

  const runCheck = useMutation({
    mutationFn: () => checkVersionGate(courseId),
    onSuccess: (res) => {
      setItems((res.items ?? res.outcomes ?? []).map(normalizeVersionGateItem));
      void queries.invalidateQueries({ queryKey: analysisG2Keys.report(courseId) });
    },
  });

  const runReverify = useMutation({
    mutationFn: () => reverifyVersionGate(courseId, currentText.trim() || undefined),
    onSuccess: (res) => {
      const incoming = res.items ?? res.outcomes ?? [];
      setItems((prev) => mergeVersionGateItems(prev.length > 0 ? prev : initialItems, incoming));
      toast.success(t.common.saved);
      void queries.invalidateQueries({ queryKey: analysisG2Keys.report(courseId) });
    },
  });

  const supersededCount = displayedItems.filter((i) => i.rule_status === "superseded").length;
  const unknownCount = displayedItems.filter((i) => i.rule_status === "unknown").length;
  const currentCount = displayedItems.filter((i) => i.rule_status === "current").length;

  return (
    <div className="grid gap-4" data-testid="analysis-version-gate-tab">
      <Card padding="lg" className="grid gap-4">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div className="grid gap-1">
            <div className="flex items-center gap-2">
              <Shield size={16} className="text-accent-strong" aria-hidden="true" />
              <h2 className="text-title font-semibold text-fg-primary">{copy.versionTitle}</h2>
            </div>
            <p className="text-ui text-fg-secondary">{copy.versionHint}</p>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <Badge tone="danger" data-testid="version-gate-superseded-count">
              {`${copy.versionStatus.superseded}: ${supersededCount}`}
            </Badge>
            <Badge tone="neutral" data-testid="version-gate-unknown-count">
              {`${copy.versionStatus.unknown}: ${unknownCount}`}
            </Badge>
            <Badge tone="ok" data-testid="version-gate-current-count">
              {`${copy.versionStatus.current}: ${currentCount}`}
            </Badge>
          </div>
        </div>

        <Textarea
          rows={3}
          value={currentText}
          onChange={(e) => setCurrentText(e.target.value)}
          placeholder={copy.metaContentPlaceholder}
        />

        <div className="flex flex-wrap justify-end gap-2">
          <Button
            type="button"
            variant="secondary"
            pending={runCheck.isPending}
            onClick={() => runCheck.mutate()}
          >
            {copy.refresh}
          </Button>
          <Button
            type="button"
            variant="primary"
            pending={runReverify.isPending}
            onClick={() => runReverify.mutate()}
            data-testid="version-gate-reverify-btn"
          >
            {runReverify.isPending ? copy.versionReverifying : copy.versionReverify}
          </Button>
        </div>
        {runCheck.isError ? <Problem error={runCheck.error} /> : null}
        {runReverify.isError ? <Problem error={runReverify.error} /> : null}
      </Card>

      <Card padding="lg" className="grid gap-3">
        {displayedItems.length === 0 ? (
          <p className="text-ui text-fg-secondary">{copy.versionEmpty}</p>
        ) : (
          <ul className="grid gap-2.5">
            {displayedItems.map((item, idx) => {
              const id = item.item_id ?? item.id ?? String(idx);
              const firstRef = item.rule_refs?.[0];
              const matchedRule = item.matched_rule ?? firstRef?.name ?? firstRef?.matched_label ?? null;
              const replacedBy = item.replaced_by ?? firstRef?.replaced_by ?? null;
              return (
                <li
                  key={id}
                  data-rule-status={item.rule_status}
                  className="grid gap-1.5 rounded-lg border border-line-subtle bg-surface-page p-3.5"
                >
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="flex flex-wrap items-center gap-2">
                      <Badge tone={ruleStatusTone(item.rule_status)} data-testid={`rule-badge-${item.rule_status}`}>
                        {copy.versionStatus[item.rule_status]}
                      </Badge>
                      {item.paper_name ? (
                        <span className="text-caption text-fg-tertiary">{item.paper_name}</span>
                      ) : null}
                    </div>
                    <span className="text-caption font-mono text-fg-tertiary">{id}</span>
                  </div>
                  {item.stem ? <p className="text-ui text-fg-primary">{item.stem}</p> : null}
                  {matchedRule ? (
                    <p className="text-caption text-danger-text">
                      {copy.versionSupersededNote
                        .replace("{rule}", matchedRule)
                        .replace("{replacement}", replacedBy ?? "-")}
                    </p>
                  ) : null}
                  {item.note ? <p className="text-caption text-fg-secondary">{item.note}</p> : null}
                </li>
              );
            })}
          </ul>
        )}
      </Card>
    </div>
  );
}
