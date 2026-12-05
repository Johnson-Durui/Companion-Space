import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Loading, Problem } from "../../app/ui";
import {
  Badge,
  Button,
  CheckCircle2,
  Dialog,
  FileDropzone,
  Sparkles,
  Wand2,
  toast,
} from "../../ui";
import t from "../../locales/zh-CN.json";
import {
  analyzeCourseDeck,
  attachDeckToLesson,
  deckKeys,
  generateCourseDeck,
  listCourseDecks,
  uploadCourseDeck,
  type SlideDeckSummary,
} from "./api";

const copy = t.decks;

export interface ClassroomDeckDrawerProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  courseId: string;
  lessonId?: string | null;
  planItemId?: string | null;
  activeDeckId?: string | null;
  onSelectDeck: (deckId: string | null) => void;
}

export function ClassroomDeckDrawer({
  open,
  onOpenChange,
  courseId,
  lessonId,
  planItemId,
  activeDeckId,
  onSelectDeck,
}: ClassroomDeckDrawerProps) {
  const queries = useQueryClient();
  const [busyId, setBusyId] = useState<string | null>(null);

  const decks = useQuery({
    queryKey: deckKeys.all(courseId),
    queryFn: () => listCourseDecks(courseId),
    enabled: open && Boolean(courseId),
  });

  const bindDeck = async (deckId: string | null) => {
    if (lessonId) {
      await attachDeckToLesson(lessonId, deckId, 1);
    }
    onSelectDeck(deckId);
    onOpenChange(false);
  };

  const uploadMutation = useMutation({
    mutationFn: async (file: File) => {
      const created = await uploadCourseDeck(courseId, file, { autoAnalyze: true });
      return created;
    },
    onSuccess: async (created) => {
      queries.setQueryData(deckKeys.one(courseId, created.id), created);
      await queries.invalidateQueries({ queryKey: deckKeys.all(courseId) });
      await bindDeck(created.id);
      toast.success(t.common.saved);
    },
  });

  const generateMutation = useMutation({
    mutationFn: () =>
      generateCourseDeck(courseId, {
        plan_item_id: planItemId ?? undefined,
        target_slides: 8,
      }),
    onSuccess: async (created) => {
      queries.setQueryData(deckKeys.one(courseId, created.id), created);
      await queries.invalidateQueries({ queryKey: deckKeys.all(courseId) });
      await bindDeck(created.id);
      toast.success(t.common.saved);
    },
  });

  const attachMutation = useMutation({
    mutationFn: async (deck: SlideDeckSummary) => {
      setBusyId(deck.id);
      if (deck.status !== "ready") {
        const analyzed = await analyzeCourseDeck(courseId, deck.id, false);
        queries.setQueryData(deckKeys.one(courseId, deck.id), analyzed);
        await queries.invalidateQueries({ queryKey: deckKeys.all(courseId) });
      }
      await bindDeck(deck.id);
    },
    onSettled: () => setBusyId(null),
  });

  const detachMutation = useMutation({
    mutationFn: () => bindDeck(null),
  });

  const list = decks.data ?? [];

  return (
    <Dialog open={open} onOpenChange={onOpenChange} title={copy.drawerTitle} size="lg">
      <div className="grid gap-4" data-testid="classroom-deck-drawer">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <p className="text-caption text-fg-secondary sm:text-ui">{copy.drawerSubtitle}</p>
          <div className="flex flex-wrap items-center gap-2">
            {activeDeckId ? (
              <Button
                variant="ghost"
                size="sm"
                pending={detachMutation.isPending}
                data-testid="detach-deck-btn"
                onClick={() => detachMutation.mutate()}
              >
                {copy.detachBtn}
              </Button>
            ) : null}
            <Button
              variant="secondary"
              size="sm"
              leftIcon={<Wand2 size={15} aria-hidden="true" />}
              pending={generateMutation.isPending}
              data-testid="drawer-generate-deck-btn"
              onClick={() => generateMutation.mutate()}
            >
              {generateMutation.isPending ? copy.generating : copy.generateBtn}
            </Button>
          </div>
        </div>

        <FileDropzone
          onFiles={(files) => {
            if (files[0]) uploadMutation.mutate(files[0]);
          }}
          accept=".pptx,.pdf"
          disabled={uploadMutation.isPending}
          title={copy.uploadDropTitle}
          description={copy.uploadDropDesc}
          buttonLabel={copy.uploadBtn}
        />

        {uploadMutation.isError ? <Problem error={uploadMutation.error} /> : null}
        {generateMutation.isError ? <Problem error={generateMutation.error} /> : null}
        {attachMutation.isError ? <Problem error={attachMutation.error} /> : null}

        {decks.isPending ? <Loading /> : null}

        {list.length > 0 ? (
          <ul className="grid max-h-[42dvh] gap-2.5 overflow-y-auto pr-1">
            {list.map((deck) => {
              const isAttached = activeDeckId === deck.id;
              return (
                <li
                  key={deck.id}
                  data-testid={`drawer-deck-${deck.id}`}
                  className="flex flex-wrap items-center justify-between gap-3 rounded-md border border-line-subtle bg-surface-page p-3"
                >
                  <div className="grid min-w-0 gap-0.5">
                    <div className="flex flex-wrap items-center gap-2">
                      <strong className="truncate text-ui font-semibold text-fg-primary">{deck.title}</strong>
                      <Badge tone="neutral">
                        {deck.origin === "generated" ? copy.originGenerated : copy.originUploaded}
                      </Badge>
                      {isAttached ? (
                        <Badge tone="ok">
                          <CheckCircle2 size={12} />
                          <span>{copy.attachedBadge}</span>
                        </Badge>
                      ) : null}
                    </div>
                    <span className="text-caption text-fg-tertiary">
                      {copy.slideCount.replace("{count}", String(deck.slide_count))}
                      {deck.summary?.overview ? ` · ${deck.summary.overview.slice(0, 48)}` : ""}
                    </span>
                  </div>

                  <Button
                    variant={isAttached ? "secondary" : "primary"}
                    size="sm"
                    leftIcon={<Sparkles size={14} aria-hidden="true" />}
                    pending={attachMutation.isPending && busyId === deck.id}
                    data-testid={`attach-deck-${deck.id}`}
                    onClick={() => attachMutation.mutate(deck)}
                    className="min-h-11 sm:min-h-9"
                  >
                    {isAttached ? copy.attachedBadge : copy.attachBtn}
                  </Button>
                </li>
              );
            })}
          </ul>
        ) : !decks.isPending ? (
          <p className="text-caption text-fg-secondary">{copy.emptyBody}</p>
        ) : null}
      </div>
    </Dialog>
  );
}
