import "./error-book-print.css";
import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Badge, Button, Card, EmptyState, FileText, RefreshCw, Switch } from "../../ui";
import t from "../../locales/zh-CN.json";
import { QrSvgGraphic } from "../compete/qr-svg-graphic";
import { getPrintableErrorBook, specialtyKeys } from "./api";

const copy = t.specialties.printableErrorBook;

export interface ErrorBookPrintPanelProps {
  courseId: string;
}

export function ErrorBookPrintPanel({ courseId }: ErrorBookPrintPanelProps) {
  const [includeDictation, setIncludeDictation] = useState(true);
  const [showAnswerKey, setShowAnswerKey] = useState(false);

  const bookQuery = useQuery({
    queryKey: [...specialtyKeys.errorBookPrint(courseId), includeDictation] as const,
    queryFn: () =>
      getPrintableErrorBook(courseId, {
        include_dictation: includeDictation,
      }),
    enabled: Boolean(courseId),
  });

  const payload = bookQuery.data;

  return (
    <div className="grid gap-4" data-testid="error-book-print-panel">
      <Card padding="md" className="cs-print-hidden grid gap-4">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div className="grid gap-1">
            <h2 className="text-title font-semibold text-fg-primary">{copy.title}</h2>
            <p className="text-ui text-fg-secondary">{copy.subtitle}</p>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <Button
              size="sm"
              variant="secondary"
              onClick={() => void bookQuery.refetch()}
            >
              <RefreshCw size={14} aria-hidden="true" />
              <span>{copy.refreshBtn}</span>
            </Button>
            <Button
              size="sm"
              variant="primary"
              disabled={!payload || payload.items.length === 0}
              onClick={() => window.print()}
            >
              <FileText size={14} aria-hidden="true" />
              <span>{copy.printBtn}</span>
            </Button>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-6">
          <Switch
            checked={includeDictation}
            onCheckedChange={setIncludeDictation}
            label={t.specialties.tabs.dictation}
          />
          <Switch
            checked={showAnswerKey}
            onCheckedChange={setShowAnswerKey}
            label={t.courses.answer}
          />
        </div>
      </Card>

      {payload && payload.items.length > 0 ? (
        <div className="cs-error-book-sheet" data-testid="printable-error-book-sheet">
          <div className="flex flex-wrap items-center justify-between gap-2 border-b border-line-default pb-2">
            <h3 className="text-title font-semibold text-fg-primary">
              {payload.course_name} · {copy.title}
            </h3>
            <span className="text-caption text-fg-secondary">{payload.item_count}</span>
          </div>

          {payload.items.map((item) => {
            const opts = Array.isArray(item.options)
              ? item.options
              : item.options
                ? Object.entries(item.options).map(([key, text]) => ({ key, text }))
                : [];
            return (
              <article
                key={`${item.card_id}-${item.number}`}
                className="cs-error-book-item"
                data-error-book-item={item.number}
              >
                <div className="cs-error-book-header">
                  <div className="grid gap-1.5">
                    <div className="flex flex-wrap items-center gap-2">
                      <Badge tone="accent">#{item.number}</Badge>
                      {item.kp_name ? (
                        <Badge tone="neutral">
                          {copy.itemMeta.replace("{kp}", item.kp_name)}
                        </Badge>
                      ) : null}
                    </div>
                    <p className="text-body font-medium text-fg-primary">{item.stem}</p>
                    {opts.length > 0 ? (
                      <ul className="grid gap-1 text-ui text-fg-secondary">
                        {opts.map((opt) => (
                          <li key={opt.key}>
                            {opt.key}. {opt.text}
                          </li>
                        ))}
                      </ul>
                    ) : null}
                  </div>

                  <div className="grid justify-items-center gap-1" data-error-qr="true">
                    <QrSvgGraphic
                      modules={item.qr_modules}
                      svg={item.qr_svg}
                      label={copy.qrScanHint}
                      sizePx={84}
                      className="cs-error-book-qr"
                    />
                    <a
                      href={item.deep_link}
                      className="max-w-24 text-center text-caption text-fg-tertiary underline"
                    >
                      {copy.qrScanHint}
                    </a>
                  </div>
                </div>

                <div
                  className="cs-error-book-answer-space"
                  data-blank-space="true"
                  data-layout={item.blank_space.layout}
                  style={{ minHeight: `${Math.max(24, item.blank_space.min_height_mm)}mm` }}
                >
                  <span className="text-caption text-fg-tertiary">{copy.blankSpaceLabel}</span>
                </div>
              </article>
            );
          })}

          {showAnswerKey && payload.answer_key.length > 0 ? (
            <section className="cs-error-book-answer-key grid gap-2 border-t border-line-default pt-4">
              <h3 className="text-title font-semibold text-fg-primary">{t.courses.answer}</h3>
              <ol className="grid gap-2">
                {payload.answer_key.map((entry) => (
                  <li
                    key={`${entry.number}-${entry.item_id}`}
                    className="rounded-md border border-line-subtle bg-surface-page px-3 py-2 text-ui"
                  >
                    <strong>#{entry.number}. </strong>
                    <span>{entry.solution}</span>
                  </li>
                ))}
              </ol>
            </section>
          ) : null}
        </div>
      ) : (
        <EmptyState title={copy.empty} />
      )}
    </div>
  );
}
