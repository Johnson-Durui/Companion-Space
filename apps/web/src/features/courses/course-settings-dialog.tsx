import { useState, type FormEvent } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Loading, Problem } from "../../app/ui";
import {
  Badge,
  Button,
  Calendar,
  Checkbox,
  Chip,
  Dialog,
  Download,
  Field,
  Plus,
  RefreshCw,
  Select,
  TextInput,
  Textarea,
  Trash2,
  toast,
} from "../../ui";
import t from "../../locales/zh-CN.json";
import { applyAudienceTheme } from "../../styles/tutor-themes";
import {
  courseCalendarIcsUrl,
  listTracks,
  rescheduleCourse,
  sprintKeys,
  trackKeys,
  type SchoolExamItem,
  type TrackSummary,
} from "../analysis/api";
import { getEnrollment, learnerKeys, replan, saveEnrollment, type CourseEnrollment } from "../learner/api";
import { courseKeys, updateCourse } from "./api";
import type { Course } from "./types";

const WEEKDAYS = [1, 2, 3, 4, 5, 6, 7] as const;

export interface CourseSettingsDialogProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  course: Course;
}

export function CourseSettingsDialog({ open, onOpenChange, course }: CourseSettingsDialogProps) {
  const queries = useQueryClient();
  const enrollment = useQuery({
    queryKey: learnerKeys.enrollment(course.id),
    queryFn: () => getEnrollment(course.id),
    enabled: open,
  });
  const tracks = useQuery({
    queryKey: trackKeys.all,
    queryFn: listTracks,
    enabled: open,
    staleTime: 5 * 60_000,
  });

  const [savedNotice, setSavedNotice] = useState(false);

  const rebuild = useMutation({
    mutationFn: () => replan(course.id),
    onSuccess: (nextPlan) => {
      queries.setQueryData(learnerKeys.plan(course.id), nextPlan);
      void queries.invalidateQueries({ queryKey: courseKeys.all });
      void queries.invalidateQueries({ queryKey: courseKeys.dashboard });
      void queries.invalidateQueries({ queryKey: courseKeys.journey(course.id) });
      void queries.invalidateQueries({ queryKey: sprintKeys.one(course.id) });
      toast.success(t.common.saved);
      setSavedNotice(false);
      onOpenChange(false);
    },
  });

  return (
    <Dialog
      open={open}
      onOpenChange={(next) => {
        setSavedNotice(false);
        onOpenChange(next);
      }}
      title={t.courseHub.settingsTitle}
      size="lg"
    >
      {enrollment.isPending ? <Loading /> : null}
      {enrollment.isError ? <Problem error={enrollment.error} onRetry={() => void enrollment.refetch()} /> : null}
      {enrollment.data ? (
        <CourseSettingsForm
          key={`${course.id}:${enrollment.dataUpdatedAt}`}
          course={course}
          enrollment={enrollment.data}
          tracks={tracks.data ?? []}
          savedNotice={savedNotice}
          rebuilding={rebuild.isPending}
          onSaved={() => setSavedNotice(true)}
          onReplan={() => rebuild.mutate()}
          onClose={() => onOpenChange(false)}
        />
      ) : null}
    </Dialog>
  );
}

function CourseSettingsForm({
  course,
  enrollment,
  tracks,
  savedNotice,
  rebuilding,
  onSaved,
  onReplan,
  onClose,
}: {
  course: Course;
  enrollment: CourseEnrollment;
  tracks: TrackSummary[];
  savedNotice: boolean;
  rebuilding: boolean;
  onSaved: () => void;
  onReplan: () => void;
  onClose: () => void;
}) {
  const queries = useQueryClient();
  const [name, setName] = useState(course.name);
  const [goal, setGoal] = useState(course.goal ?? "");
  const [trackId, setTrackId] = useState(enrollment.track_id ?? "");
  const [subjectId, setSubjectId] = useState(enrollment.subject_id ?? "");
  const [goalType, setGoalType] = useState<CourseEnrollment["goal_type"]>(enrollment.goal_type);
  const [examName, setExamName] = useState(enrollment.exam_name ?? "");
  const [examDate, setExamDate] = useState(enrollment.exam_date ?? "");
  const [targetScore, setTargetScore] = useState(
    enrollment.target_score != null ? String(enrollment.target_score) : "",
  );
  const [fullScore, setFullScore] = useState(String(enrollment.full_score ?? 100));
  const [weeklyDays, setWeeklyDays] = useState<number[]>(enrollment.weekly_days ?? [1, 2, 3, 4, 5, 6, 7]);
  const [sessionMinutes, setSessionMinutes] = useState(String(enrollment.session_minutes ?? 30));
  const [selfLevel, setSelfLevel] = useState<CourseEnrollment["self_level"]>(enrollment.self_level);
  const [teacherHints, setTeacherHints] = useState(enrollment.teacher_hints ?? "");
  const [schoolExams, setSchoolExams] = useState<SchoolExamItem[]>(
    (enrollment.school_exams ?? []).map((entry) => ({ name: entry.name, date: entry.date })),
  );
  const [localReformYear, setLocalReformYear] = useState(
    enrollment.local_reform_year != null ? String(enrollment.local_reform_year) : "",
  );
  const [preferredTime, setPreferredTime] = useState(enrollment.preferred_time ?? "");
  const [sprintMode, setSprintMode] = useState(Boolean(enrollment.sprint_mode));

  const selectedTrack = tracks.find((entry) => entry.id === trackId) ?? null;
  const subjects = selectedTrack?.subjects ?? [];

  function cleanSchoolExams(): SchoolExamItem[] {
    return schoolExams
      .map((item) => ({ name: item.name.trim(), date: item.date.trim() }))
      .filter((item) => item.name.length > 0 && /^\d{4}-\d{2}-\d{2}$/.test(item.date));
  }

  const save = useMutation({
    mutationFn: async () => {
      if (name.trim() !== course.name || goal.trim() !== (course.goal ?? "")) {
        await updateCourse(course.id, { name: name.trim(), goal: goal.trim() });
      }
      const parsedReform = localReformYear.trim() ? Number(localReformYear) : null;
      return saveEnrollment(course.id, {
        goal_type: goalType,
        exam_name: examName.trim(),
        exam_date: examDate.trim() || null,
        target_score: targetScore.trim() === "" ? null : Number(targetScore),
        full_score: Number(fullScore) || 100,
        weekly_days: weeklyDays.length ? [...weeklyDays].sort((a, b) => a - b) : [1, 2, 3, 4, 5],
        session_minutes: Math.max(5, Math.min(1440, Number(sessionMinutes) || 30)),
        self_level: selfLevel,
        hard_units: enrollment.hard_units ?? [],
        teacher_hints: teacherHints.trim(),
        track_id: trackId || null,
        subject_id: subjectId || null,
        school_exams: cleanSchoolExams(),
        local_reform_year: parsedReform && Number.isFinite(parsedReform) ? parsedReform : null,
        preferred_time: preferredTime.trim() || null,
        sprint_mode: sprintMode,
      });
    },
    onSuccess: (updated) => {
      if (selectedTrack) {
        applyAudienceTheme(selectedTrack.theme_band);
      }
      queries.setQueryData(learnerKeys.enrollment(course.id), updated);
      void queries.invalidateQueries({ queryKey: courseKeys.all });
      void queries.invalidateQueries({ queryKey: courseKeys.dashboard });
      void queries.invalidateQueries({ queryKey: courseKeys.one(course.id) });
      void queries.invalidateQueries({ queryKey: courseKeys.journey(course.id) });
      void queries.invalidateQueries({ queryKey: learnerKeys.plan(course.id) });
      void queries.invalidateQueries({ queryKey: sprintKeys.one(course.id) });
      toast.success(t.common.saved);
      onSaved();
    },
  });

  const reschedule = useMutation({
    mutationFn: () =>
      rescheduleCourse(course.id, {
        exam_date: examDate.trim() || null,
        school_exams: cleanSchoolExams(),
      }),
    onSuccess: () => {
      void queries.invalidateQueries({ queryKey: learnerKeys.enrollment(course.id) });
      void queries.invalidateQueries({ queryKey: learnerKeys.plan(course.id) });
      void queries.invalidateQueries({ queryKey: courseKeys.dashboard });
      void queries.invalidateQueries({ queryKey: courseKeys.journey(course.id) });
      void queries.invalidateQueries({ queryKey: sprintKeys.one(course.id) });
      toast.success(t.tracks.rescheduleDone);
    },
  });

  function toggleDay(day: number) {
    setWeeklyDays((prev) =>
      prev.includes(day) ? (prev.length > 1 ? prev.filter((d) => d !== day) : prev) : [...prev, day],
    );
  }

  function handleTrackChange(nextTrackId: string) {
    setTrackId(nextTrackId);
    const nextTrack = tracks.find((entry) => entry.id === nextTrackId) ?? null;
    if (nextTrack) {
      const firstSub = nextTrack.subjects[0];
      setSubjectId(firstSub?.id ?? "");
      if (firstSub?.full_score) setFullScore(String(firstSub.full_score));
      setSessionMinutes(String(nextTrack.session_minutes_default));
      applyAudienceTheme(nextTrack.theme_band);
    } else {
      setSubjectId("");
    }
  }

  function handleSubjectChange(nextSubjectId: string) {
    setSubjectId(nextSubjectId);
    const matched = subjects.find((entry) => entry.id === nextSubjectId);
    if (matched?.full_score) {
      setFullScore(String(matched.full_score));
    }
  }

  function submit(event: FormEvent) {
    event.preventDefault();
    if (!name.trim()) return;
    save.mutate();
  }

  return (
    <form className="grid gap-4" onSubmit={submit}>
      <div className="grid gap-3 sm:grid-cols-2">
        <Field label={t.courses.name} required>
          <TextInput value={name} onChange={(e) => setName(e.target.value)} maxLength={120} required />
        </Field>
        <Field label={t.learner.goalType}>
          <Select
            value={goalType}
            onValueChange={(val) => setGoalType(val as CourseEnrollment["goal_type"])}
            options={Object.entries(t.learner.goals).map(([value, label]) => ({ value, label }))}
          />
        </Field>
      </div>

      {/* Track & Subject Picker */}
      {tracks.length > 0 ? (
        <div className="grid gap-3 rounded-lg border border-line-subtle bg-surface-sunken/40 p-3.5 sm:grid-cols-2">
          <Field label={t.tracks.chooseTrack}>
            <Select
              value={trackId || "__none__"}
              onValueChange={(val) => handleTrackChange(val === "__none__" ? "" : val)}
              options={[
                { value: "__none__", label: t.tracks.noTrackSelected },
                ...tracks.map((entry) => ({ value: entry.id, label: entry.name })),
              ]}
            />
          </Field>
          {subjects.length > 0 ? (
            <Field label={t.tracks.subjectLabel}>
              <Select
                value={subjectId || subjects[0].id}
                onValueChange={handleSubjectChange}
                options={subjects.map((sub) => ({ value: sub.id, label: sub.name }))}
              />
            </Field>
          ) : null}
        </div>
      ) : null}

      <Field label={t.courses.goal}>
        <Textarea rows={2} value={goal} onChange={(e) => setGoal(e.target.value)} maxLength={500} />
      </Field>

      {goalType === "exam" ? (
        <div className="grid gap-3 sm:grid-cols-2">
          <Field label={t.learner.examName}>
            <TextInput value={examName} onChange={(e) => setExamName(e.target.value)} maxLength={120} />
          </Field>
          <Field label={t.learner.examDate}>
            <TextInput type="date" value={examDate} onChange={(e) => setExamDate(e.target.value)} />
          </Field>
          <Field label={t.learner.targetScore}>
            <TextInput
              type="number"
              min="0"
              max={fullScore || undefined}
              step="any"
              value={targetScore}
              onChange={(e) => setTargetScore(e.target.value)}
            />
          </Field>
          <Field label={t.learner.fullScore}>
            <TextInput
              type="number"
              min="1"
              step="any"
              value={fullScore}
              onChange={(e) => setFullScore(e.target.value)}
              required
            />
          </Field>
        </div>
      ) : null}

      {/* Multi-date school_exams editor */}
      <div className="grid gap-2.5 rounded-lg border border-line-subtle bg-surface-page p-3.5">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <span className="inline-flex items-center gap-1.5 text-ui font-medium text-fg-primary">
            <Calendar size={15} aria-hidden="true" />
            <span>{t.tracks.schoolExamsLabel}</span>
          </span>
          <Button
            type="button"
            variant="ghost"
            size="sm"
            leftIcon={<Plus size={14} aria-hidden="true" />}
            onClick={() => setSchoolExams((prev) => [...prev, { name: "", date: "" }])}
          >
            {t.tracks.addSchoolExam}
          </Button>
        </div>
        {schoolExams.length > 0 ? (
          <div className="grid gap-2">
            {schoolExams.map((entry, idx) => (
              <div key={idx} className="grid items-center gap-2 sm:grid-cols-[1fr_160px_auto]">
                <TextInput
                  aria-label={`${t.tracks.schoolExamsLabel} ${idx + 1}`}
                  value={entry.name}
                  placeholder={t.tracks.schoolExamNamePlaceholder}
                  onChange={(e) =>
                    setSchoolExams((prev) =>
                      prev.map((row, rowIdx) => (rowIdx === idx ? { ...row, name: e.target.value } : row)),
                    )
                  }
                  maxLength={60}
                />
                <TextInput
                  type="date"
                  aria-label={`${t.tracks.examDateLabel} ${idx + 1}`}
                  value={entry.date}
                  onChange={(e) =>
                    setSchoolExams((prev) =>
                      prev.map((row, rowIdx) => (rowIdx === idx ? { ...row, date: e.target.value } : row)),
                    )
                  }
                />
                <Button
                  type="button"
                  variant="ghost"
                  size="sm"
                  aria-label={t.tracks.removeSchoolExam}
                  onClick={() => setSchoolExams((prev) => prev.filter((_, rowIdx) => rowIdx !== idx))}
                >
                  <Trash2 size={14} aria-hidden="true" />
                </Button>
              </div>
            ))}
          </div>
        ) : null}
        <div className="flex flex-wrap items-center justify-between gap-2 pt-1">
          <Button
            type="button"
            variant="secondary"
            size="sm"
            leftIcon={<RefreshCw size={14} aria-hidden="true" />}
            pending={reschedule.isPending}
            onClick={() => reschedule.mutate()}
            data-testid="course-reschedule-btn"
          >
            {t.tracks.rescheduleButton}
          </Button>
          <a
            href={courseCalendarIcsUrl(course.id)}
            download={`${course.id}.ics`}
            className="inline-flex items-center gap-1.5 text-caption font-medium text-accent-strong hover:underline"
            data-testid="course-calendar-ics-link"
          >
            <Download size={14} aria-hidden="true" />
            <span>{t.tracks.downloadCalendar}</span>
          </a>
        </div>
        {reschedule.isError ? <Problem error={reschedule.error} /> : null}
      </div>

      {/* Local reform year & preferred time */}
      <div className="grid gap-3 sm:grid-cols-2">
        <Field label={t.tracks.reformYearLabel}>
          <TextInput
            type="number"
            min="2000"
            max="2040"
            value={localReformYear}
            onChange={(e) => setLocalReformYear(e.target.value)}
            placeholder="2024"
          />
        </Field>
        <Field label={t.tracks.preferredTimeLabel}>
          <TextInput
            type="time"
            value={preferredTime}
            onChange={(e) => setPreferredTime(e.target.value)}
          />
        </Field>
      </div>

      <div className="grid gap-3 sm:grid-cols-2">
        <Field label={t.learner.selfLevel}>
          <Select
            value={selfLevel}
            onValueChange={(val) => setSelfLevel(val as CourseEnrollment["self_level"])}
            options={Object.entries(t.learner.selfLevels).map(([value, label]) => ({ value, label }))}
          />
        </Field>
        <Field label={t.learner.sessionMinutes}>
          <TextInput
            type="number"
            min="5"
            max="1440"
            value={sessionMinutes}
            onChange={(e) => setSessionMinutes(e.target.value)}
            required
          />
        </Field>
      </div>

      <div className="grid gap-1.5">
        <span className="text-ui font-medium text-fg-primary">{t.learner.weeklyDays}</span>
        <div className="flex flex-wrap gap-2">
          {WEEKDAYS.map((day) => (
            <Chip
              key={day}
              selected={weeklyDays.includes(day)}
              onClick={() => toggleDay(day)}
            >
              {t.learner.weekdays[day - 1]}
            </Chip>
          ))}
        </div>
      </div>

      {/* G0.5 Sprint mode toggle */}
      <div className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-line-subtle bg-surface-sunken/40 px-3.5 py-2.5">
        <div className="grid gap-0.5">
          <div className="flex items-center gap-2">
            <span className="text-ui font-medium text-fg-primary">{t.sprint.title}</span>
            {sprintMode ? <Badge tone="warn">{t.sprint.badge}</Badge> : null}
          </div>
          <span className="text-caption text-fg-secondary">{t.sprint.subtitle}</span>
        </div>
        <Checkbox
          checked={sprintMode}
          onChange={(e) => setSprintMode(e.target.checked)}
          label={sprintMode ? t.sprint.toggleOff : t.sprint.toggleOn}
        />
      </div>

      <Field label={t.learner.teacherHints}>
        <Textarea rows={2} value={teacherHints} onChange={(e) => setTeacherHints(e.target.value)} maxLength={2000} />
      </Field>

      {savedNotice ? (
        <div className="flex flex-wrap items-center justify-between gap-2 rounded-md border border-ok/30 bg-ok-soft px-3.5 py-2.5 text-ui text-ok-text">
          <span>{t.courseHub.settingsSavedHint}</span>
          <Button variant="secondary" size="sm" pending={rebuilding} onClick={onReplan}>
            {t.courseHub.replanNow}
          </Button>
        </div>
      ) : null}

      {save.isError ? <Problem error={save.error} /> : null}

      <div className="flex flex-wrap justify-end gap-2 pb-[env(safe-area-inset-bottom)] pt-2">
        <Button variant="secondary" onClick={onClose} className="min-h-11 sm:min-h-10">
          {t.common.cancel}
        </Button>
        <Button type="submit" variant="primary" pending={save.isPending} className="min-h-11 sm:min-h-10">
          {t.learner.saveCourse}
        </Button>
      </div>
    </form>
  );
}
