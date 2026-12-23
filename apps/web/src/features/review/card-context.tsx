import { LessonText } from "@companion-space/board";
import { Badge, BookOpen, History, Sparkles } from "../../ui";
import t from "../../locales/zh-CN.json";
import type { ReviewCard, SourceCitation } from "./api";

const copy = t.review;
const dateFmt = new Intl.DateTimeFormat("zh-CN", { month: "short", day: "numeric" });

function normalizedCardOptions(card: ReviewCard): Array<{ key: string; text: string }> {
  const raw = card.item?.options;
  if (!raw) return [];
  return Array.isArray(raw) ? raw : Object.entries(raw).map(([key, text]) => ({ key, text }));
}

export function cleanCitationExcerpt(raw?: string): string {
  if (!raw) return "";
  return raw
    .replace(/<!--[\s\S]*?-->/g, " ")
    .replace(/<!--[\s\S]*$/g, "")
    .replace(/(^|\s)#{1,6}\s+/g, "$1")
    .replace(/\s+/g, " ")
    .trim();
}

export function formatRecordedMistakeAnswer(card: ReviewCard): string | undefined {
  const mistake = card.original_mistake;
  if (mistake?.verdict !== "incorrect") return undefined;
  const raw = mistake.answer ?? mistake.detail?.answer ?? mistake.detail?.value;
  if (raw === undefined || raw === null) return undefined;
  const parts: unknown[] = Array.isArray(raw) ? raw : [raw];
  const values = parts.filter((part): part is string | number =>
    (typeof part === "string" && part.trim() !== "") ||
    (typeof part === "number" && Number.isFinite(part)),
  );
  if (values.length === 0 || values.length !== parts.length) return undefined;
  if (card.is_variant) {
    return values.map(String).join("；");
  }
  const options = normalizedCardOptions(card);
  return values
    .map(String)
    .map((value) => {
      const selected = options.find((option) => option.key === value);
      return selected ? `${value}. ${selected.text}` : value;
    })
    .join("；");
}

export function formatPreviousAttemptText(card: ReviewCard): string | undefined {
  const mistake = card.original_mistake;
  if (!mistake) return undefined;
  const recorded = formatRecordedMistakeAnswer(card);
  if (recorded) return recorded;
  if (mistake.verdict === "dont_know") return copy.dontKnowRecord;
  if (mistake.verdict === "revealed") return copy.revealedRecord;
  if (mistake.verdict === "incorrect") return copy.unknown;
  return undefined;
}

export function formatCitationLabel(citation: SourceCitation): string {
  const title = (citation.title || citation.filename || "").trim();
  const page =
    typeof citation.page_no === "number" && Number.isFinite(citation.page_no)
      ? copy.citationPage.replace("{page}", String(citation.page_no))
      : "";
  if (title && page) return `${title} · ${page}`;
  return title || page || (citation.material_id ?? "").trim();
}

function formatMistakeDate(value: string | null | undefined): string {
  if (!value) return "";
  const parsed = Date.parse(value);
  if (!Number.isFinite(parsed)) return "";
  return dateFmt.format(new Date(parsed));
}

/** Says why a question is not asked for now, or why only its text is left. */
export function ReviewQuestionNote({ card }: { card: ReviewCard }) {
  const key = card.question_reason ?? card.question_state;
  const note = key ? copy.questionNotes[key as keyof typeof copy.questionNotes] : undefined;
  return note ? <p className="m-0 text-caption text-fg-secondary" data-testid="question-note">{note}</p> : null;
}

export function ReviewVariantBadge({ isVariant }: { isVariant?: boolean }) {
  if (!isVariant) return null;
  return (
    <Badge tone="accent" data-testid="review-variant-badge">
      <Sparkles size={12} aria-hidden="true" />
      <span>{copy.variantBadge}</span>
    </Badge>
  );
}

export function ReviewSourceCitations({
  citations,
  compact = false,
}: {
  citations?: SourceCitation[];
  compact?: boolean;
}) {
  const valid = (citations ?? [])
    .map((entry) => ({
      entry,
      label: formatCitationLabel(entry),
      excerpt: cleanCitationExcerpt(entry.excerpt),
    }))
    .filter((item) => Boolean(item.label || item.excerpt));
  if (valid.length === 0) return null;
  const shown = compact ? valid.slice(0, 2) : valid;

  return (
    <div
      data-testid="review-source-citations"
      className="grid min-w-0 gap-1.5 rounded-md border border-line-subtle bg-surface-page/80 px-3 py-2 text-caption text-fg-secondary"
    >
      <div className="inline-flex items-center gap-1.5 font-semibold text-fg-primary">
        <BookOpen size={13} className="shrink-0 text-accent-strong" aria-hidden="true" />
        <span>{copy.sourceCitations}</span>
      </div>
      <ul className="grid min-w-0 gap-1">
        {shown.map(({ entry, label, excerpt }, index) => (
          <li
            key={`${entry.material_id ?? "src"}-${entry.page_no ?? index}-${index}`}
            className="grid min-w-0 gap-0.5"
          >
            {label ? (
              <span className="break-words font-medium text-fg-primary">{label}</span>
            ) : null}
            {excerpt ? (
              <div
                data-testid="review-source-excerpt"
                className={
                  compact
                    ? "line-clamp-1 break-words text-fg-tertiary [&_p]:m-0"
                    : "line-clamp-2 break-words text-fg-secondary [&_p]:m-0"
                }
              >
                <LessonText source={excerpt} />
              </div>
            ) : null}
          </li>
        ))}
      </ul>
    </div>
  );
}

export function ReviewCardContext({
  card,
  compact = false,
}: {
  card: ReviewCard;
  compact?: boolean;
}) {
  const isVariant = Boolean(card.is_variant);
  const attemptText = formatPreviousAttemptText(card);
  const gap = card.original_mistake?.detail?.gap?.trim() ?? "";
  const originalStem = isVariant ? (card.original_mistake?.original_stem?.trim() ?? "") : "";
  const created = formatMistakeDate(card.original_mistake?.created_at);
  const citations = (card.source_citations ?? []).filter(
    (entry) => Boolean(formatCitationLabel(entry) || cleanCitationExcerpt(entry.excerpt)),
  );

  const showVariantHint = isVariant && !compact;
  const hasMistakeContext = Boolean(attemptText || gap || originalStem);
  if (!showVariantHint && !hasMistakeContext && citations.length === 0) {
    return null;
  }

  return (
    <div data-testid="review-card-context" className="grid min-w-0 gap-2">
      {showVariantHint ? (
        <p
          data-testid="review-variant-hint"
          className="inline-flex items-center gap-1.5 text-caption font-medium text-accent-strong"
        >
          <Sparkles size={13} className="shrink-0" aria-hidden="true" />
          <span>{copy.variantHint}</span>
        </p>
      ) : null}

      {hasMistakeContext ? (
        <div
          data-testid="review-original-mistake"
          className="grid min-w-0 gap-1 rounded-md border border-line-subtle bg-surface-sunken/55 px-3 py-2 text-caption text-fg-secondary"
        >
          <div className="flex flex-wrap items-center justify-between gap-2">
            <span className="inline-flex min-w-0 items-center gap-1.5 break-words">
              <History size={13} className="shrink-0 text-fg-tertiary" aria-hidden="true" />
              <strong className="font-semibold text-fg-primary">{copy.previousAttempt}：</strong>
              <span>{attemptText ?? copy.unknown}</span>
            </span>
            {created ? <time className="text-fg-tertiary">{created}</time> : null}
          </div>
          {gap ? (
            <p className="break-words text-fg-secondary">
              <strong className="font-medium text-fg-primary">{copy.reason}：</strong>
              <span>{gap}</span>
            </p>
          ) : null}
          {originalStem ? (
            <div
              data-testid="review-original-stem"
              className={
                compact
                  ? "line-clamp-1 break-words text-fg-tertiary [&_p]:inline [&_p]:m-0"
                  : "break-words text-fg-tertiary [&_p]:inline [&_p]:m-0"
              }
            >
              <strong className="font-medium text-fg-secondary">{copy.originalStem}：</strong>
              <LessonText source={originalStem} />
            </div>
          ) : null}
        </div>
      ) : null}

      <ReviewSourceCitations citations={citations} compact={compact} />
    </div>
  );
}
