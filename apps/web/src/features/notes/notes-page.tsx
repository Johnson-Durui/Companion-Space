import { useState, type FormEvent } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Link, useParams } from "react-router";
import { BoardBlock, type Block } from "@companion-space/board";
import { Loading, Problem } from "../../app/ui";
import {
  Badge,
  Button,
  Card,
  Check,
  ConfirmDialog,
  Download,
  Drawer,
  EmptyState,
  ExternalLink,
  Field,
  FileText,
  Layers,
  Menu,
  MoreHorizontal,
  Pencil,
  Plus,
  Select,
  Sparkles,
  TextInput,
  Textarea,
  Trash2,
  X,
  toast,
} from "../../ui";
import t from "../../locales/zh-CN.json";
import { courseKeys } from "../courses/api";
import {
  addNoteBlock,
  createCourseNote,
  createFlashcardFromNoteBlock,
  deleteCourseNote,
  deleteNoteBlock,
  getCourseNote,
  listCourseNotes,
  noteExportUrl,
  notesKeys,
  suggestNoteAdditions,
  updateNoteBlock,
  type CourseNoteDetail,
  type NoteBlockItem,
  type NoteSuggestionItem,
} from "./api";

const copy = t.notes;

const VALID_BOARD_TYPES = new Set<Block["type"]>([
  "title",
  "text",
  "math",
  "list",
  "table",
  "code",
  "callout",
  "steps",
  "diagram",
  "plot",
  "sketch",
  "image",
]);

function toBoardBlock(item: Pick<NoteBlockItem, "id" | "block_type" | "title" | "content">): Block {
  const safeType: Block["type"] = VALID_BOARD_TYPES.has(item.block_type as Block["type"])
    ? (item.block_type as Block["type"])
    : "text";
  return {
    id: item.id,
    type: safeType,
    title: item.title ?? undefined,
    content: item.content,
  };
}

const BLOCK_TYPE_OPTIONS = Object.entries(copy.blockTypes).map(([value, label]) => ({ value, label }));

function BlockSourceBadge({
  courseId,
  sourceRef,
}: {
  courseId: string;
  sourceRef: Record<string, unknown> | null | undefined;
}) {
  if (!sourceRef) return null;
  const kind = typeof sourceRef.kind === "string" ? sourceRef.kind : "";
  if (kind === "material_page") {
    const materialId = typeof sourceRef.material_id === "string" ? sourceRef.material_id : "";
    const pageNo = typeof sourceRef.page_no === "number" ? sourceRef.page_no : 0;
    const title = typeof sourceRef.material_title === "string" ? sourceRef.material_title : t.courses.source;
    if (materialId && pageNo > 0) {
      return (
        <Link
          to={`/courses/${courseId}/materials/${materialId}/read?page=${pageNo}`}
          className="inline-flex items-center gap-1 rounded-pill border border-line-subtle bg-surface-card px-2.5 py-0.5 text-caption text-accent-strong hover:underline"
        >
          <span>
            {copy.sourceCite.replace("{title}", title).replace("{page}", String(pageNo))}
          </span>
          <ExternalLink size={11} aria-hidden="true" />
        </Link>
      );
    }
  }
  if (kind === "lesson") {
    const lessonId = typeof sourceRef.lesson_id === "string" ? sourceRef.lesson_id : "";
    return lessonId ? (
      <Link
        to={`/lessons/${lessonId}/history`}
        className="inline-flex items-center gap-1 rounded-pill border border-line-subtle bg-surface-card px-2.5 py-0.5 text-caption text-fg-secondary hover:text-fg-primary"
      >
        <span>{copy.sourceClassroom}</span>
        <ExternalLink size={11} aria-hidden="true" />
      </Link>
    ) : (
      <Badge tone="neutral">{copy.sourceClassroom}</Badge>
    );
  }
  if (kind === "solve") {
    const solveId = typeof sourceRef.solve_session_id === "string" ? sourceRef.solve_session_id : "";
    return solveId ? (
      <Link
        to={`/courses/${courseId}/solve?session=${solveId}`}
        className="inline-flex items-center gap-1 rounded-pill border border-line-subtle bg-surface-card px-2.5 py-0.5 text-caption text-fg-secondary hover:text-fg-primary"
      >
        <span>{copy.sourceSolve}</span>
        <ExternalLink size={11} aria-hidden="true" />
      </Link>
    ) : (
      <Badge tone="neutral">{copy.sourceSolve}</Badge>
    );
  }
  return null;
}

function NoteBlockCard({
  courseId,
  block,
  busy,
  onSaveEdit,
  onDelete,
  onMakeFlashcard,
}: {
  courseId: string;
  block: NoteBlockItem;
  busy: boolean;
  onSaveEdit: (title: string, content: string) => void;
  onDelete: () => void;
  onMakeFlashcard: () => void;
}) {
  const [editing, setEditing] = useState(false);
  const [editTitle, setEditTitle] = useState(block.title ?? "");
  const [editContent, setEditContent] = useState(block.content);

  function submitEdit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!editContent.trim()) return;
    onSaveEdit(editTitle.trim(), editContent.trim());
    setEditing(false);
  }

  return (
    <div
      data-testid={`note-block-${block.id}`}
      className="grid gap-2.5 rounded-md border border-line-subtle bg-surface-page p-3.5"
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex flex-wrap items-center gap-1.5">
          <Badge tone="neutral">
            {copy.blockTypes[block.block_type as keyof typeof copy.blockTypes] ?? block.block_type}
          </Badge>
          <BlockSourceBadge courseId={courseId} sourceRef={block.source_ref} />
        </div>

        <div className="flex flex-wrap items-center gap-1">
          <Button
            variant="ghost"
            size="sm"
            disabled={busy}
            leftIcon={<Layers size={14} aria-hidden="true" />}
            onClick={onMakeFlashcard}
            data-testid={`flashcard-block-${block.id}`}
            className="min-h-11 sm:min-h-9"
          >
            {copy.toFlashcard}
          </Button>
          <Button
            variant="ghost"
            size="sm"
            disabled={busy}
            leftIcon={<Pencil size={14} aria-hidden="true" />}
            onClick={() => {
              setEditTitle(block.title ?? "");
              setEditContent(block.content);
              setEditing((prev) => !prev);
            }}
            className="min-h-11 sm:min-h-9"
          >
            {copy.editBlock}
          </Button>
          <Button
            variant="ghost"
            size="sm"
            disabled={busy}
            leftIcon={<Trash2 size={14} aria-hidden="true" />}
            onClick={onDelete}
            className="min-h-11 sm:min-h-9"
          >
            {copy.deleteBlock}
          </Button>
        </div>
      </div>

      {editing ? (
        <form className="grid gap-2.5" onSubmit={submitEdit}>
          <TextInput
            value={editTitle}
            placeholder={copy.blockTitlePlaceholder}
            maxLength={120}
            onChange={(event) => setEditTitle(event.target.value)}
            className="text-[16px] sm:text-ui"
          />
          <Textarea
            value={editContent}
            rows={4}
            maxLength={8000}
            onChange={(event) => setEditContent(event.target.value)}
            className="text-[16px] sm:text-ui"
            required
          />
          <div className="flex flex-wrap items-center gap-2">
            <Button type="submit" variant="primary" size="sm" pending={busy} disabled={!editContent.trim()} className="min-h-11 sm:min-h-9">
              {t.common.save}
            </Button>
            <Button type="button" variant="secondary" size="sm" onClick={() => setEditing(false)} className="min-h-11 sm:min-h-9">
              {t.common.cancel}
            </Button>
          </div>
        </form>
      ) : (
        <BoardBlock
          block={toBoardBlock(block)}
          progressiveSteps={false}
          reducedMotion
          showTools
          labels={{
            renderError: t.classroom.boardRenderError,
            viewSource: t.classroom.boardViewSource,
            imageAlt: t.classroom.boardImageAlt,
            copy: t.classroom.boardCopy,
            copied: t.classroom.boardCopied,
            plotReset: t.classroom.boardPlotReset,
            plotPlay: t.classroom.boardPlotPlay,
            plotPause: t.classroom.boardPlotPause,
          }}
        />
      )}
    </div>
  );
}

export default function NotesPage() {
  const courseId = useParams().courseId ?? "";
  const queries = useQueryClient();
  const [selectedNoteId, setSelectedNoteId] = useState<string>("");
  const [newTitle, setNewTitle] = useState("");
  const [blockType, setBlockType] = useState("text");
  const [blockTitle, setBlockTitle] = useState("");
  const [blockContent, setBlockContent] = useState("");
  const [deleteOpen, setDeleteOpen] = useState(false);
  const [notebooksOpen, setNotebooksOpen] = useState(false);
  const [suggestions, setSuggestions] = useState<NoteSuggestionItem[]>([]);
  const [suggestEmptyNotice, setSuggestEmptyNotice] = useState(false);

  const listQuery = useQuery({
    queryKey: notesKeys.list(courseId),
    queryFn: () => listCourseNotes(courseId),
    enabled: Boolean(courseId),
  });

  const activeNoteId =
    selectedNoteId && listQuery.data?.some((item) => item.id === selectedNoteId)
      ? selectedNoteId
      : (listQuery.data?.[0]?.id ?? "");

  const detailQuery = useQuery({
    queryKey: notesKeys.one(courseId, activeNoteId),
    queryFn: () => getCourseNote(courseId, activeNoteId),
    enabled: Boolean(courseId && activeNoteId),
  });

  function syncNote(detail: CourseNoteDetail) {
    queries.setQueryData(notesKeys.one(courseId, detail.id), detail);
    void queries.invalidateQueries({ queryKey: notesKeys.list(courseId), exact: true });
  }

  const createMutation = useMutation({
    mutationFn: () => createCourseNote(courseId, { title: newTitle.trim() }),
    onSuccess: (created) => {
      setNewTitle("");
      setSelectedNoteId(created.id);
      setNotebooksOpen(false);
      setSuggestions([]);
      setSuggestEmptyNotice(false);
      syncNote(created);
      toast.success(t.common.saved);
    },
  });

  const deleteNoteMutation = useMutation({
    mutationFn: (noteId: string) => deleteCourseNote(courseId, noteId),
    onSuccess: (_, noteId) => {
      setDeleteOpen(false);
      setSuggestions([]);
      queries.removeQueries({ queryKey: notesKeys.one(courseId, noteId), exact: true });
      if (selectedNoteId === noteId) setSelectedNoteId("");
      void queries.invalidateQueries({ queryKey: notesKeys.list(courseId), exact: true });
      toast.success(t.common.saved);
    },
  });

  const addBlockMutation = useMutation({
    mutationFn: (payload: { block_type: string; title?: string | null; content: string }) =>
      addNoteBlock(courseId, activeNoteId, payload),
    onSuccess: (updated) => {
      syncNote(updated);
    },
  });

  const updateBlockMutation = useMutation({
    mutationFn: ({ blockId, title, content }: { blockId: string; title: string; content: string }) =>
      updateNoteBlock(courseId, activeNoteId, blockId, { title, content }),
    onSuccess: (updated) => {
      syncNote(updated);
      toast.success(t.common.saved);
    },
  });

  const deleteBlockMutation = useMutation({
    mutationFn: (blockId: string) => deleteNoteBlock(courseId, activeNoteId, blockId),
    onSuccess: (updated) => {
      syncNote(updated);
      toast.success(t.common.saved);
    },
  });

  const suggestMutation = useMutation({
    mutationFn: () => suggestNoteAdditions(courseId, activeNoteId),
    onSuccess: (items) => {
      setSuggestions(items);
      setSuggestEmptyNotice(items.length === 0);
    },
  });

  const flashcardMutation = useMutation({
    mutationFn: (blockId: string) => createFlashcardFromNoteBlock(courseId, activeNoteId, blockId),
    onSuccess: () => {
      void queries.invalidateQueries({ queryKey: courseKeys.dashboard });
      toast.success(copy.flashcardCreated);
    },
  });

  function handleCreateNote(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!newTitle.trim()) return;
    createMutation.mutate();
  }

  function handleAddBlock(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!blockContent.trim() || !activeNoteId) return;
    addBlockMutation.mutate(
      {
        block_type: blockType,
        title: blockTitle.trim() || null,
        content: blockContent.trim(),
      },
      {
        onSuccess: () => {
          setBlockTitle("");
          setBlockContent("");
          toast.success(t.common.saved);
        },
      },
    );
  }

  function handleAcceptSuggestion(suggestion: NoteSuggestionItem) {
    addBlockMutation.mutate(
      {
        block_type: suggestion.block_type,
        title: suggestion.title || null,
        content: suggestion.content,
      },
      {
        onSuccess: () => {
          setSuggestions((prev) => prev.filter((item) => item.id !== suggestion.id));
          toast.success(copy.acceptedToast);
        },
      },
    );
  }

  if (listQuery.isPending) return <Loading />;
  if (listQuery.isError) return <Problem error={listQuery.error} onRetry={() => void listQuery.refetch()} />;

  const activeNote = detailQuery.data;
  const activeSummary = listQuery.data.find((item) => item.id === activeNoteId);

  const notebookSidebarContent = (
    <>
      <form className="grid gap-2" onSubmit={handleCreateNote}>
        <Field label={copy.newNote}>
          <TextInput
            value={newTitle}
            maxLength={120}
            placeholder={copy.newNoteTitlePlaceholder}
            onChange={(event) => setNewTitle(event.target.value)}
            data-testid="note-create-input"
            className="text-[16px] sm:text-ui"
          />
        </Field>
        <Button
          type="submit"
          variant="primary"
          size="sm"
          pending={createMutation.isPending}
          disabled={!newTitle.trim()}
          leftIcon={<Plus size={14} aria-hidden="true" />}
          data-testid="note-create-btn"
          className="min-h-11 sm:min-h-9"
        >
          {copy.createNote}
        </Button>
        {createMutation.isError ? <Problem error={createMutation.error} /> : null}
      </form>

      <div className="grid gap-1.5 border-t border-line-subtle pt-3">
        {listQuery.data.length === 0 ? (
          <p className="text-caption text-fg-secondary">{copy.emptyList}</p>
        ) : (
          listQuery.data.map((note) => {
            const selected = note.id === activeNoteId;
            return (
              <button
                key={note.id}
                type="button"
                data-testid={`note-nav-${note.id}`}
                aria-current={selected ? "true" : undefined}
                onClick={() => {
                  setSelectedNoteId(note.id);
                  setNotebooksOpen(false);
                  setSuggestions([]);
                  setSuggestEmptyNotice(false);
                }}
                className={
                  selected
                    ? "flex min-h-11 items-center justify-between gap-2 rounded-md bg-accent-soft px-3 py-2 text-left text-ui font-medium text-accent-strong sm:min-h-10"
                    : "flex min-h-11 items-center justify-between gap-2 rounded-md px-3 py-2 text-left text-ui text-fg-primary hover:bg-surface-sunken sm:min-h-10"
                }
              >
                <span className="truncate">{note.title}</span>
                <small className="shrink-0 text-caption text-fg-tertiary">
                  {copy.blockCount.replace("{count}", String(note.block_count))}
                </small>
              </button>
            );
          })
        )}
      </div>
    </>
  );

  return (
    <div className="grid min-w-0 gap-4 sm:gap-5" data-testid="notes-page">
      <div className="grid gap-1">
        <h2 className="text-title font-semibold text-fg-primary">{copy.heading}</h2>
        <p className="text-ui text-fg-secondary">{copy.lead}</p>
      </div>

      {/* Mobile compact notebook bar: keeps active note content visible on first screen */}
      <div
        data-testid="notes-mobile-switcher"
        className="flex items-center justify-between gap-2.5 rounded-lg border border-line-subtle bg-surface-card px-3.5 py-2.5 shadow-1 md:hidden"
      >
        <div className="grid min-w-0 flex-1 gap-0.5">
          <strong className="truncate text-ui font-semibold text-fg-primary">
            {activeSummary?.title ?? copy.notebooksDrawerTitle}
          </strong>
          <span className="text-caption text-fg-tertiary">
            {activeSummary
              ? copy.blockCount.replace("{count}", String(activeSummary.block_count))
              : copy.emptyList}
          </span>
        </div>
        <Button
          variant="secondary"
          size="sm"
          leftIcon={<Layers size={14} aria-hidden="true" />}
          onClick={() => setNotebooksOpen(true)}
          data-testid="notes-drawer-trigger"
          className="min-h-11 shrink-0"
        >
          {copy.switchNotebook}
        </Button>
      </div>

      <div className="grid items-start gap-5 md:grid-cols-[minmax(220px,280px)_minmax(0,1fr)]">
        {/* Left sidebar (desktop): notebook list & create */}
        <Card padding="md" className="hidden gap-4 md:grid">
          {notebookSidebarContent}
        </Card>

        {/* Right main note editor */}
        <div className="grid min-w-0 gap-4">
          {!activeNoteId ? (
            <Card padding="lg">
              <EmptyState
                title={copy.heading}
                description={copy.emptyList}
                action={
                  <span className="md:hidden">
                    <Button variant="primary" onClick={() => setNotebooksOpen(true)} className="min-h-11">
                      {copy.createNote}
                    </Button>
                  </span>
                }
              />
            </Card>
          ) : detailQuery.isPending ? (
            <Loading />
          ) : detailQuery.isError || !activeNote ? (
            <Problem error={detailQuery.error} onRetry={() => void detailQuery.refetch()} />
          ) : (
            <>
              <Card padding="none" className="grid min-w-0 gap-4 px-4 py-4 sm:px-8 sm:py-8">
                <div className="grid min-w-0 gap-3 border-b border-line-subtle pb-3 sm:flex sm:flex-wrap sm:items-start sm:justify-between">
                  <div className="grid min-w-0 flex-1 gap-1">
                    <div className="flex min-w-0 flex-wrap items-center gap-2">
                      <FileText size={18} className="shrink-0 text-accent-strong" aria-hidden="true" />
                      <h3 className="min-w-0 break-words text-title font-semibold text-fg-primary">{activeNote.title}</h3>
                      {activeNote.kp_name ? <Badge tone="neutral">{activeNote.kp_name}</Badge> : null}
                    </div>
                  </div>
                  <div className="flex min-w-0 flex-wrap items-center gap-2">
                    <Button
                      variant="secondary"
                      size="sm"
                      pending={suggestMutation.isPending}
                      disabled={activeNote.blocks.length === 0}
                      leftIcon={<Sparkles size={14} aria-hidden="true" />}
                      onClick={() => suggestMutation.mutate()}
                      data-testid="note-suggest-btn"
                      className="min-h-11 sm:min-h-9"
                    >
                      {suggestMutation.isPending ? copy.suggesting : copy.askSuggest}
                    </Button>
                    <a
                      href={noteExportUrl(courseId, activeNote.id, "md")}
                      download
                      className="hidden min-h-9 items-center gap-1.5 rounded-md border border-line-control bg-surface-card px-2.5 text-caption font-medium text-fg-primary hover:bg-surface-sunken sm:inline-flex"
                    >
                      <Download size={14} aria-hidden="true" />
                      <span>{copy.exportMd}</span>
                    </a>
                    <a
                      href={noteExportUrl(courseId, activeNote.id, "anki_tsv")}
                      download
                      className="hidden min-h-9 items-center gap-1.5 rounded-md border border-line-control bg-surface-card px-2.5 text-caption font-medium text-fg-primary hover:bg-surface-sunken sm:inline-flex"
                    >
                      <Download size={14} aria-hidden="true" />
                      <span>{copy.exportAnki}</span>
                    </a>
                    <span className="hidden sm:inline-flex">
                      <Button
                        variant="ghost"
                        size="sm"
                        leftIcon={<Trash2 size={14} aria-hidden="true" />}
                        onClick={() => setDeleteOpen(true)}
                      >
                        {copy.deleteNote}
                      </Button>
                    </span>
                    <div className="sm:hidden">
                      <Menu
                        trigger={
                          <button
                            type="button"
                            aria-label={copy.moreActions}
                            className="inline-flex h-11 w-11 items-center justify-center rounded-md border border-line-control bg-surface-card text-fg-primary hover:bg-surface-sunken"
                          >
                            <MoreHorizontal size={18} aria-hidden="true" />
                          </button>
                        }
                        items={[
                          {
                            id: "export-md",
                            label: copy.exportMd,
                            icon: <Download size={14} aria-hidden="true" />,
                            onSelect: () => {
                              window.location.assign(noteExportUrl(courseId, activeNote.id, "md"));
                            },
                          },
                          {
                            id: "export-anki",
                            label: copy.exportAnki,
                            icon: <Download size={14} aria-hidden="true" />,
                            onSelect: () => {
                              window.location.assign(noteExportUrl(courseId, activeNote.id, "anki_tsv"));
                            },
                          },
                          {
                            id: "delete-note",
                            label: copy.deleteNote,
                            icon: <Trash2 size={14} aria-hidden="true" />,
                            danger: true,
                            onSelect: () => setDeleteOpen(true),
                          },
                        ]}
                      />
                    </div>
                  </div>
                </div>

                {suggestMutation.isError ? <Problem error={suggestMutation.error} /> : null}
                {addBlockMutation.isError ? <Problem error={addBlockMutation.error} /> : null}
                {updateBlockMutation.isError ? <Problem error={updateBlockMutation.error} /> : null}
                {deleteBlockMutation.isError ? <Problem error={deleteBlockMutation.error} /> : null}
                {flashcardMutation.isError ? <Problem error={flashcardMutation.error} /> : null}

                {/* Read-only Dito-style Diff suggestion panel */}
                {suggestEmptyNotice && suggestions.length === 0 ? (
                  <p className="rounded-md bg-surface-page px-3.5 py-2.5 text-caption text-fg-secondary">
                    {copy.suggestEmpty}
                  </p>
                ) : null}
                {suggestions.length > 0 ? (
                  <section
                    data-testid="note-suggestions-panel"
                    className="grid gap-3 rounded-md border border-accent/35 bg-accent-soft/35 p-4"
                  >
                    <div className="flex items-center gap-2 text-ui font-semibold text-accent-strong">
                      <Sparkles size={15} aria-hidden="true" />
                      <span>{copy.suggestHeading}</span>
                    </div>
                    <div className="grid gap-3">
                      {suggestions.map((sug) => (
                        <div
                          key={sug.id}
                          data-testid={`note-suggestion-${sug.id}`}
                          className="grid gap-2.5 rounded-md border-l-[3px] border-l-accent bg-surface-card p-3.5 shadow-1"
                        >
                          {sug.reason ? (
                            <p className="m-0 text-caption font-medium text-fg-secondary">{sug.reason}</p>
                          ) : null}
                          <BoardBlock
                            block={toBoardBlock(sug)}
                            progressiveSteps={false}
                            reducedMotion
                            showTools={false}
                          />
                          <div className="flex flex-wrap items-center gap-2 pt-1">
                            <Button
                              variant="primary"
                              size="sm"
                              pending={addBlockMutation.isPending}
                              leftIcon={<Check size={14} aria-hidden="true" />}
                              onClick={() => handleAcceptSuggestion(sug)}
                              data-testid={`accept-suggestion-${sug.id}`}
                            >
                              {copy.acceptSuggest}
                            </Button>
                            <Button
                              variant="ghost"
                              size="sm"
                              leftIcon={<X size={14} aria-hidden="true" />}
                              onClick={() =>
                                setSuggestions((prev) => prev.filter((item) => item.id !== sug.id))
                              }
                              data-testid={`dismiss-suggestion-${sug.id}`}
                            >
                              {copy.dismissSuggest}
                            </Button>
                          </div>
                        </div>
                      ))}
                    </div>
                  </section>
                ) : null}

                {/* Blocks list */}
                {activeNote.blocks.length === 0 ? (
                  <p className="rounded-md bg-surface-page px-4 py-4 text-ui text-fg-secondary">
                    {copy.emptyBlocks}
                  </p>
                ) : (
                  <div className="grid gap-3">
                    {activeNote.blocks.map((blk) => (
                      <NoteBlockCard
                        key={blk.id}
                        courseId={courseId}
                        block={blk}
                        busy={
                          updateBlockMutation.isPending ||
                          deleteBlockMutation.isPending ||
                          flashcardMutation.isPending
                        }
                        onSaveEdit={(title, content) =>
                          updateBlockMutation.mutate({ blockId: blk.id, title, content })
                        }
                        onDelete={() => deleteBlockMutation.mutate(blk.id)}
                        onMakeFlashcard={() => flashcardMutation.mutate(blk.id)}
                      />
                    ))}
                  </div>
                )}
              </Card>

              {/* Add new block form */}
              <Card padding="lg" className="grid gap-3">
                <h4 className="text-ui font-semibold text-fg-primary">{copy.addBlockHeading}</h4>
                <form className="grid gap-3" onSubmit={handleAddBlock}>
                  <div className="grid gap-3 sm:grid-cols-[180px_minmax(0,1fr)]">
                    <Select
                      aria-label={copy.addBlockHeading}
                      value={blockType}
                      onValueChange={setBlockType}
                      options={BLOCK_TYPE_OPTIONS}
                    />
                    <TextInput
                      value={blockTitle}
                      maxLength={120}
                      placeholder={copy.blockTitlePlaceholder}
                      onChange={(event) => setBlockTitle(event.target.value)}
                      data-testid="note-block-title-input"
                      className="text-[16px] sm:text-ui"
                    />
                  </div>
                  <Textarea
                    value={blockContent}
                    rows={4}
                    maxLength={8000}
                    placeholder={copy.blockContentPlaceholder}
                    onChange={(event) => setBlockContent(event.target.value)}
                    data-testid="note-block-content-input"
                    className="text-[16px] sm:text-ui"
                    required
                  />
                  <div>
                    <Button
                      type="submit"
                      variant="primary"
                      size="sm"
                      pending={addBlockMutation.isPending}
                      disabled={!blockContent.trim()}
                      leftIcon={<Plus size={14} aria-hidden="true" />}
                      data-testid="note-block-add-btn"
                      className="min-h-11 w-full sm:min-h-9 sm:w-auto"
                    >
                      {copy.addBlock}
                    </Button>
                  </div>
                </form>
              </Card>

              <ConfirmDialog
                open={deleteOpen}
                onOpenChange={setDeleteOpen}
                title={copy.deleteNoteTitle}
                description={copy.deleteNoteBody}
                confirmLabel={copy.deleteNote}
                cancelLabel={t.common.keep}
                pending={deleteNoteMutation.isPending}
                onConfirm={() => deleteNoteMutation.mutate(activeNote.id)}
              />
            </>
          )}
        </div>
      </div>

      <Drawer
        open={notebooksOpen}
        onOpenChange={setNotebooksOpen}
        side="bottom"
        title={copy.notebooksDrawerTitle}
        testId="notes-notebooks-drawer"
      >
        <div className="grid gap-4">{notebookSidebarContent}</div>
      </Drawer>
    </div>
  );
}
