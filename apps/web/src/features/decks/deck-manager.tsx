import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useNavigate } from "react-router";
import { Loading, Problem } from "../../app/ui";
import {
  Badge,
  Button,
  Card,
  Download,
  FileDropzone,
  Layers,
  Play,
  Sparkles,
  Trash2,
  Wand2,
  toast,
} from "../../ui";
import t from "../../locales/zh-CN.json";
import { courseKeys } from "../courses/api";
import {
  analyzeCourseDeck,
  deckKeys,
  deleteCourseDeck,
  exportCourseDeckUrl,
  generateCourseDeck,
  listCourseDecks,
  openCourseDeckLesson,
  uploadCourseDeck,
  type DeckStatus,
  type SlideDeckSummary,
} from "./api";

const copy = t.decks;

function statusBadgeTone(status: DeckStatus): "ok" | "accent" | "warn" | "neutral" {
  if (status === "ready") return "ok";
  if (status === "analyzing") return "accent";
  if (status === "failed") return "warn";
  return "neutral";
}

function statusLabelOf(status: DeckStatus): string {
  if (status === "ready") return copy.statusReady;
  if (status === "analyzing") return copy.statusAnalyzing;
  if (status === "failed") return copy.statusFailed;
  return copy.statusPending;
}

export function CourseDeckManager({ courseId }: { courseId: string }) {
  const navigate = useNavigate();
  const queries = useQueryClient();
  const [activeActionId, setActiveActionId] = useState<string | null>(null);

  const decks = useQuery({
    queryKey: deckKeys.all(courseId),
    queryFn: () => listCourseDecks(courseId),
    enabled: Boolean(courseId),
  });

  const uploadMutation = useMutation({
    mutationFn: (file: File) => uploadCourseDeck(courseId, file, { autoAnalyze: false }),
    onSuccess: (created) => {
      toast.success(t.common.saved);
      queries.setQueryData(deckKeys.one(courseId, created.id), created);
      void queries.invalidateQueries({ queryKey: deckKeys.all(courseId) });
      void queries.invalidateQueries({ queryKey: courseKeys.materials(courseId) });
      void queries.invalidateQueries({ queryKey: courseKeys.journey(courseId) });
    },
  });

  const generateMutation = useMutation({
    mutationFn: () => generateCourseDeck(courseId, { target_slides: 8 }),
    onSuccess: (created) => {
      toast.success(t.common.saved);
      queries.setQueryData(deckKeys.one(courseId, created.id), created);
      void queries.invalidateQueries({ queryKey: deckKeys.all(courseId) });
      void queries.invalidateQueries({ queryKey: courseKeys.map(courseId) });
    },
  });

  const analyzeMutation = useMutation({
    mutationFn: async (deckId: string) => {
      setActiveActionId(deckId);
      return analyzeCourseDeck(courseId, deckId, false);
    },
    onSuccess: (updated) => {
      toast.success(t.common.saved);
      queries.setQueryData(deckKeys.one(courseId, updated.id), updated);
      void queries.invalidateQueries({ queryKey: deckKeys.all(courseId) });
      void queries.invalidateQueries({ queryKey: courseKeys.map(courseId) });
    },
    onSettled: () => setActiveActionId(null),
  });

  const startLessonMutation = useMutation({
    mutationFn: async (deckId: string) => {
      setActiveActionId(deckId);
      return openCourseDeckLesson(courseId, deckId, true);
    },
    onSuccess: (res) => {
      void queries.invalidateQueries({ queryKey: deckKeys.all(courseId) });
      void navigate(`/lessons/${res.lesson.id}`, {
        state: { fromLobby: true, autoStartAudio: true },
      });
    },
    onSettled: () => setActiveActionId(null),
  });

  const removeMutation = useMutation({
    mutationFn: (deckId: string) => deleteCourseDeck(courseId, deckId),
    onSuccess: () => {
      toast.success(t.common.saved);
      void queries.invalidateQueries({ queryKey: deckKeys.all(courseId) });
    },
  });

  function handleDrop(files: File[]) {
    const first = files[0];
    if (first) uploadMutation.mutate(first);
  }

  const deckList: SlideDeckSummary[] = decks.data ?? [];

  return (
    <Card padding="lg" className="grid gap-4" data-testid="course-deck-manager">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="grid gap-1">
          <div className="flex items-center gap-2">
            <Layers size={18} className="text-accent-strong" aria-hidden="true" />
            <h2 className="text-title font-semibold text-fg-primary">{copy.heading}</h2>
          </div>
          <p className="text-caption text-fg-secondary sm:text-ui">{copy.subtitle}</p>
        </div>
        <Button
          variant="secondary"
          leftIcon={<Wand2 size={15} aria-hidden="true" />}
          pending={generateMutation.isPending}
          data-testid="generate-ai-deck-btn"
          onClick={() => generateMutation.mutate()}
        >
          {generateMutation.isPending ? copy.generating : copy.generateBtn}
        </Button>
      </div>

      <FileDropzone
        onFiles={handleDrop}
        accept=".pptx,.pdf"
        disabled={uploadMutation.isPending}
        title={copy.uploadDropTitle}
        description={copy.uploadDropDesc}
        buttonLabel={copy.uploadBtn}
      />

      {uploadMutation.isError ? <Problem error={uploadMutation.error} /> : null}
      {generateMutation.isError ? <Problem error={generateMutation.error} /> : null}
      {analyzeMutation.isError ? <Problem error={analyzeMutation.error} /> : null}
      {startLessonMutation.isError ? <Problem error={startLessonMutation.error} /> : null}

      {decks.isPending ? <Loading /> : null}
      {decks.isError ? <Problem error={decks.error} onRetry={() => void decks.refetch()} /> : null}

      {!decks.isPending && deckList.length === 0 ? (
        <div className="rounded-md border border-line-subtle bg-surface-page px-4 py-3.5">
          <p className="text-ui font-medium text-fg-primary">{copy.emptyTitle}</p>
          <p className="mt-0.5 text-caption text-fg-secondary">{copy.emptyBody}</p>
        </div>
      ) : null}

      {deckList.length > 0 ? (
        <ul className="grid gap-3" data-testid="deck-list">
          {deckList.map((deck) => {
            const busyThis =
              activeActionId === deck.id && (analyzeMutation.isPending || startLessonMutation.isPending);
            return (
              <li
                key={deck.id}
                data-testid={`deck-card-${deck.id}`}
                className="grid gap-2.5 rounded-md border border-line-subtle bg-surface-page p-3.5"
              >
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex min-w-0 flex-wrap items-center gap-2">
                    <strong className="truncate text-ui font-semibold text-fg-primary">{deck.title}</strong>
                    <Badge tone="neutral">
                      {deck.origin === "generated" ? copy.originGenerated : copy.originUploaded}
                    </Badge>
                    <Badge tone={statusBadgeTone(deck.status)}>{statusLabelOf(deck.status)}</Badge>
                    <span className="text-caption tabular-nums text-fg-tertiary">
                      {copy.slideCount.replace("{count}", String(deck.slide_count))}
                    </span>
                  </div>

                  <div className="flex flex-wrap items-center gap-2">
                    {deck.status !== "ready" ? (
                      <Button
                        variant="secondary"
                        size="sm"
                        leftIcon={<Sparkles size={14} aria-hidden="true" />}
                        pending={analyzeMutation.isPending && activeActionId === deck.id}
                        disabled={busyThis}
                        data-testid={`analyze-deck-${deck.id}`}
                        onClick={() => analyzeMutation.mutate(deck.id)}
                        className="min-h-11 sm:min-h-9"
                      >
                        {analyzeMutation.isPending && activeActionId === deck.id ? copy.analyzing : copy.analyzeBtn}
                      </Button>
                    ) : null}
                    <Button
                      variant="primary"
                      size="sm"
                      leftIcon={<Play size={14} aria-hidden="true" />}
                      pending={startLessonMutation.isPending && activeActionId === deck.id}
                      disabled={busyThis}
                      data-testid={`open-deck-lesson-${deck.id}`}
                      onClick={() => startLessonMutation.mutate(deck.id)}
                      className="min-h-11 sm:min-h-9"
                    >
                      {startLessonMutation.isPending && activeActionId === deck.id
                        ? copy.startingLesson
                        : copy.startLessonBtn}
                    </Button>
                    <a
                      href={exportCourseDeckUrl(courseId, deck.id)}
                      download
                      data-testid={`export-deck-${deck.id}`}
                      className="inline-flex min-h-11 items-center gap-1.5 rounded-md border border-line-control bg-surface-card px-3 text-caption font-medium text-fg-primary hover:bg-surface-sunken sm:min-h-9 sm:px-2.5"
                    >
                      <Download size={14} aria-hidden="true" />
                      <span>{copy.exportPptxBtn}</span>
                    </a>
                    <Button
                      variant="ghost"
                      size="sm"
                      leftIcon={<Trash2 size={14} aria-hidden="true" />}
                      disabled={busyThis || removeMutation.isPending}
                      onClick={() => removeMutation.mutate(deck.id)}
                      className="min-h-11 sm:min-h-9"
                    >
                      {copy.removeBtn}
                    </Button>
                  </div>
                </div>

                {deck.summary?.overview ? (
                  <p className="text-caption leading-relaxed text-fg-secondary">{deck.summary.overview}</p>
                ) : null}
              </li>
            );
          })}
        </ul>
      ) : null}
    </Card>
  );
}
