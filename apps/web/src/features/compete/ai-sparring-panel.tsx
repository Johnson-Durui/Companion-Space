import { useState } from "react";
import { useMutation, useQuery } from "@tanstack/react-query";
import {
  Badge,
  Button,
  Card,
  EmptyState,
  Field,
  SegmentedControl,
  Sparkles,
  TextInput,
  TrendingUp,
} from "../../ui";
import t from "../../locales/zh-CN.json";
import {
  competeKeys,
  getAiWeeklyLeague,
  startAiSparringMatch,
  type AiSparringMatch,
  type AiSparringPersona,
} from "./api";
import { formatDurationMs, formatSignedDeltaPercent } from "./compete-helpers";

const sparringCopy = t.compete.aiSparring;
const leagueCopy = t.compete.aiLeague;

export interface AiSparringPanelProps {
  courseId: string;
  primaryTheme?: boolean;
  defaultItemIds?: string[];
}

export function AiSparringPanel({
  courseId,
  primaryTheme = false,
  defaultItemIds = ["item-1", "item-2", "item-3", "item-4", "item-5"],
}: AiSparringPanelProps) {
  const [persona, setPersona] = useState<AiSparringPersona>("steady");
  const [itemsInput, setItemsInput] = useState(defaultItemIds.join(", "));
  const [match, setMatch] = useState<AiSparringMatch | null>(null);
  const [showPrimaryBoard, setShowPrimaryBoard] = useState(false);

  const leagueQuery = useQuery({
    queryKey: competeKeys.aiLeague(courseId, primaryTheme),
    queryFn: () => getAiWeeklyLeague(courseId, primaryTheme),
    enabled: Boolean(courseId),
  });

  const matchMutation = useMutation({
    mutationFn: () => {
      const itemIds = itemsInput
        .split(/[,\n\s]+/)
        .map((id) => id.trim())
        .filter(Boolean);
      return startAiSparringMatch({
        space_id: courseId,
        item_ids: itemIds.length > 0 ? itemIds : defaultItemIds,
        persona,
      });
    },
    onSuccess: (result) => {
      setMatch(result);
    },
  });

  const league = leagueQuery.data;
  const leagueHiddenForPrimary = Boolean(league?.peer_board_hidden_by_default && !showPrimaryBoard);

  return (
    <div className="grid gap-5" data-testid="ai-sparring-panel">
      <Card padding="md" className="grid gap-4">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div className="grid gap-1">
            <div className="flex flex-wrap items-center gap-2">
              <h2 className="text-title font-semibold text-fg-primary">{sparringCopy.title}</h2>
              <Badge tone="info" data-ai-partner="true">
                {t.compete.aiBadge}
              </Badge>
            </div>
            <p className="text-ui text-fg-secondary">{sparringCopy.subtitle}</p>
          </div>
          <SegmentedControl
            value={persona}
            onValueChange={setPersona}
            aria-label={sparringCopy.personaLabel}
            options={[
              { value: "steady", label: sparringCopy.personaSteady },
              { value: "daring", label: sparringCopy.personaDaring },
            ]}
          />
        </div>

        <div className="grid gap-3 sm:grid-cols-[1fr_auto] sm:items-end">
          <Field label={t.compete.common.selectItems}>
            <TextInput
              value={itemsInput}
              onChange={(event) => setItemsInput(event.target.value)}
              aria-label={t.compete.common.selectItems}
            />
          </Field>
          <Button
            variant="primary"
            pending={matchMutation.isPending}
            onClick={() => matchMutation.mutate()}
          >
            <Sparkles size={15} aria-hidden="true" />
            <span>{matchMutation.isPending ? sparringCopy.matching : sparringCopy.matchBtn}</span>
          </Button>
        </div>

        {matchMutation.isError ? (
          <p role="alert" className="text-ui text-danger-text">
            {t.compete.common.error}
          </p>
        ) : null}

        {match ? (
          <div
            data-testid="ai-sparring-card"
            className="grid gap-3 rounded-lg border border-info bg-info-soft/40 p-4"
          >
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex flex-wrap items-center gap-2">
                <Badge tone="info" data-ai-partner="true">
                  {match.ai_badge || t.compete.aiBadge}
                </Badge>
                <strong className="text-ui font-semibold text-fg-primary">
                  {sparringCopy.vsLabel}: {match.partner_name}
                </strong>
                <Badge tone="neutral">
                  {match.persona === "steady"
                    ? sparringCopy.personaSteady
                    : sparringCopy.personaDaring}
                </Badge>
              </div>
              <span className="text-caption text-fg-secondary">
                {sparringCopy.targetAccuracy.replace(
                  "{pct}",
                  String(Math.round(match.target_accuracy * 100)),
                )}{" "}
                ·{" "}
                {sparringCopy.avgPace.replace(
                  "{sec}",
                  String(
                    match.total_count > 0
                      ? (match.total_ms / match.total_count / 1000).toFixed(1)
                      : "0",
                  ),
                )}
              </span>
            </div>

            <p className="text-caption text-fg-secondary">{t.compete.aiPartnerNote}</p>

            <ol className="grid gap-1.5 sm:grid-cols-2 lg:grid-cols-3">
              {match.turns.map((turn) => (
                <li
                  key={`${turn.index}-${turn.item_id}`}
                  className="flex items-center justify-between gap-2 rounded-md border border-line-subtle bg-surface-card px-3 py-2 text-caption"
                >
                  <span className="font-medium text-fg-primary">
                    #{turn.index + 1} · {turn.item_id}
                  </span>
                  <span className="inline-flex items-center gap-1.5 font-mono text-fg-secondary">
                    <Badge tone={turn.is_correct ? "ok" : "retry"}>
                      {turn.is_correct ? "✓" : "✗"}
                    </Badge>
                    <span>{formatDurationMs(turn.elapsed_ms)}</span>
                  </span>
                </li>
              ))}
            </ol>
          </div>
        ) : null}
      </Card>

      <Card padding="md" className="grid gap-4" data-testid="ai-weekly-league">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div className="grid gap-1">
            <div className="flex flex-wrap items-center gap-2">
              <TrendingUp size={18} className="text-accent" aria-hidden="true" />
              <h2 className="text-title font-semibold text-fg-primary">{leagueCopy.title}</h2>
              {league ? <Badge tone="neutral">{league.week_key}</Badge> : null}
            </div>
            <p className="text-ui text-fg-secondary">{leagueCopy.subtitle}</p>
          </div>
          <Badge tone="accent" data-ranking-basis={league?.ranking_basis ?? "mastery_improvement"}>
            {leagueCopy.improvementRule}
          </Badge>
        </div>

        <p className="rounded-md border border-line-subtle bg-surface-page px-3 py-2 text-caption text-fg-secondary">
          {t.compete.noLastPlaceNote}
        </p>

        {leagueHiddenForPrimary ? (
          <div className="flex flex-wrap items-center justify-between gap-3 rounded-md border border-line-subtle bg-surface-sunken p-4">
            <p className="text-ui text-fg-secondary">{t.compete.noLastPlaceNote}</p>
            <Button size="sm" variant="secondary" onClick={() => setShowPrimaryBoard(true)}>
              {t.compete.tabs.sparring}
            </Button>
          </div>
        ) : league && league.entries.length > 0 ? (
          <div className="overflow-x-auto">
            <table className="w-full border-collapse text-left text-ui">
              <thead>
                <tr className="border-b border-line-subtle text-caption text-fg-tertiary">
                  <th className="py-2 pr-3 font-medium">{leagueCopy.rankCol}</th>
                  <th className="py-2 pr-3 font-medium">{leagueCopy.memberCol}</th>
                  <th className="py-2 text-right font-medium">{leagueCopy.deltaCol}</th>
                </tr>
              </thead>
              <tbody>
                {league.entries.map((entry) => (
                  <tr
                    key={entry.participant_id}
                    data-league-row={entry.is_ai ? "ai" : "self"}
                    className="border-b border-line-subtle last:border-b-0"
                  >
                    <td className="py-2.5 pr-3 font-mono font-semibold text-fg-primary">
                      #{entry.rank}
                    </td>
                    <td className="py-2.5 pr-3">
                      <div className="flex flex-wrap items-center gap-2">
                        <span className="font-medium text-fg-primary">{entry.display_name}</span>
                        {entry.is_ai ? (
                          <Badge tone="info" data-ai-partner="true">
                            {entry.ai_badge || t.compete.aiBadge}
                          </Badge>
                        ) : null}
                        {entry.is_self ? (
                          <Badge tone="accent">{leagueCopy.youBadge}</Badge>
                        ) : null}
                      </div>
                    </td>
                    <td className="py-2.5 text-right font-mono font-semibold text-ok-text">
                      {formatSignedDeltaPercent(entry.mastery_improvement)}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : (
          <EmptyState title={leagueCopy.empty} />
        )}
      </Card>
    </div>
  );
}
