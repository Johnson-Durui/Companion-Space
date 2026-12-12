import { useEffect, useMemo, useRef, useState, type FormEvent } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Link, useNavigate } from "react-router";
import clsx from "clsx";
import {
  api,
  bodyOf,
  charactersKey,
  fetchCharacters,
  fetchSettings,
  settingsKey,
  type Character,
} from "../../app/api";
import { Loading, Problem } from "../../app/ui";
import { FocusShell } from "../../shell/FocusShell";
import {
  ArrowLeft,
  ArrowRight,
  Check,
  Badge,
  Button,
  Calendar,
  Card,
  Chip,
  ChoiceCardGroup,
  Field,
  Play,
  Select,
  Stepper,
  TextInput,
  Textarea,
  TutorAvatar,
  toast,
} from "../../ui";
import { applyAudienceTheme } from "../../styles/tutor-themes";
import { listTracks, trackKeys, type TrackSummary } from "../analysis/api";
import { TeacherPreview } from "../characters/teacher-preview";
import { courseKeys, createCourse, updateCourse } from "../courses/api";
import {
  getLearnerProfile,
  learnerKeys,
  saveEnrollment,
  saveLearnerProfile,
} from "../learner/api";
import { fetchSample, sampleKey } from "../replay/sample-api";
import { ConnectWizardDialog } from "../settings/connect-wizard";
import { useReadiness } from "../settings/use-readiness";
import { TutorRoster, TutorShowcase } from "../tutors/tutor-showcase";
import { tutorGreeting } from "../tutors/use-active-tutor";
import { useTutorSpeech } from "../voice/use-tutor-speech";
import t from "../../locales/zh-CN.json";
import { newDraftId, persistFirstCourseDraft, readFirstCourseDraft, type FirstCourseDraft } from "./first-course-draft";

import "./welcome.css";

const copy = t.onboarding;
const trackCopy = t.tracks;
type OnboardingStep = 1 | 2 | 3 | 4;

function pickDefaultCalendarDate(track: TrackSummary) {
  const dates = track.calendar?.known_dates ?? [];
  if (dates.length === 0) return null;
  const todayIso = new Date().toISOString().slice(0, 10);
  return dates.find((entry) => entry.date >= todayIso) ?? dates[0];
}

export default function Welcome() {
  const navigate = useNavigate();
  const queries = useQueryClient();
  const tracksQuery = useQuery({ queryKey: trackKeys.all, queryFn: listTracks, staleTime: 5 * 60_000 });
  const roster = useQuery({ queryKey: charactersKey, queryFn: fetchCharacters });
  const settings = useQuery({ queryKey: settingsKey, queryFn: fetchSettings });
  const profile = useQuery({ queryKey: learnerKeys.profile, queryFn: getLearnerProfile });
  const sample = useQuery({ queryKey: sampleKey, queryFn: fetchSample, staleTime: Infinity });
  const readiness = useReadiness();
  const speech = useTutorSpeech();

  const [savedDraft] = useState(readFirstCourseDraft);
  const retryId = useRef(savedDraft?.id);
  const [task, setTask] = useState<FirstCourseDraft["task"]>(savedDraft?.task ?? "materials");
  const [step, setStep] = useState<OnboardingStep>(savedDraft ? 4 : 1);
  const [selectedTrackId, setSelectedTrackId] = useState<string>(savedDraft?.track ?? "");
  const [grade, setGrade] = useState<number | null>(null);
  const [region, setRegion] = useState("");
  const [examVariant, setExamVariant] = useState("");
  const [examDate, setExamDate] = useState(savedDraft?.date ?? "");
  const [nickname, setNickname] = useState<string | null>(null);

  const [focusedTutorId, setFocusedTutorId] = useState<string>();
  const [introSeq, setIntroSeq] = useState(0);
  const [tutorConfirmed, setTutorConfirmed] = useState(false);

  const [connectOpen, setConnectOpen] = useState(false);
  const [subjectId, setSubjectId] = useState(savedDraft?.subject ?? "");
  const [courseName, setCourseName] = useState(savedDraft?.name ?? "");
  const [courseGoal, setCourseGoal] = useState(savedDraft?.goal ?? "");

  const tracks = useMemo(() => tracksQuery.data ?? [], [tracksQuery.data]);
  const activeTrackId = selectedTrackId || profile.data?.track_id || tracks[0]?.id || "";
  const selectedTrack = useMemo(
    () => tracks.find((entry) => entry.id === activeTrackId) ?? null,
    [tracks, activeTrackId],
  );

  useEffect(() => {
    // The next step can be much shorter than the tutor list on phones.
    if (window.scrollY > 0) window.scrollTo({ top: 0, behavior: "instant" });
  }, [step, tutorConfirmed]);

  useEffect(() => {
    if (selectedTrack) {
      applyAudienceTheme(selectedTrack.theme_band);
    }
  }, [selectedTrack]);

  function selectTrack(track: TrackSummary) {
    setSelectedTrackId(track.id);
    applyAudienceTheme(track.theme_band);
    setGrade(track.grades?.length ? track.grades[0] : null);
    setExamVariant(track.variants?.length ? track.variants[0].id : "");
    const defaultCal = pickDefaultCalendarDate(track);
    setExamDate(defaultCal?.date ?? "");
    const firstSub = track.subjects[0];
    setSubjectId(firstSub?.id ?? "");
    setCourseName(firstSub ? `${track.name} · ${firstSub.name}` : track.name);
    if (track.suggested_tutors.length > 0) {
      setFocusedTutorId(track.suggested_tutors[0]);
    }
  }

  const completeOnboarding = useMutation({
    mutationFn: async () =>
      bodyOf(await api.PUT("/api/v2/settings", { body: { onboarding_completed: true } })),
    onSuccess: (updated) => {
      queries.setQueryData(settingsKey, updated);
    },
  });

  const saveProfileStep = useMutation({
    mutationFn: async (recommended: boolean) => {
      const current = profile.data ?? {
        nickname: "",
        level: "senior" as const,
        pace: "normal" as const,
        encouragement: "normal" as const,
        preferred_style_id: "guided" as const,
        interests: [],
        approach_order: ["example", "intuition", "visual", "formal", "analogy", "contrast"] as const,
      };
      const resolvedNickname = (nickname ?? current.nickname ?? "").trim();
      const effectiveGrade =
        selectedTrack?.grades?.length
          ? (grade ?? selectedTrack.grades[0])
          : null;
      const effectiveVariant =
        selectedTrack?.variants?.length
          ? (examVariant || selectedTrack.variants[0].id)
          : null;
      if (recommended && candidate) {
        const updated = bodyOf(await api.PUT("/api/v2/settings/default-character", { body: { character_id: candidate.id } }));
        queries.setQueryData(settingsKey, updated);
      }
      return saveLearnerProfile({
        ...current,
        approach_order: [
          ...(current.approach_order ?? ["example", "intuition", "visual", "formal", "analogy", "contrast"]),
        ],
        nickname: resolvedNickname,
        level: selectedTrack?.learner_level ?? current.level,
        track_id: selectedTrack?.id ?? current.track_id ?? null,
        grade: effectiveGrade,
        region: region.trim() || null,
        exam_variant: effectiveVariant,
        theme_band: selectedTrack?.theme_band ?? current.theme_band ?? null,
      });
    },
    onSuccess: (saved, recommended) => {
      queries.setQueryData(learnerKeys.profile, saved);
      if (selectedTrack) {
        applyAudienceTheme(selectedTrack.theme_band);
        const firstSub = selectedTrack.subjects[0];
        if (!subjectId && firstSub) setSubjectId(firstSub.id);
        if (!courseName.trim()) {
          setCourseName(firstSub ? `${selectedTrack.name} · ${firstSub.name}` : selectedTrack.name);
        }
      }
      setStep(recommended ? 4 : 3);
    },
  });

  const saveTutor = useMutation({
    mutationFn: async (character_id: string) =>
      bodyOf(await api.PUT("/api/v2/settings/default-character", { body: { character_id } })),
    onSuccess: (_data, characterId) => {
      void queries.invalidateQueries({ queryKey: settingsKey });
      setTutorConfirmed(true);
      toast.success(t.common.saved);
      const savedName = (nickname ?? profile.data?.nickname ?? "").trim();
      if (savedName) {
        const greetText = copy.greetAfterNickname.replace("{name}", savedName);
        void speech.speak({ characterId, text: greetText });
      }
    },
  });

  const createFirstCourse = useMutation({
    mutationFn: async () => {
      if (!selectedTrack) throw new Error(trackCopy.title);
      const id = retryId.current ?? newDraftId();
      retryId.current = id;
      persistFirstCourseDraft({ id, track: activeTrackId, subject: subjectId, date: examDate,
        name: courseName, goal: courseGoal, task });
      const created = await createCourse({
        name: courseName.trim(),
        goal: courseGoal.trim() || undefined,
        draft_id: id,
      });
      if (created.name !== courseName.trim() || created.goal !== courseGoal.trim()) {
        await updateCourse(created.id, { name: courseName.trim(), goal: courseGoal.trim() });
      }
      if (selectedTrack) {
        const effectiveSubjectId = subjectId || selectedTrack.subjects[0]?.id || null;
        const matchedSubject = selectedTrack.subjects.find((entry) => entry.id === effectiveSubjectId);
        const calEntry = selectedTrack.calendar.known_dates.find((d) => d.date === examDate);
        await saveEnrollment(created.id, {
          goal_type: "exam",
          exam_name: calEntry?.what ?? selectedTrack.name,
          exam_date: examDate.trim() || null,
          target_score: null,
          full_score: matchedSubject?.full_score ?? 100,
          weekly_days: [1, 2, 3, 4, 5],
          session_minutes: selectedTrack.session_minutes_default,
          self_level: "basic",
          hard_units: [],
          teacher_hints: "",
          track_id: selectedTrack.id,
          subject_id: effectiveSubjectId,
          school_exams: [],
          sprint_mode: false,
        });
      }
      await completeOnboarding.mutateAsync();
      return created;
    },
    onSuccess: (created) => {
      persistFirstCourseDraft(null);
      void queries.invalidateQueries({ queryKey: courseKeys.all });
      void queries.invalidateQueries({ queryKey: courseKeys.dashboard });
      navigate(`/courses/${created.id}/${task === "solve" ? "solve" : "setup"}`);
    },
  });

  const characters = useMemo(() => roster.data ?? [], [roster.data]);
  const suggestedTutorIds = useMemo(
    () => selectedTrack?.suggested_tutors ?? [],
    [selectedTrack],
  );
  const suggestedSet = useMemo(() => new Set(suggestedTutorIds), [suggestedTutorIds]);

  const orderedCharacters = useMemo(() => {
    if (suggestedTutorIds.length === 0) return characters;
    const byId = new Map(characters.map((entry) => [entry.id, entry]));
    const first: Character[] = [];
    for (const id of suggestedTutorIds) {
      const found = byId.get(id);
      if (found) first.push(found);
    }
    const rest = characters.filter((entry) => !suggestedSet.has(entry.id));
    return [...first, ...rest];
  }, [characters, suggestedTutorIds, suggestedSet]);

  const selectedCharacterId = settings.data?.default_character_id;
  const candidate =
    orderedCharacters.find((entry) => entry.id === (focusedTutorId ?? suggestedTutorIds[0] ?? selectedCharacterId)) ??
    orderedCharacters[0] ??
    null;

  const matchedCalendarEntry = useMemo(() => {
    if (!selectedTrack) return null;
    const dates = selectedTrack.calendar.known_dates ?? [];
    if (!examDate) return pickDefaultCalendarDate(selectedTrack);
    return dates.find((entry) => entry.date === examDate) ?? null;
  }, [selectedTrack, examDate]);

  const stepLabels = [
    trackCopy.stepTrack,
    trackCopy.stepDetails,
    trackCopy.stepTutor,
    trackCopy.stepReady,
  ];
  const progressSteps = stepLabels.map((label, idx) => {
    const n = (idx + 1) as OnboardingStep;
    return {
      id: String(n),
      label,
      status: n < step ? ("done" as const) : n === step ? ("active" as const) : ("todo" as const),
    };
  });

  async function handleExit() {
    if (retryId.current || createFirstCourse.isPending) {
      navigate("/courses");
      return;
    }
    completeOnboarding.mutate(undefined, { onSuccess: () => navigate("/") });
  }

  function handleSelectTutor(entry: Character) {
    saveTutor.reset();
    setFocusedTutorId(entry.id);
    setTutorConfirmed(false);
    setIntroSeq((seq) => seq + 1);
  }

  function handleStep1Continue() {
    if (selectedTrack && !selectedTrackId) {
      selectTrack(selectedTrack);
    }
    setStep(2);
  }

  function submitDetails(event: FormEvent) {
    event.preventDefault();
    saveProfileStep.mutate(false);
  }

  function submitCourse(event: FormEvent) {
    event.preventDefault();
    if (!courseName.trim()) return;
    createFirstCourse.mutate();
  }

  const showRegionField = Boolean(
    selectedTrack &&
      (selectedTrack.interview_slots.includes("region") || selectedTrack.modules.includes("region_match")),
  );

  const isLoading = roster.isPending || settings.isPending || tracksQuery.isPending;

  return (
    <FocusShell
      className="welcome-shell"
      flowName={copy.flowName}
      onExit={() => void handleExit()}
      exitLabel={t.app.exit}
      progress={
        <Stepper
          steps={progressSteps}
          currentId={String(step)}
          compact
          onSelect={(id) => {
            const target = Number(id) as OnboardingStep;
            if (target < step) setStep(target);
          }}
        />
      }
    >
      {isLoading ? <Loading /> : null}
      {completeOnboarding.isError && !createFirstCourse.isError ? <Problem error={completeOnboarding.error} /> : null}
      {roster.isError ? <Problem error={roster.error} onRetry={() => void roster.refetch()} /> : null}
      {settings.isError ? <Problem error={settings.error} onRetry={() => void settings.refetch()} /> : null}
      {tracksQuery.isError ? <Problem error={tracksQuery.error} onRetry={() => void tracksQuery.refetch()} /> : null}

      {!isLoading && !roster.isError && !settings.isError && !tracksQuery.isError ? (
        <div className="welcome-flow" data-testid="onboarding-flow" data-step={step}>
          {step !== 3 ? (
            <aside className="welcome-art" aria-hidden={step !== 1 || !sample.data}>
              <img
                className="welcome-plate"
                src={step === 1 ? "/atelier/lecture.webp" : step === 2 ? "/atelier/hourglass.webp" : "/atelier/notebook.webp"}
                alt=""
                fetchPriority="high"
              />
              {step === 1 && sample.data ? (
                <Link
                  className="welcome-lesson"
                  to="/sample-lesson"
                  data-testid="welcome-flagship-sample-link"
                >
                  <span className="welcome-lesson-title">{copy.sampleTitle}</span>
                  <span className="welcome-lesson-action">
                    <span className="welcome-play">
                      <Play size={16} aria-hidden="true" />
                    </span>
                    <span>{copy.trySampleNoConfig}</span>
                    <span>{copy.trySampleHint}</span>
                  </span>
                </Link>
              ) : null}
            </aside>
          ) : null}

          {step === 1 ? (
            <section className="welcome-setup" data-testid="welcome-step-track">
              <div className="welcome-question">
                <h1>{trackCopy.title}</h1>
                <p>{trackCopy.subtitle}</p>
              </div>
              <div className="welcome-tracks" role="radiogroup" aria-label={trackCopy.title}>
                {tracks.map((track, index) => {
                  const isSelected = selectedTrack?.id === track.id;
                  const bandLabel =
                    trackCopy.themeBandLabels[track.theme_band as keyof typeof trackCopy.themeBandLabels] ??
                    track.theme_band;
                  const duration = trackCopy.sessionDefaultHint.replace("{min}", String(track.session_minutes_default));
                  return (
                    <button
                      key={track.id}
                      type="button"
                      role="radio"
                      className="welcome-track"
                      aria-checked={isSelected}
                      tabIndex={isSelected || (!selectedTrack && index === 0) ? 0 : -1}
                      data-testid={`track-card-${track.id}`}
                      data-theme-band={track.theme_band}
                      onClick={() => selectTrack(track)}
                      onKeyDown={(event) => {
                        if (!["ArrowUp", "ArrowDown", "ArrowLeft", "ArrowRight"].includes(event.key)) return;
                        event.preventDefault();
                        const offset = event.key === "ArrowUp" || event.key === "ArrowLeft" ? -1 : 1;
                        const next = (index + offset + tracks.length) % tracks.length;
                        selectTrack(tracks[next]);
                        const peers = event.currentTarget.parentElement?.querySelectorAll<HTMLButtonElement>('[role="radio"]');
                        peers?.[next]?.focus();
                      }}
                    >
                      <span className="track-no" aria-hidden="true">{String(index + 1).padStart(2, "0")}</span>
                      <span className="track-name">
                        <strong>{track.name}</strong>
                        <span>{track.subjects.slice(0, 3).map((s) => s.name).join(" · ")}</span>
                      </span>
                      <span className="track-time">{duration}</span>
                      <span className="track-mark" aria-hidden="true">{isSelected && <Check size={14} />}</span>
                      {isSelected ? (
                        <span className="track-description">
                          {track.subtitle ?? track.description}<span>{bandLabel}</span>
                        </span>
                      ) : null}
                    </button>
                  );
                })}
              </div>
              <div className="welcome-next">
                <Button
                  variant="primary"
                  size="lg"
                  rightIcon={<ArrowRight size={17} aria-hidden="true" />}
                  disabled={!selectedTrack}
                  onClick={handleStep1Continue}
                  data-testid="welcome-track-continue"
                >
                  {copy.continue}
                </Button>
              </div>
            </section>
          ) : null}

          {/* Step 2: Grade / Region / Variant / Exam Date + Nickname */}
          {step === 2 && selectedTrack ? (
            <Card padding="lg" className="welcome-form grid gap-5" data-testid="welcome-step-details">
              <div className="flex flex-wrap items-center justify-between gap-3">
                <Button
                  variant="ghost"
                  size="sm"
                  leftIcon={<ArrowLeft size={15} aria-hidden="true" />}
                  onClick={() => setStep(1)}
                >
                  {copy.back}
                </Button>
                <div className="flex flex-wrap items-center gap-2">
                  <Badge tone="accent">{selectedTrack.name}</Badge>
                  <Badge tone="neutral">
                    {trackCopy.themeBandLabels[selectedTrack.theme_band as keyof typeof trackCopy.themeBandLabels]}
                  </Badge>
                </div>
              </div>

              <div className="grid gap-1.5">
                <h1 className="text-headline font-semibold text-fg-primary">{trackCopy.stepDetails}</h1>
                <p className="text-body text-fg-secondary">{selectedTrack.subtitle ?? trackCopy.subtitle}</p>
              </div>

              <form className="grid gap-4 max-w-xl" onSubmit={submitDetails}>
                <ChoiceCardGroup
                  label={copy.firstTask}
                  value={task}
                  showKey={false}
                  onChange={(value) => setTask(value === "solve" ? "solve" : "materials")}
                  options={[{ key: "materials", text: copy.useMaterials }, { key: "solve", text: copy.askQuestion }]}
                />
                {selectedTrack.grades?.length ? (
                  <div className="grid gap-1.5">
                    <span className="text-ui font-medium text-fg-primary">{trackCopy.gradeLabel}</span>
                    <div className="flex flex-wrap gap-2">
                      {selectedTrack.grades.map((g) => (
                        <Chip
                          key={g}
                          selected={(grade ?? selectedTrack.grades?.[0]) === g}
                          onClick={() => setGrade(g)}
                        >
                          {`${g} 年级`}
                        </Chip>
                      ))}
                    </div>
                  </div>
                ) : null}

                {selectedTrack.variants?.length ? (
                  <div className="grid gap-1.5">
                    <span className="text-ui font-medium text-fg-primary">{trackCopy.variantLabel}</span>
                    <ChoiceCardGroup
                      label={trackCopy.variantLabel}
                      showKey={false}
                      value={examVariant || selectedTrack.variants[0].id}
                      onChange={(val) => setExamVariant(String(val))}
                      options={selectedTrack.variants.map((v) => ({
                        key: v.id,
                        text: v.description ? `${v.name} — ${v.description}` : v.name,
                      }))}
                    />
                  </div>
                ) : null}

                {showRegionField ? (
                  <Field label={trackCopy.regionLabel}>
                    <TextInput
                      name="region"
                      value={region}
                      onChange={(event) => setRegion(event.target.value)}
                      placeholder={trackCopy.regionPlaceholder}
                      maxLength={40}
                    />
                  </Field>
                ) : null}

                <div className="grid gap-2">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="inline-flex items-center gap-1.5 text-ui font-medium text-fg-primary">
                      <Calendar size={14} aria-hidden="true" />
                      <span>{trackCopy.examDateLabel}</span>
                    </span>
                    {matchedCalendarEntry ? (
                      matchedCalendarEntry.verified ? (
                        <Badge tone="info" data-testid="verified-date-badge">
                          {trackCopy.verifiedDateBadge}
                        </Badge>
                      ) : (
                        <Badge tone="warn" data-testid="unverified-date-badge">
                          {trackCopy.unverifiedDateBadge}
                        </Badge>
                      )
                    ) : null}
                  </div>
                  <TextInput
                    name="exam_date"
                    type="date"
                    value={examDate}
                    onChange={(event) => setExamDate(event.target.value)}
                  />
                  {selectedTrack.calendar.known_dates.length > 0 ? (
                    <div className="flex flex-wrap gap-2">
                      {selectedTrack.calendar.known_dates.slice(0, 4).map((entry) => (
                        <Chip
                          key={`${entry.date}-${entry.what}`}
                          selected={examDate === entry.date}
                          onClick={() => setExamDate(entry.date)}
                        >
                          {`${entry.what} (${entry.date})`}
                        </Chip>
                      ))}
                    </div>
                  ) : null}
                </div>

                <Field label={t.learner.nickname}>
                  <TextInput
                    name="nickname"
                    value={nickname ?? profile.data?.nickname ?? ""}
                    onChange={(event) => setNickname(event.target.value)}
                    placeholder={copy.nicknamePlaceholder}
                    maxLength={80}
                  />
                </Field>

                {saveProfileStep.isError ? <Problem error={saveProfileStep.error} /> : null}

                <div className="flex flex-wrap items-center gap-3 pt-1">
                  {candidate ? <Button type="button" variant="primary" pending={saveProfileStep.isPending}
                    onClick={() => saveProfileStep.mutate(true)}>{copy.useRecommended}</Button> : null}
                  <Button
                    type="submit"
                    variant="secondary"
                    size="lg"
                    pending={saveProfileStep.isPending}
                    data-testid="welcome-details-continue"
                  >
                    {copy.chooseAnotherTutor}
                  </Button>
                </div>
              </form>
            </Card>
          ) : null}

          {/* The complete roster remains available below the recommendations. */}
          {step === 3 && candidate ? (
            tutorConfirmed ? (
              <Card padding="lg" className="welcome-confirm grid gap-6 text-center sm:text-left" data-testid="welcome-tutor-confirmed">
                <div className="grid items-center gap-6 sm:grid-cols-[200px_1fr]">
                  <div className="mx-auto w-44 sm:w-full" data-testid="teacher-stage">
                    <TeacherPreview key={candidate.id} character={candidate} />
                  </div>
                  <div className="grid gap-3">
                    <h1 className="text-headline font-semibold text-fg-primary">
                      {copy.greetTitle.replace("{name}", candidate.name)}
                    </h1>
                    <p className="text-body text-fg-secondary">
                      {tutorGreeting(candidate) || copy.greetHint}
                    </p>
                    <div className="flex flex-wrap items-center justify-center gap-3 pt-2 sm:justify-start">
                      <Button variant="primary" size="lg" onClick={() => setStep(4)}>
                        {copy.startFirstCourse}
                      </Button>
                      <Button variant="ghost" onClick={() => setTutorConfirmed(false)}>
                        {copy.back}
                      </Button>
                    </div>
                  </div>
                </div>
              </Card>
            ) : (
              <div className="welcome-tutors grid gap-4" data-testid="welcome-step-tutor">
                <div className="welcome-tutor-heading flex flex-wrap items-center justify-between gap-3">
                  <div className="flex flex-wrap items-center gap-3">
                    <Button
                      variant="ghost"
                      size="sm"
                      leftIcon={<ArrowLeft size={15} aria-hidden="true" />}
                      onClick={() => setStep(2)}
                    >
                      {copy.back}
                    </Button>
                    <div className="grid gap-0.5">
                      <h1 className="text-title font-semibold text-fg-primary">{t.welcome.heading}</h1>
                      <p className="text-caption text-fg-secondary">
                        {trackCopy.allTutorsHint.replace("{count}", String(orderedCharacters.length))}
                      </p>
                    </div>
                  </div>
                  {suggestedSet.has(candidate.id) ? (
                    <Badge tone="accent" data-testid="tutor-suggested-badge">
                      {trackCopy.suggestedBadge}
                    </Badge>
                  ) : null}
                </div>

                {suggestedTutorIds.length > 0 ? (
                  <div className="flex flex-wrap items-center gap-2 text-caption text-fg-secondary" data-testid="suggested-tutors-strip">
                    <span className="font-semibold text-accent-strong">{trackCopy.suggestedBadge}</span>
                    <div
                      role="group"
                      aria-label={trackCopy.suggestedBadge}
                      className="inline-flex flex-wrap items-center rounded-md border border-line-subtle bg-surface-sunken p-0.5"
                    >
                      {orderedCharacters
                        .filter((entry) => suggestedSet.has(entry.id))
                        .map((entry) => (
                          <button
                            key={entry.id}
                            type="button"
                            aria-pressed={candidate.id === entry.id}
                            onClick={() => handleSelectTutor(entry)}
                            className={clsx(
                              "min-h-8 rounded-sm px-3 text-caption font-medium transition-colors duration-fast",
                              candidate.id === entry.id
                                ? "bg-surface-card text-accent-strong shadow-1"
                                : "text-fg-secondary hover:text-fg-primary",
                            )}
                          >
                            {entry.name}
                          </button>
                        ))}
                    </div>
                  </div>
                ) : null}

                <TutorShowcase
                  character={candidate}
                  isCurrent={false}
                  choosing={saveTutor.isPending}
                  headingLevel="h2"
                  showEditLink={false}
                  introSeq={introSeq}
                  onChoose={(entry) => saveTutor.mutate(entry.id)}
                />
                {saveTutor.isError ? <Problem error={saveTutor.error} /> : null}

                <TutorRoster
                  characters={orderedCharacters}
                  selectedId={candidate.id}
                  currentId={selectedCharacterId}
                  onSelect={handleSelectTutor}
                  showImportTile={false}
                />
              </div>
            )
          ) : null}

          {/* Step 4: Optional AI Connection + First Course */}
          {step === 4 ? (
            <div className="grid gap-5" data-testid="welcome-step-ready">
              <Card padding="lg" className="welcome-form grid gap-5">
                <div className="flex flex-wrap items-center justify-between gap-3">
                  <Button
                    variant="ghost"
                    size="sm"
                    leftIcon={<ArrowLeft size={15} aria-hidden="true" />}
                    onClick={() => {
                      setTutorConfirmed(false);
                      setStep(3);
                    }}
                  >
                    {copy.back}
                  </Button>
                  {candidate ? (
                    <span className="inline-flex items-center gap-2 rounded-full border border-line-subtle bg-surface-card px-3 py-1 text-caption font-medium text-fg-secondary shadow-1">
                      <TutorAvatar src={candidate.appearance.src} name={candidate.name} size="sm" />
                      <span>{candidate.name}</span>
                    </span>
                  ) : null}
                </div>

                <div className="grid gap-1.5">
                  <h1 className="text-headline font-semibold text-fg-primary">{copy.firstCourseTitle}</h1>
                  <p className="text-body text-fg-secondary">{copy.firstCourseHint}</p>
                </div>

                <div className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-line-subtle bg-surface-sunken/45 px-4 py-3">
                  <div className="grid gap-0.5">
                    <span className="text-ui font-medium text-fg-primary">{t.connectWizard.title}</span>
                    <span className="text-caption text-fg-secondary">{copy.connectLaterNote}</span>
                  </div>
                  <Button
                    type="button"
                    variant={readiness.readyForLessons ? "secondary" : "primary"}
                    size="sm"
                    onClick={() => setConnectOpen(true)}
                  >
                    {readiness.readyForLessons ? t.connectWizard.readyTitle : t.welcome.connect}
                  </Button>
                </div>

                <form className="grid gap-4 max-w-lg" onSubmit={submitCourse}>
                  {selectedTrack && selectedTrack.subjects.length > 0 ? (
                    <Field label={trackCopy.subjectLabel}>
                      <Select
                        value={subjectId || selectedTrack.subjects[0].id}
                        onValueChange={(nextSub) => {
                          setSubjectId(nextSub);
                          const matched = selectedTrack.subjects.find((s) => s.id === nextSub);
                          if (matched) {
                            setCourseName(`${selectedTrack.name} · ${matched.name}`);
                          }
                        }}
                        options={selectedTrack.subjects.map((sub) => ({
                          value: sub.id,
                          label: sub.name,
                        }))}
                      />
                    </Field>
                  ) : null}

                  <Field label={t.courses.name} required>
                    <TextInput
                      name="name"
                      value={courseName}
                      onChange={(event) => setCourseName(event.target.value)}
                      placeholder={copy.courseNamePlaceholder}
                      maxLength={120}
                      required
                    />
                  </Field>

                  <Field label={t.courses.goal}>
                    <Textarea
                      name="goal"
                      rows={2}
                      value={courseGoal}
                      onChange={(event) => setCourseGoal(event.target.value)}
                      placeholder={copy.courseGoalPlaceholder}
                      maxLength={500}
                    />
                  </Field>

                  {createFirstCourse.isError ? <Problem error={createFirstCourse.error} onRetry={() => createFirstCourse.mutate()} /> : null}

                  <div className="flex flex-wrap items-center gap-3">
                    <Button
                      type="submit"
                      variant="primary"
                      size="lg"
                      pending={createFirstCourse.isPending}
                      disabled={!courseName.trim() || !selectedTrack}
                      data-testid="welcome-create-course-btn"
                    >
                      {task === "solve" ? copy.askQuestion : copy.useMaterials}
                    </Button>
                  </div>
                </form>
              </Card>

              <ConnectWizardDialog open={connectOpen} onOpenChange={setConnectOpen} />
            </div>
          ) : null}
        </div>
      ) : null}
    </FocusShell>
  );
}
