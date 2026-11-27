import { useEffect, useRef, useState, type FormEvent } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Link, useParams, useSearchParams } from "react-router";
import clsx from "clsx";
import { LessonText } from "@companion-space/board";
import { Loading, Problem } from "../../app/ui";
import {
  ArrowLeft,
  Badge,
  BookOpen,
  Button,
  Card,
  CheckCircle2,
  ChevronLeft,
  ChevronRight,
  ChoiceCardGroup,
  Drawer,
  EmptyState,
  FileText,
  Layers,
  MasteryShapeGlyph,
  SegmentedControl,
  Sparkles,
  TextInput,
  Textarea,
  TutorAvatar,
  Volume2,
  VolumeX,
  normalizeMasteryStatus,
  toast,
} from "../../ui";
import t from "../../locales/zh-CN.json";
import { resolveCharacterStill } from "../characters/video-config";
import { progressKeys } from "../progress/api";
import { useActiveTutor } from "../tutors/use-active-tutor";
import { useTutorSpeech } from "../voice/use-tutor-speech";
import {
  addNoteBlock,
  answerReaderQuickCheck,
  askReaderPage,
  getReaderOverview,
  getReaderPage,
  notesKeys,
  readerKeys,
  type ReaderAskResponse,
  type ReaderQuizAnswerResponse,
} from "./api";

const copy = t.reader;

export default function ReaderPage() {
  const courseId = useParams().courseId ?? "";
  const materialId = useParams().materialId ?? "";
  const [searchParams, setSearchParams] = useSearchParams();
  const queries = useQueryClient();
  const { tutor } = useActiveTutor();
  const speech = useTutorSpeech();

  const overview = useQuery({
    queryKey: readerKeys.overview(courseId, materialId),
    queryFn: () => getReaderOverview(courseId, materialId),
    enabled: Boolean(courseId && materialId),
  });

  const requestedPage = Number(searchParams.get("page") ?? "1");
  const totalPages = overview.data?.page_count ?? 0;
  const pageNo =
    totalPages > 0
      ? Math.max(1, Math.min(totalPages, Number.isFinite(requestedPage) ? Math.floor(requestedPage) : 1))
      : 1;

  const pageQuery = useQuery({
    queryKey: readerKeys.page(courseId, materialId, pageNo),
    queryFn: () => getReaderPage(courseId, materialId, pageNo),
    enabled: Boolean(courseId && materialId && totalPages > 0),
  });

  const [viewMode, setViewMode] = useState<"text" | "image">("text");
  const [mobileTab, setMobileTab] = useState<"content" | "ask" | "quiz">("content");
  const [sectionsDrawerOpen, setSectionsDrawerOpen] = useState(false);
  const [selectedSnippet, setSelectedSnippet] = useState("");
  const [passage, setPassage] = useState("");
  const [question, setQuestion] = useState("");
  const [askResult, setAskResult] = useState<ReaderAskResponse | null>(null);
  const [quizChoice, setQuizChoice] = useState<string>("");
  const [quizText, setQuizText] = useState<string>("");
  const [quizResult, setQuizResult] = useState<ReaderQuizAnswerResponse | null>(null);
  const contentCardRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (typeof document === "undefined") return;
    const onSelectionChange = () => {
      const container = contentCardRef.current;
      const sel = window.getSelection?.();
      if (!container || !sel || sel.isCollapsed) {
        setSelectedSnippet("");
        return;
      }
      const anchorIn = sel.anchorNode ? container.contains(sel.anchorNode) : false;
      const focusIn = sel.focusNode ? container.contains(sel.focusNode) : false;
      if (!anchorIn && !focusIn) {
        setSelectedSnippet("");
        return;
      }
      const text = sel.toString().trim();
      if (text.length >= 2) {
        const clipped = text.slice(0, 3000);
        setSelectedSnippet(clipped);
        if (window.innerWidth >= 1024) {
          setPassage(clipped);
        }
      } else {
        setSelectedSnippet("");
      }
    };
    document.addEventListener("selectionchange", onSelectionChange);
    return () => document.removeEventListener("selectionchange", onSelectionChange);
  }, []);

  function goToPage(next: number) {
    if (totalPages <= 0) return;
    const clamped = Math.max(1, Math.min(totalPages, next));
    const params = new URLSearchParams(searchParams);
    params.set("page", String(clamped));
    setSearchParams(params, { replace: true });
    setAskResult(null);
    setQuizChoice("");
    setQuizText("");
    setQuizResult(null);
    setSelectedSnippet("");
    setSectionsDrawerOpen(false);
  }

  function handleTextMouseUp() {
    if (typeof window === "undefined") return;
    const selected = window.getSelection()?.toString().trim() ?? "";
    if (selected.length >= 2) {
      setPassage(selected.slice(0, 3000));
    }
  }

  const askMutation = useMutation({
    mutationFn: () =>
      askReaderPage(courseId, materialId, pageNo, {
        passage: passage.trim(),
        question: question.trim(),
      }),
    onSuccess: (res) => {
      setAskResult(res);
    },
  });

  const saveBlockMutation = useMutation({
    mutationFn: (payload: {
      block_type: string;
      title?: string | null;
      content: string;
      source_ref?: Record<string, unknown> | null;
    }) =>
      addNoteBlock(courseId, "quick", {
        ...payload,
        default_title: t.notes.defaultQuickTitle,
      }),
    onSuccess: () => {
      void queries.invalidateQueries({ queryKey: notesKeys.list(courseId), exact: true });
      toast.success(copy.savedToNote);
    },
  });

  const quizMutation = useMutation({
    mutationFn: ({
      itemId,
      answer,
      dontKnow,
    }: {
      itemId: string;
      answer?: string | null;
      dontKnow?: boolean;
    }) => answerReaderQuickCheck(courseId, itemId, { answer: answer ?? null, dont_know: dontKnow }),
    onSuccess: (res) => {
      setQuizResult(res);
      void queries.invalidateQueries({ queryKey: progressKeys.course(courseId) });
      void queries.invalidateQueries({ queryKey: readerKeys.page(courseId, materialId, pageNo) });
      void queries.invalidateQueries({ queryKey: readerKeys.overview(courseId, materialId) });
    },
  });

  if (overview.isPending) return <Loading />;
  if (overview.isError) return <Problem error={overview.error} onRetry={() => void overview.refetch()} />;

  if (overview.data.page_count === 0) {
    return (
      <Card padding="lg" className="grid gap-4" data-testid="reader-empty">
        <EmptyState
          title={overview.data.title}
          description={copy.emptyPages}
          action={
            <Link className="button primary" to={`/courses/${courseId}/materials`}>
              {copy.backMaterials}
            </Link>
          }
        />
      </Card>
    );
  }

  const page = pageQuery.data;
  const tutorStill = tutor ? resolveCharacterStill(tutor, "today_greeting") : null;
  const quickQuiz = page?.quick_quiz ?? null;
  const quizOptions = (quickQuiz?.options ?? [])
    .map((opt) => ({
      key: String(opt.key ?? ""),
      text: String(opt.text ?? opt.label ?? ""),
    }))
    .filter((opt) => opt.key && opt.text);

  function submitAsk(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!passage.trim()) return;
    askMutation.mutate();
  }

  function speakText(text: string) {
    if (speech.speaking) {
      speech.stop();
      return;
    }
    if (!text.trim()) return;
    void speech.speak({ characterId: tutor?.id, text: text.slice(0, 240) });
  }

  function handleSavePassage(customText?: string) {
    const content = (customText ?? passage).trim();
    if (!content || !page) return;
    saveBlockMutation.mutate({
      block_type: "text",
      title: page.section_title || page.material_title,
      content,
      source_ref: {
        kind: "material_page",
        material_id: materialId,
        material_title: page.material_title,
        page_no: page.page_no,
        kp_id: page.kps[0]?.id ?? null,
      },
    });
  }

  function handleSaveExplanation() {
    if (!askResult) return;
    const suggested = askResult.suggested_block ?? {};
    saveBlockMutation.mutate({
      block_type: typeof suggested.block_type === "string" ? suggested.block_type : "callout",
      title: typeof suggested.title === "string" ? suggested.title : askResult.key_takeaway || page?.material_title,
      content: typeof suggested.content === "string" ? suggested.content : askResult.explanation,
      source_ref:
        suggested.source_ref && typeof suggested.source_ref === "object"
          ? (suggested.source_ref as Record<string, unknown>)
          : {
              kind: "material_page",
              material_id: materialId,
              material_title: page?.material_title ?? overview.data?.title ?? "",
              page_no: pageNo,
            },
    });
  }

  return (
    <div className="grid min-w-0 gap-3.5 sm:gap-5" data-testid="reader-page">
      {/* Header & pagination controls */}
      <Card padding="md" className="grid gap-2.5 sm:gap-3">
        <div className="flex flex-wrap items-center justify-between gap-2.5 sm:gap-3">
          <div className="flex min-w-0 items-center gap-2">
            <Link
              to={`/courses/${courseId}/materials`}
              aria-label={copy.backMaterials}
              className="inline-flex min-h-11 shrink-0 items-center gap-1 rounded-md border border-line-control bg-surface-card px-2.5 text-caption font-medium text-fg-secondary hover:text-fg-primary sm:min-h-9"
            >
              <ArrowLeft size={15} aria-hidden="true" />
              <span className="hidden sm:inline">{copy.backMaterials}</span>
            </Link>
            <div className="min-w-0">
              <h2 className="truncate text-ui font-semibold text-fg-primary sm:text-title">{overview.data.title}</h2>
              {page?.section_title ? (
                <p className="truncate text-caption text-fg-secondary">{page.section_title}</p>
              ) : null}
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            {overview.data.sections.length > 0 ? (
              <Button
                variant="secondary"
                size="sm"
                leftIcon={<Layers size={14} aria-hidden="true" />}
                onClick={() => setSectionsDrawerOpen(true)}
                data-testid="reader-sections-trigger"
                className="min-h-11 lg:hidden"
              >
                {copy.sectionsToggle}
              </Button>
            ) : null}

            {page?.has_image ? (
              <SegmentedControl
                aria-label={copy.heading}
                value={viewMode}
                onValueChange={(next) => setViewMode(next as "text" | "image")}
                options={[
                  { value: "text", label: copy.viewText },
                  { value: "image", label: copy.viewImage },
                ]}
              />
            ) : null}

            <nav
              aria-label={copy.heading}
              className="inline-flex items-center gap-0.5 rounded-pill border border-line-subtle bg-surface-sunken px-1 py-0.5 text-caption"
            >
              <Button
                variant="ghost"
                size="sm"
                disabled={pageNo <= 1}
                aria-label={copy.prevPage}
                onClick={() => goToPage(pageNo - 1)}
                className="min-h-11 min-w-11 px-0 sm:min-h-8 sm:min-w-8"
              >
                <ChevronLeft size={15} aria-hidden="true" />
              </Button>
              <span className="px-1.5 font-medium tabular-nums text-fg-primary sm:px-2" data-testid="reader-page-indicator">
                {copy.pageOf.replace("{current}", String(pageNo)).replace("{total}", String(totalPages))}
              </span>
              <Button
                variant="ghost"
                size="sm"
                disabled={pageNo >= totalPages}
                aria-label={copy.nextPage}
                onClick={() => goToPage(pageNo + 1)}
                className="min-h-11 min-w-11 px-0 sm:min-h-8 sm:min-w-8"
              >
                <ChevronRight size={15} aria-hidden="true" />
              </Button>
            </nav>

            <Link
              to={`/courses/${courseId}/notes`}
              className="hidden min-h-11 items-center gap-1.5 rounded-md border border-line-control bg-surface-card px-3 text-caption font-medium text-fg-primary hover:bg-surface-sunken sm:inline-flex sm:min-h-9"
            >
              <FileText size={14} aria-hidden="true" />
              <span>{copy.openNotes}</span>
            </Link>
          </div>
        </div>

        {/* Page KP mastery & exam badges (single scrollable row on mobile so content stays above the fold) */}
        {page ? (
          <div
            className="flex items-center gap-2 overflow-x-auto border-t border-line-subtle pt-2 sm:flex-wrap sm:overflow-visible"
            data-testid="reader-kp-strip"
          >
            <span className="shrink-0 text-caption font-medium text-fg-tertiary">{copy.kpsOnPage}</span>
            {page.kps.length === 0 ? (
              <span className="shrink-0 text-caption text-fg-secondary">{copy.noKpsOnPage}</span>
            ) : (
              page.kps.map((kp) => {
                const status = normalizeMasteryStatus(kp.mastery_status);
                return (
                  <Link
                    key={kp.id}
                    to={`/courses/${courseId}/map?kp=${encodeURIComponent(kp.id)}`}
                    data-testid={`reader-kp-${kp.id}`}
                    className="inline-flex min-h-9 shrink-0 items-center gap-1.5 rounded-pill border border-line-subtle bg-surface-page px-2.5 py-1 text-caption hover:border-accent"
                  >
                    <MasteryShapeGlyph status={status} size={13} />
                    <span className="font-medium text-fg-primary">{kp.name}</span>
                    <span className="text-fg-tertiary">{t.loopViz.masteryStatuses[status]}</span>
                    {kp.exam_count > 0 ? (
                      <Badge tone="accent">{copy.examHits.replace("{count}", String(kp.exam_count))}</Badge>
                    ) : null}
                  </Link>
                );
              })
            )}
          </div>
        ) : null}
      </Card>

      {/* Mobile 3-pane switcher (content | ask | quiz) avoids ultra-tall vertical stacking on 360/390px */}
      <div
        className="sticky top-[56px] z-sticky rounded-lg border border-line-subtle bg-surface-card/95 p-1 shadow-1 backdrop-blur-sm lg:hidden"
        data-testid="reader-mobile-tabs"
      >
        <SegmentedControl
          aria-label={copy.heading}
          value={mobileTab}
          onValueChange={(next) => setMobileTab(next as "content" | "ask" | "quiz")}
          options={[
            { value: "content", label: copy.tabContent },
            { value: "ask", label: askResult ? `${copy.tabAsk} · 1` : copy.tabAsk },
            { value: "quiz", label: quickQuiz ? `${copy.tabQuiz} · 1` : copy.tabQuiz },
          ]}
        />
      </div>

      {/* Main split: Material page on left, Tutor companion on right */}
      <div className="grid items-start gap-5 lg:grid-cols-[minmax(0,1.35fr)_minmax(300px,0.95fr)]">
        <div className={clsx("grid min-w-0 gap-4", mobileTab !== "content" && "hidden lg:grid")}>
          {overview.data.sections.length > 0 ? (
            <Card padding="sm" className="hidden flex-wrap items-center gap-1.5 lg:flex">
              <span className="px-1.5 text-caption font-medium text-fg-tertiary">{copy.sectionsTitle}</span>
              {overview.data.sections.slice(0, 12).map((sec, idx) => {
                const start = typeof sec.page_start === "number" ? sec.page_start : 1;
                const title = typeof sec.title === "string" ? sec.title : "";
                if (!title) return null;
                return (
                  <button
                    key={String(sec.id ?? idx)}
                    type="button"
                    onClick={() => goToPage(start)}
                    className="rounded-pill border border-line-subtle bg-surface-page px-2.5 py-1 text-caption text-fg-secondary hover:border-accent hover:text-fg-primary"
                  >
                    {title}
                  </button>
                );
              })}
            </Card>
          ) : null}

          <Card padding="lg" className="relative grid min-w-0 gap-4">
            {pageQuery.isPending ? (
              <Loading />
            ) : pageQuery.isError || !page ? (
              <Problem error={pageQuery.error} onRetry={() => void pageQuery.refetch()} />
            ) : viewMode === "image" && page.image_url ? (
              <img
                src={page.image_url}
                alt={t.courses.sourceImage.replace("{page}", String(page.page_no))}
                className="max-h-[68dvh] w-full rounded-md bg-surface-sunken object-contain"
              />
            ) : (
              <div
                ref={contentCardRef}
                onMouseUp={handleTextMouseUp}
                data-testid="reader-page-content"
                className="min-h-[260px] select-text text-body leading-relaxed text-fg-primary"
              >
                <LessonText source={page.markdown} />
              </div>
            )}

            {selectedSnippet ? (
              <div
                data-testid="reader-selection-bar"
                className="sticky bottom-2 z-sticky flex flex-wrap items-center justify-between gap-2 rounded-lg border border-accent/35 bg-surface-overlay/95 p-2 shadow-2 backdrop-blur-sm"
              >
                <span className="min-w-0 flex-1 truncate px-1 text-caption text-fg-secondary">
                  “{selectedSnippet}”
                </span>
                <div className="flex shrink-0 items-center gap-1.5">
                  <Button
                    type="button"
                    variant="primary"
                    size="sm"
                    leftIcon={<Sparkles size={14} aria-hidden="true" />}
                    onClick={() => {
                      setPassage(selectedSnippet);
                      setSelectedSnippet("");
                      setMobileTab("ask");
                    }}
                    className="min-h-11 sm:min-h-9"
                  >
                    {copy.selectionAsk}
                  </Button>
                  <Button
                    type="button"
                    variant="secondary"
                    size="sm"
                    pending={saveBlockMutation.isPending}
                    leftIcon={<FileText size={14} aria-hidden="true" />}
                    onClick={() => {
                      handleSavePassage(selectedSnippet);
                      setSelectedSnippet("");
                    }}
                    className="min-h-11 sm:min-h-9"
                  >
                    {copy.selectionSave}
                  </Button>
                </div>
              </div>
            ) : null}
          </Card>
        </div>

        {/* Right companion pane */}
        <div className={clsx("grid content-start gap-4", mobileTab === "content" && "hidden lg:grid")}>
          <div className={clsx("grid gap-4", mobileTab !== "ask" && "hidden lg:grid")}>
            <Card padding="md" className="grid gap-3.5">
              <div className="flex items-center gap-3">
                {tutor && tutorStill ? (
                  <TutorAvatar src={tutorStill.url} still={tutorStill.still} name={tutor.name} size="md" />
                ) : (
                  <span className="inline-flex h-10 w-10 items-center justify-center rounded-full bg-accent-soft text-accent-strong">
                    <BookOpen size={18} aria-hidden="true" />
                  </span>
                )}
                <div className="grid gap-0.5">
                  <strong className="text-ui font-semibold text-fg-primary">{copy.passageHeading}</strong>
                  <span className="text-caption text-fg-secondary">
                    {tutor ? tutor.name : t.app.teachers}
                  </span>
                </div>
              </div>

              <form className="grid gap-3" onSubmit={submitAsk}>
                <Textarea
                  value={passage}
                  onChange={(event) => setPassage(event.target.value)}
                  placeholder={copy.passagePlaceholder}
                  rows={4}
                  maxLength={3000}
                  data-testid="reader-passage-input"
                  className="text-[16px] sm:text-ui"
                />
                <TextInput
                  value={question}
                  onChange={(event) => setQuestion(event.target.value)}
                  placeholder={copy.questionPlaceholder}
                  maxLength={500}
                  data-testid="reader-question-input"
                  className="text-[16px] sm:text-ui"
                />

                <div className="flex flex-wrap items-center gap-2">
                  <Button
                    type="submit"
                    variant="primary"
                    size="sm"
                    pending={askMutation.isPending}
                    disabled={!passage.trim()}
                    leftIcon={<Sparkles size={14} aria-hidden="true" />}
                    data-testid="reader-ask-btn"
                    className="min-h-11 sm:min-h-9"
                  >
                    {askMutation.isPending ? copy.asking : copy.askTeacher}
                  </Button>
                  <Button
                    type="button"
                    variant="secondary"
                    size="sm"
                    disabled={!passage.trim() && !speech.speaking}
                    leftIcon={
                      speech.speaking ? <VolumeX size={14} aria-hidden="true" /> : <Volume2 size={14} aria-hidden="true" />
                    }
                    onClick={() => speakText(passage)}
                    className="min-h-11 sm:min-h-9"
                  >
                    {speech.speaking ? copy.stopReading : copy.readAloud}
                  </Button>
                  <Button
                    type="button"
                    variant="ghost"
                    size="sm"
                    pending={saveBlockMutation.isPending}
                    disabled={!passage.trim() || !page}
                    leftIcon={<FileText size={14} aria-hidden="true" />}
                    onClick={() => handleSavePassage()}
                    data-testid="reader-save-passage-btn"
                    className="min-h-11 sm:min-h-9"
                  >
                    {copy.saveToNote}
                  </Button>
                </div>
              </form>

              {askMutation.isError ? <Problem error={askMutation.error} /> : null}
              {saveBlockMutation.isError ? <Problem error={saveBlockMutation.error} /> : null}
            </Card>

            {askResult ? (
              <Card padding="md" className="grid gap-3 border-accent/30" data-testid="reader-explanation-card">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <strong className="text-ui font-semibold text-fg-primary">{copy.teacherExplain}</strong>
                  {askResult.key_takeaway ? (
                    <Badge tone="accent">{askResult.key_takeaway}</Badge>
                  ) : null}
                </div>
                <div className="text-ui leading-relaxed text-fg-primary">
                  <LessonText source={askResult.explanation} />
                </div>
                <div className="flex flex-wrap items-center gap-2 pt-1">
                  <Button
                    type="button"
                    variant="secondary"
                    size="sm"
                    pending={saveBlockMutation.isPending}
                    leftIcon={<FileText size={14} aria-hidden="true" />}
                    onClick={handleSaveExplanation}
                    data-testid="reader-save-explain-btn"
                    className="min-h-11 sm:min-h-9"
                  >
                    {copy.saveExplainToNote}
                  </Button>
                  <Button
                    type="button"
                    variant="ghost"
                    size="sm"
                    leftIcon={<Volume2 size={14} aria-hidden="true" />}
                    onClick={() => speakText(askResult.explanation)}
                    className="min-h-11 sm:min-h-9"
                  >
                    {copy.readAloud}
                  </Button>
                </div>
              </Card>
            ) : null}
          </div>

          {/* Quick Quiz Card */}
          <Card
            padding="md"
            className={clsx("grid gap-3", mobileTab !== "quiz" && "hidden lg:grid")}
            data-testid="reader-quick-quiz"
          >
            <h3 className="text-ui font-semibold text-fg-primary">{copy.quickQuizTitle}</h3>
            {!quickQuiz ? (
              <p className="text-caption text-fg-secondary">{copy.quickQuizEmpty}</p>
            ) : (
              <div className="grid gap-3">
                <div className="text-ui text-fg-primary">
                  <LessonText source={quickQuiz.stem} />
                </div>

                {quickQuiz.type === "choice" && quizOptions.length > 0 ? (
                  <ChoiceCardGroup
                    options={quizOptions}
                    value={quizChoice}
                    disabled={Boolean(quizResult) || quizMutation.isPending}
                    onChange={(next) => setQuizChoice(Array.isArray(next) ? (next[0] ?? "") : next)}
                    outcomes={
                      quizResult
                        ? {
                            [quizChoice]: quizResult.verdict === "correct" ? "correct" : "retry",
                            ...(quizResult.answer ? { [quizResult.answer]: "correct" } : {}),
                          }
                        : undefined
                    }
                  />
                ) : (
                  <TextInput
                    value={quizText}
                    disabled={Boolean(quizResult) || quizMutation.isPending}
                    placeholder={copy.quickQuizNumericPlaceholder}
                    onChange={(event) => setQuizText(event.target.value)}
                    data-testid="reader-quiz-input"
                    className="text-[16px] sm:text-ui"
                  />
                )}

                {!quizResult ? (
                  <div className="flex flex-wrap items-center gap-2">
                    <Button
                      variant="primary"
                      size="sm"
                      pending={quizMutation.isPending}
                      disabled={quickQuiz.type === "choice" ? !quizChoice : !quizText.trim()}
                      onClick={() =>
                        quizMutation.mutate({
                          itemId: quickQuiz.id,
                          answer: quickQuiz.type === "choice" ? quizChoice : quizText.trim(),
                        })
                      }
                      data-testid="reader-quiz-submit"
                      className="min-h-11 sm:min-h-9"
                    >
                      {copy.quickQuizSubmit}
                    </Button>
                    <Button
                      variant="ghost"
                      size="sm"
                      pending={quizMutation.isPending}
                      onClick={() => quizMutation.mutate({ itemId: quickQuiz.id, dontKnow: true })}
                      className="min-h-11 sm:min-h-9"
                    >
                      {copy.quickQuizDontKnow}
                    </Button>
                  </div>
                ) : (
                  <div className="grid gap-2 rounded-md border border-line-subtle bg-surface-page p-3 text-caption">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <Badge tone={quizResult.verdict === "correct" ? "ok" : "retry"}>
                        <CheckCircle2 size={12} aria-hidden="true" />
                        <span>
                          {quizResult.verdict === "correct" ? copy.quickQuizCorrect : copy.quickQuizWrong}
                        </span>
                      </Badge>
                      <span className="tabular-nums text-fg-secondary">
                        {copy.quickQuizDelta
                          .replace("{before}", String(Math.round(quizResult.p_before * 100)))
                          .replace("{after}", String(Math.round(quizResult.p_after * 100)))}
                      </span>
                    </div>
                    {quizResult.solution ? (
                      <div className="text-ui text-fg-primary">
                        <LessonText source={quizResult.solution} />
                      </div>
                    ) : null}
                  </div>
                )}

                {quizMutation.isError ? <Problem error={quizMutation.error} /> : null}
              </div>
            )}
          </Card>
        </div>
      </div>

      {/* Mobile Sections Drawer */}
      <Drawer
        open={sectionsDrawerOpen}
        onOpenChange={setSectionsDrawerOpen}
        side="bottom"
        title={copy.sectionsTitle}
        testId="reader-sections-drawer"
      >
        <div className="grid gap-1.5">
          {overview.data.sections.map((sec, idx) => {
            const start = typeof sec.page_start === "number" ? sec.page_start : 1;
            const title = typeof sec.title === "string" ? sec.title : "";
            if (!title) return null;
            return (
              <button
                key={String(sec.id ?? idx)}
                type="button"
                onClick={() => {
                  goToPage(start);
                  setMobileTab("content");
                }}
                className="flex min-h-11 w-full items-center justify-between gap-2 rounded-md border border-line-subtle bg-surface-page px-3 py-2 text-left text-ui text-fg-primary hover:border-accent"
              >
                <span className="truncate">{title}</span>
                <span className="shrink-0 text-caption tabular-nums text-fg-tertiary">
                  {t.courses.page.replace("{page}", String(start))}
                </span>
              </button>
            );
          })}
        </div>
      </Drawer>
    </div>
  );
}
