import { useMemo, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Link, Navigate, useNavigate, useParams, useSearchParams } from "react-router";
import { LessonText } from "@companion-space/board";
import { Loading, Problem } from "../../app/ui";
import {
  Badge,
  Button,
  Card,
  Checkbox,
  ChevronRight,
  Dialog,
  EmptyState,
  Play,
  RotateCcw,
  Select,
  TutorAvatar,
} from "../../ui";
import t from "../../locales/zh-CN.json";
import { resolveCharacterStill } from "../characters/video-config";
import { createPointPlanItem } from "../classroom/lesson-api";
import { courseKeys } from "../courses/api";
import { progressKeys } from "../progress/api";
import { useActiveTutor } from "../tutors/use-active-tutor";
import {
  getMistakes,
  getReview,
  mistakesKey,
  reviewKey,
  type MistakeCard,
} from "./api";
import {
  formatRecordedMistakeAnswer,
  ReviewCardContext,
  ReviewQuestionNote,
  ReviewSourceCitations,
  ReviewVariantBadge,
} from "./card-context";
import { ReviewCardRunner } from "./review-card-runner";

const copy = t.review;
const viz = t.loopViz;
const dateFmt = new Intl.DateTimeFormat("zh-CN", { month: "short", day: "numeric" });

export default function Review({ embedded = false }: { embedded?: boolean } = {}) {
  const courseId = useParams().courseId ?? "";
  const [params] = useSearchParams();
  const plan = params.get("plan");
  const navigate = useNavigate();
  const queries = useQueryClient();
  const { tutor } = useActiveTutor();

  const [kpId, setKpId] = useState("");
  const [since, setSince] = useState("");
  const [archived, setArchived] = useState(false);
  const [redoCard, setRedoCard] = useState<MistakeCard | null>(null);

  const queue = useQuery({
    queryKey: reviewKey(courseId, null),
    queryFn: () => getReview(courseId, null),
    enabled: Boolean(courseId) && !plan,
  });

  // Unfiltered mistake list keeps KP filter options intact even after selecting a KP
  const allMistakes = useQuery({
    queryKey: mistakesKey(courseId, "", "", archived),
    queryFn: () => getMistakes(courseId, "", "", archived),
    enabled: Boolean(courseId) && !plan,
  });

  const mistakes = useQuery({
    queryKey: mistakesKey(courseId, kpId, since, archived),
    queryFn: () => getMistakes(courseId, kpId, since, archived),
    enabled: Boolean(courseId) && !plan,
  });

  const reteach = useMutation({
    mutationFn: (targetKpId: string) => createPointPlanItem(courseId, targetKpId),
    onSuccess: (created) => navigate(`/plan-items/${created.plan_item_id}/lesson`),
  });

  const kpOptions = useMemo(() => {
    const entries = new Map<string, string>();
    for (const card of allMistakes.data?.cards ?? []) {
      if (card.kp_id) entries.set(card.kp_id, card.kp_name || card.kp_id);
    }
    return [
      { value: "__all__", label: copy.all },
      ...Array.from(entries.entries()).map(([value, label]) => ({ value, label })),
    ];
  }, [allMistakes.data]);

  const groupedMistakes = useMemo(() => {
    const groups: Array<{ kpId: string | null; kpName: string; cards: MistakeCard[] }> = [];
    const map = new Map<string, { kpId: string | null; kpName: string; cards: MistakeCard[] }>();
    for (const card of mistakes.data?.cards ?? []) {
      const key = card.kp_id || "__none__";
      let group = map.get(key);
      if (!group) {
        group = { kpId: card.kp_id, kpName: card.kp_name || viz.ungroupedUnit, cards: [] };
        map.set(key, group);
        groups.push(group);
      }
      group.cards.push(card);
    }
    return groups;
  }, [mistakes.data]);

  if (plan) {
    return <Navigate to={`/plan-items/${encodeURIComponent(plan)}/lesson`} replace />;
  }

  const dueCards = queue.data?.cards ?? [];
  const dueCount = dueCards.length;
  const duePreviewCards = dueCards.slice(0, 3);

  return (
    <div className="grid min-w-0 gap-5" data-testid="review-page">
      {!embedded ? (
        <div className="grid gap-1">
          <div className="flex items-center gap-1 text-caption text-fg-tertiary">
            <Link className="-my-2 inline-flex min-h-11 items-center py-2 hover:text-fg-primary sm:my-0 sm:min-h-0 sm:py-0" to={`/courses/${courseId}`}>
              {copy.course}
            </Link>
            <ChevronRight size={14} aria-hidden="true" />
            <span>{copy.heading}</span>
          </div>
          <h1 className="text-headline font-semibold text-fg-primary">{copy.heading}</h1>
          <p className="text-ui text-fg-secondary">{copy.lead}</p>
        </div>
      ) : null}

      {/* Due Review Hero Card */}
      <Card padding="lg" className="cs-featured-card grid gap-4" data-testid="review-due-card">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <span className="inline-flex items-center gap-1.5 text-caption font-semibold text-accent-strong">
            <RotateCcw size={13} aria-hidden="true" />
            <span>{viz.reviewDueHeading}</span>
          </span>
          <Badge tone={dueCount > 0 ? "accent" : "neutral"}>
            {dueCount} {copy.cards}
          </Badge>
        </div>

        {queue.isPending ? (
          <Loading />
        ) : queue.isError ? (
          <Problem error={queue.error} onRetry={() => void queue.refetch()} />
        ) : dueCount > 0 ? (
          <div className="grid min-w-0 gap-4">
            <div className="flex flex-wrap items-center justify-between gap-4">
              <div className="flex items-center gap-3">
                {tutor ? <TutorAvatar src={tutor.appearance.src} name={tutor.name} size="md" /> : null}
                <div className="grid gap-0.5">
                  <h2 className="text-title font-semibold text-fg-primary">
                    {viz.reviewDueCount.replace("{count}", String(dueCount))}
                  </h2>
                  <p className="text-ui text-fg-secondary">{copy.lead}</p>
                </div>
              </div>
              <Link
                className="button primary min-h-11 w-full justify-center sm:w-auto"
                to={`/courses/${courseId}/review/session`}
                data-testid="start-review-session"
              >
                <Play size={15} aria-hidden="true" />
                <span>{viz.reviewStartSession}</span>
              </Link>
            </div>

            {duePreviewCards.length > 0 ? (
              <ul data-testid="review-due-preview" className="grid min-w-0 gap-2.5">
                {duePreviewCards.map((card) => (
                  <li
                    key={card.id}
                    data-testid="review-due-preview-item"
                    className="grid min-w-0 gap-2 rounded-md border border-line-subtle bg-surface-page p-3.5"
                  >
                    {card.kp_name || card.is_variant ? (
                      <div className="flex flex-wrap items-center gap-1.5">
                        {card.kp_name ? <Badge tone="neutral">{card.kp_name}</Badge> : null}
                        <ReviewVariantBadge isVariant={card.is_variant} />
                      </div>
                    ) : null}
                    <div className="line-clamp-2 break-words text-ui font-medium text-fg-primary [&_p]:m-0">
                      <LessonText source={card.item?.stem || card.front} />
                    </div>
                    <ReviewCardContext card={card} compact />
                  </li>
                ))}
              </ul>
            ) : null}
          </div>
        ) : (
          <EmptyState
            visual={
              tutor ? (() => {
                const emptyStill = resolveCharacterStill(tutor, "empty_state");
                return (
                  <TutorAvatar
                    src={emptyStill.url}
                    still={emptyStill.still}
                    name={tutor.name}
                    size="lg"
                  />
                );
              })() : undefined
            }
            title={copy.empty}
            description={t.tutorsGallery.emptyReviewLine}
          />
        )}
      </Card>

      {/* Mistake Book grouped by KP */}
      <Card padding="lg" className="cs-bento-card grid gap-4" data-testid="mistake-book">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="grid gap-0.5">
            <span className="text-caption text-fg-tertiary">{copy.history}</span>
            <h2 className="text-title font-semibold text-fg-primary">{copy.mistakes}</h2>
          </div>
          <div className="grid w-full gap-2.5 sm:flex sm:w-auto sm:flex-wrap sm:items-center sm:gap-3">
            <div className="w-full sm:min-w-[160px] sm:w-auto">
              <Select
                aria-label={copy.knowledgePoint}
                value={kpId || "__all__"}
                onValueChange={(next) => setKpId(next === "__all__" ? "" : next)}
                options={kpOptions}
              />
            </div>
            <label className="grid gap-1 text-caption text-fg-secondary sm:inline-flex sm:items-center sm:gap-2">
              <span>{copy.since}</span>
              <input
                type="date"
                value={since}
                onChange={(event) => setSince(event.target.value)}
                className="min-h-11 w-full rounded-md border border-line-default bg-surface-card px-2.5 text-[16px] text-fg-primary sm:min-h-10 sm:w-auto sm:text-ui"
              />
            </label>
            <Checkbox
              label={copy.archived}
              checked={archived}
              onChange={(event) => setArchived(event.target.checked)}
            />
          </div>
        </div>

        {reteach.isError ? <Problem error={reteach.error} /> : null}
        {mistakes.isPending ? (
          <Loading />
        ) : mistakes.isError ? (
          <Problem error={mistakes.error} onRetry={() => void mistakes.refetch()} />
        ) : groupedMistakes.length === 0 ? (
          <p className="py-4 text-center text-ui text-fg-secondary">{viz.mistakeEmpty}</p>
        ) : (
          <div className="grid gap-5">
            {groupedMistakes.map((group) => (
              <section key={group.kpId ?? "__none__"} className="grid gap-2.5">
                <div className="flex flex-wrap items-center justify-between gap-2 border-b border-line-subtle pb-2">
                  <div className="flex items-center gap-2">
                    <h3 className="text-body font-semibold text-fg-primary">{group.kpName}</h3>
                    <Badge tone="neutral">
                      {viz.mistakeGroupCount.replace("{count}", String(group.cards.length))}
                    </Badge>
                  </div>
                  {group.kpId && group.cards[0]?.kp_active !== false ? (
                    <Button
                      variant="ghost"
                      size="sm"
                      pending={reteach.isPending && reteach.variables === group.kpId}
                      leftIcon={<RotateCcw size={14} aria-hidden="true" />}
                      onClick={() => reteach.mutate(group.kpId!)}
                    >
                      {viz.mistakeReteach}
                    </Button>
                  ) : null}
                </div>

                <div className="grid gap-3">
                  {group.cards.map((entry) => {
                    const verdictKey = entry.original_mistake?.verdict;
                    const verdictLabel = verdictKey
                      ? (t.classroom.verdicts[verdictKey as keyof typeof t.classroom.verdicts] ?? verdictKey)
                      : "";
                    const created = entry.original_mistake?.created_at
                      ? dateFmt.format(new Date(entry.original_mistake.created_at))
                      : "";
                    return (
                      <article
                        key={entry.id}
                        data-testid="mistake-item"
                        className="grid gap-2 rounded-md border border-line-subtle bg-surface-page p-3.5"
                      >
                        <div className="flex flex-wrap items-center justify-between gap-2 text-caption text-fg-tertiary">
                          <div className="flex flex-wrap items-center gap-2">
                            {verdictLabel ? <Badge tone="retry">{verdictLabel}</Badge> : null}
                            <ReviewVariantBadge isVariant={entry.is_variant} />
                            {created ? <time>{created}</time> : null}
                          </div>
                        </div>
                        <div className="text-body font-medium text-fg-primary [&_p]:m-0">
                          <LessonText source={entry.item?.stem || entry.front} />
                        </div>
                        <ReviewQuestionNote card={entry} />
                        <div className="flex flex-wrap gap-x-5 gap-y-1 text-caption text-fg-secondary">
                          <span>
                            {copy.original}：{formatRecordedMistakeAnswer(entry) ?? copy.unknown}
                          </span>
                          {entry.original_mistake?.detail?.gap ? (
                            <span>
                              {copy.reason}：{entry.original_mistake.detail.gap}
                            </span>
                          ) : null}
                        </div>
                        {entry.is_variant && entry.original_mistake?.original_stem ? (
                          <div className="break-words text-caption text-fg-tertiary [&_p]:inline [&_p]:m-0">
                            <span>{copy.originalStem}：</span>
                            <LessonText source={entry.original_mistake.original_stem} />
                          </div>
                        ) : null}
                        <ReviewSourceCitations citations={entry.source_citations} compact />
                        <div className="flex flex-wrap items-center gap-2 pt-1">
                          {entry.question_state === "withdrawn" ? null : (
                            <Button
                              variant="secondary"
                              size="sm"
                              onClick={() => setRedoCard(entry)}
                              className="min-h-11 sm:min-h-9"
                            >
                              {viz.mistakeRedo}
                            </Button>
                          )}
                          {entry.kp_id && entry.kp_active !== false ? (
                            <Button
                              variant="ghost"
                              size="sm"
                              pending={reteach.isPending && reteach.variables === entry.kp_id}
                              leftIcon={<RotateCcw size={14} aria-hidden="true" />}
                              onClick={() => reteach.mutate(entry.kp_id!)}
                              className="min-h-11 sm:min-h-9"
                            >
                              {viz.mistakeReteach}
                            </Button>
                          ) : null}
                        </div>
                      </article>
                    );
                  })}
                </div>
              </section>
            ))}
          </div>
        )}
      </Card>

      {/* Single-mistake Redo Dialog */}
      <Dialog
        open={Boolean(redoCard)}
        onOpenChange={(open) => {
          if (!open) setRedoCard(null);
        }}
        title={viz.mistakeRedoTitle}
        size="md"
      >
        {redoCard ? (
          <ReviewCardRunner
            key={redoCard.id}
            card={redoCard}
            nextLabel={t.connectWizard.done}
            onSettled={() => {
              void queries.invalidateQueries({ queryKey: ["courses", courseId, "mistakes"] });
              void queries.invalidateQueries({ queryKey: ["courses", courseId, "review"] });
              void queries.invalidateQueries({ queryKey: progressKeys.course(courseId) });
              void queries.invalidateQueries({ queryKey: courseKeys.dashboard });
            }}
            onAdvance={() => setRedoCard(null)}
          />
        ) : null}
      </Dialog>
    </div>
  );
}
