import { useEffect, useState, type ReactNode } from "react";
import { useQuery } from "@tanstack/react-query";
import { Link, useLocation, useNavigate } from "react-router";
import clsx from "clsx";
import t from "../locales/zh-CN.json";
import { listCourses } from "../features/courses/api";
import { getEnrollment, getLearnerProfile, learnerKeys } from "../features/learner/api";
import { fetchSessionIdentity } from "../features/parent/api";
import { useReadiness } from "../features/settings/use-readiness";
import { onlineServicesOf, useRuntimeStatus } from "../features/settings/use-runtime-status";
import { TutorCallOverlay } from "../features/study-room/TutorCallOverlay";
import { useActiveTutor } from "../features/tutors/use-active-tutor";
import { applyAudienceTheme } from "../styles/tutor-themes";
import { BookOpen, BrandMark, Home, Popover, Settings, Toaster, TooltipProvider, TutorChip, Users } from "../ui";
import { Award, Clock, Shield, Sparkles, TrendingUp } from "../ui/icons";

const DESK_NAV = [
  { to: "/", label: t.app.today, icon: Home },
  { to: "/courses", label: t.app.courses, icon: BookOpen },
  { to: "/tutors", label: t.app.teachers, icon: Users },
  { to: "/settings", label: t.app.settings, icon: Settings },
] as const;

const COMPANION_SPACE_NAV = [
  { to: "/study-room", label: t.app.titles.studyRoom, icon: Clock },
  { to: "/compete", label: t.app.titles.compete, icon: TrendingUp },
  { to: "/collection", label: t.app.titles.collection, icon: Award },
  { to: "/parent", label: t.app.titles.parent, icon: Shield },
] as const;

export function navActive(to: string, pathname: string): boolean {
  if (to === "/") {
    return pathname === "/";
  }
  if (to === "/courses") {
    return (
      pathname === "/courses"
      || pathname.startsWith("/courses/")
      || pathname.startsWith("/lessons/")
      || pathname.startsWith("/plan-items/")
    );
  }
  if (to === "/tutors") {
    return (
      pathname === "/tutors"
      || pathname.startsWith("/tutors/")
      || pathname.startsWith("/characters")
      || pathname.startsWith("/welcome")
      || pathname.startsWith("/sample-lesson")
    );
  }
  if (to === "/settings") {
    return pathname === "/settings" || pathname.startsWith("/settings/");
  }
  if (
    to === "/study-room"
    || to === "/compete"
    || to === "/collection"
    || to === "/parent"
  ) {
    return pathname === to || pathname.startsWith(`${to}/`);
  }
  return pathname === to;
}

function formatCurrentHHMM(now: Date): string {
  return `${String(now.getHours()).padStart(2, "0")}:${String(now.getMinutes()).padStart(2, "0")}`;
}

function todayStamp(now: Date): string {
  return `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, "0")}-${String(now.getDate()).padStart(2, "0")}`;
}

function isCallDismissedToday(courseId: string, stamp: string): boolean {
  try {
    return window.sessionStorage.getItem(`cs:tutor-call:dismissed:${courseId}:${stamp}`) === "1";
  } catch {
    return false;
  }
}

function markCallDismissedToday(courseId: string, stamp: string): void {
  try {
    window.sessionStorage.setItem(`cs:tutor-call:dismissed:${courseId}:${stamp}`, "1");
  } catch {
    // Ignore storage failures
  }
}

export interface AppShellProps {
  sessionReady?: boolean;
  children: ReactNode;
}

export function AppShell({ sessionReady = false, children }: AppShellProps) {
  const location = useLocation();
  const navigate = useNavigate();
  const readiness = useReadiness(sessionReady);
  const { tutor } = useActiveTutor(sessionReady);
  const aiReady = !sessionReady || readiness.isPending || readiness.readyForLessons;
  const runtime = useRuntimeStatus(sessionReady && readiness.readyForLessons);
  const onlineServices = onlineServicesOf(runtime.data?.capabilities ?? {});
  const [spacesOpen, setSpacesOpen] = useState(false);
  const [clockTick, setClockTick] = useState(() => Date.now());
  const [snoozedUntil, setSnoozedUntil] = useState<Record<string, number>>({});
  const [dismissedIds, setDismissedIds] = useState<Record<string, boolean>>({});

  // Sync global audience theme ([data-audience="primary|teen|adult"]) across all routes
  const profileQuery = useQuery({
    queryKey: learnerKeys.profile,
    queryFn: getLearnerProfile,
    enabled: sessionReady,
    staleTime: 60_000,
    retry: false,
  });

  const themeBand = (profileQuery.data as { theme_band?: string | null } | undefined)?.theme_band;
  useEffect(() => {
    if (themeBand) {
      applyAudienceTheme(themeBand);
    }
  }, [themeBand]);

  // Gracefully read session role so parent_ro phone sessions keep /parent cleanly reachable
  const sessionIdentityQuery = useQuery({
    queryKey: ["session-identity"],
    queryFn: () => fetchSessionIdentity().catch(() => null),
    enabled: sessionReady,
    staleTime: 60_000,
    retry: false,
  });
  const isParentReadOnly = Boolean(
    sessionIdentityQuery.data?.role === "parent_ro" || sessionIdentityQuery.data?.read_only,
  );

  // Scheduled Tutor Call check (reads real enrollment.preferred_time + course.name)
  const scheduledCoursesQuery = useQuery({
    queryKey: ["tutor-call-schedules"],
    queryFn: async () => {
      const courses = await listCourses().catch(() => []);
      const settled = await Promise.all(
        courses.slice(0, 12).map(async (course) => {
          const enrollment = await getEnrollment(course.id).catch(() => null);
          const preferredTime = (
            enrollment as unknown as { preferred_time?: string | null } | null
          )?.preferred_time;
          if (!preferredTime) return null;
          return {
            courseId: course.id,
            courseName: course.name,
            preferredTime,
          };
        }),
      );
      return settled.filter(
        (entry): entry is { courseId: string; courseName: string; preferredTime: string } =>
          entry !== null,
      );
    },
    enabled: sessionReady && !isParentReadOnly,
    staleTime: 60_000,
    retry: false,
  });

  useEffect(() => {
    if (!sessionReady || isParentReadOnly) return;
    const interval = window.setInterval(() => {
      setClockTick(Date.now());
    }, 30_000);
    return () => window.clearInterval(interval);
  }, [isParentReadOnly, sessionReady]);

  const scheduledCallCourse = (() => {
    if (!sessionReady || isParentReadOnly || location.pathname.startsWith("/parent")) {
      return null;
    }
    const entries = scheduledCoursesQuery.data ?? [];
    if (entries.length === 0) return null;
    const now = new Date(clockTick);
    const hhmm = formatCurrentHHMM(now);
    const stamp = todayStamp(now);
    for (const entry of entries) {
      if (entry.preferredTime !== hhmm) continue;
      if (dismissedIds[entry.courseId] || isCallDismissedToday(entry.courseId, stamp)) continue;
      const snoozeDeadline = snoozedUntil[entry.courseId] ?? 0;
      if (snoozeDeadline > clockTick) continue;
      return entry;
    }
    return null;
  })();

  const companionSpaceActive = COMPANION_SPACE_NAV.some((item) =>
    navActive(item.to, location.pathname),
  );

  return (
    <TooltipProvider>
      <div className="cs-desk-canvas min-h-dvh flex flex-col overflow-x-clip bg-surface-page text-fg-primary">
        <div aria-hidden="true" className="cs-desk-grid" />
        <a
          className="fixed left-2 -top-24 z-modal rounded-md bg-surface-card px-3 py-2 text-ui font-medium text-fg-primary shadow-2 focus:top-2"
          href="#main"
        >
          {t.app.skip}
        </a>

        <header className="sticky top-0 z-sticky border-b border-line-subtle/80 bg-surface-card/86 pt-[env(safe-area-inset-top)] backdrop-blur-xl">
          <div className="mx-auto flex min-h-14 md:min-h-16 max-w-[1220px] items-center justify-between gap-2 md:gap-3 px-3.5 md:px-6 lg:px-8">
            <Link
              to="/"
              className="group inline-flex shrink-0 items-center gap-2.5 sm:gap-3 min-h-11"
            >
              <span className="inline-flex rounded-md p-0.5 ring-1 ring-accent/20 transition-transform duration-fast group-hover:scale-[1.03]">
                <BrandMark size={32} className="sm:h-[34px] sm:w-[34px]" />
              </span>
              <span className="grid leading-tight">
                <strong className="whitespace-nowrap text-ui sm:text-body font-semibold tracking-wide text-fg-primary">
                  {t.app.name}
                </strong>
                <small className="hidden min-[390px]:block md:hidden xl:block whitespace-nowrap text-caption text-fg-secondary">
                  {t.richUi.studioSubtitle}
                </small>
              </span>
            </Link>

            <nav
              className="cs-glass-nav hidden md:flex shrink-0 items-center gap-1 rounded-full p-1"
              aria-label={t.app.name}
            >
              {DESK_NAV.map(({ to, label, icon: Icon }) => {
                const active = navActive(to, location.pathname);
                return (
                  <Link
                    key={to}
                    to={to}
                    aria-current={active ? "page" : undefined}
                    className={clsx(
                      "relative inline-flex min-h-9 shrink-0 whitespace-nowrap items-center gap-1.5 lg:gap-2 rounded-full px-2.5 lg:px-3.5 text-ui transition-[background-color,color,box-shadow] duration-fast ease-out",
                      active
                        ? "bg-surface-card font-semibold text-accent-strong shadow-1 ring-1 ring-accent/25"
                        : "font-medium text-fg-secondary hover:bg-surface-card/55 hover:text-fg-primary",
                    )}
                  >
                    <Icon size={16} strokeWidth={active ? 2.1 : 1.85} aria-hidden="true" />
                    <span>{label}</span>
                    {active ? (
                      <span
                        aria-hidden="true"
                        className="h-1.5 w-1.5 rounded-full bg-accent"
                      />
                    ) : null}
                  </Link>
                );
              })}

              {/* Direct Study Room quick link on wide desktop */}
              <Link
                to="/study-room"
                aria-current={navActive("/study-room", location.pathname) ? "page" : undefined}
                className={clsx(
                  "relative hidden xl:inline-flex min-h-9 shrink-0 whitespace-nowrap items-center gap-1.5 rounded-full px-3.5 text-ui transition-[background-color,color,box-shadow] duration-fast ease-out",
                  navActive("/study-room", location.pathname)
                    ? "bg-surface-card font-semibold text-accent-strong shadow-1 ring-1 ring-accent/25"
                    : "font-medium text-fg-secondary hover:bg-surface-card/55 hover:text-fg-primary",
                )}
              >
                <Clock size={15} aria-hidden="true" />
                <span>{t.studyRoom.heading}</span>
              </Link>
            </nav>

            <div className="flex shrink-0 items-center justify-end gap-1.5 sm:gap-2 min-w-0">
              {isParentReadOnly ? (
                <Link
                  to="/parent"
                  data-testid="parent-ro-pill"
                  className="inline-flex min-h-9 shrink-0 items-center gap-1.5 rounded-full border border-accent/35 bg-accent-soft px-2.5 text-caption font-semibold text-accent-strong whitespace-nowrap"
                >
                  <Shield size={14} aria-hidden="true" />
                  <span>{t.parent.readonlyBadge}</span>
                </Link>
              ) : null}

              {/* Companion Spaces Popover (reaches /study-room, /compete, /collection, /parent cleanly on desktop & mobile) */}
              <Popover
                open={spacesOpen}
                onOpenChange={setSpacesOpen}
                side="bottom"
                align="end"
                trigger={
                  <button
                    type="button"
                    data-testid="shell-spaces-trigger"
                    aria-label={t.courseHub.more}
                    aria-expanded={spacesOpen}
                    className={clsx(
                      "inline-flex min-h-11 sm:min-h-9 shrink-0 whitespace-nowrap items-center gap-1.5 rounded-full border px-2.5 sm:px-3 text-caption font-medium transition-colors duration-fast",
                      companionSpaceActive
                        ? "border-accent/40 bg-accent-soft text-accent-strong"
                        : "border-line-subtle bg-surface-card/85 text-fg-secondary hover:text-fg-primary",
                    )}
                  >
                    <Sparkles size={15} aria-hidden="true" />
                    <span className="hidden sm:inline">{t.courseHub.more}</span>
                  </button>
                }
                className="w-56"
              >
                <nav
                  aria-label={t.courseHub.more}
                  data-testid="shell-spaces-menu"
                  className="grid gap-1"
                >
                  {COMPANION_SPACE_NAV.map(({ to, label, icon: Icon }) => {
                    const active = navActive(to, location.pathname);
                    return (
                      <Link
                        key={to}
                        to={to}
                        onClick={() => setSpacesOpen(false)}
                        aria-current={active ? "page" : undefined}
                        className={clsx(
                          "flex min-h-10 items-center gap-2.5 rounded-lg px-3 py-2 text-ui transition-colors duration-fast",
                          active
                            ? "bg-accent-soft font-semibold text-accent-strong"
                            : "text-fg-primary hover:bg-surface-sunken",
                        )}
                      >
                        <Icon size={16} aria-hidden="true" />
                        <span>{label}</span>
                      </Link>
                    );
                  })}
                </nav>
              </Popover>

              {aiReady ? runtime.data ? (
                <Link
                  to="/settings/ai"
                  data-testid="readiness-indicator"
                  data-ready="true"
                  title={onlineServices.length
                    ? t.app.onlineDetail.replace("{services}", onlineServices.join("、"))
                    : undefined}
                  className="hidden lg:inline-flex min-h-9 shrink-0 items-center gap-1.5 rounded-full border border-line-subtle bg-surface-card/85 px-3 text-caption font-medium text-fg-secondary whitespace-nowrap shadow-1"
                >
                  <span
                    aria-hidden="true"
                    className={clsx("h-2 w-2 rounded-full ring-3", onlineServices.length ? "bg-accent ring-accent-soft" : "bg-ok ring-ok-soft")}
                  />
                  <span>{onlineServices.length ? t.app.online : t.app.local}</span>
                </Link>
              ) : null : (
                <Link
                  to="/settings/ai"
                  data-testid="readiness-indicator"
                  data-ready="false"
                  aria-label={t.app.aiNotReady}
                  className="inline-flex min-h-11 sm:min-h-9 shrink-0 items-center gap-1.5 rounded-full border border-warn/35 bg-warn-soft px-2.5 sm:px-3 text-caption font-semibold text-warn-text whitespace-nowrap shadow-1 transition-colors duration-fast ease-out hover:bg-warn-soft/80"
                >
                  <span aria-hidden="true" className="h-2 w-2 shrink-0 rounded-full bg-warn" />
                  <span className="lg:hidden">{t.app.aiNotReadyShort}</span>
                  <span className="hidden lg:inline">{t.app.aiNotReady}</span>
                </Link>
              )}
              {tutor ? (
                <Link
                  to="/tutors"
                  data-testid="header-tutor-chip"
                  aria-label={`${t.tutorsGallery.currentTeacher}：${tutor.name}`}
                  className="inline-flex min-h-11 sm:min-h-9 shrink-0 whitespace-nowrap items-center rounded-full transition-transform duration-fast hover:scale-[1.02] active:scale-[0.98]"
                >
                  <TutorChip
                    name={tutor.name}
                    src={tutor.appearance.src}
                    subtitle={tutor.tagline ? <span className="hidden xl:inline">{tutor.tagline}</span> : undefined}
                  />
                </Link>
              ) : null}
            </div>
          </div>
        </header>

        <main
          id="main"
          className="mx-auto w-full min-w-0 max-w-[1220px] flex-1 px-3.5 sm:px-4 pb-[calc(5.25rem+env(safe-area-inset-bottom))] md:px-8 md:pb-10"
        >
          <div key={location.pathname} className="cs-route-enter min-w-0">
            {children}
          </div>
        </main>

        <footer className="hidden md:block border-t border-line-subtle/70 bg-surface-card/45">
          <div className="mx-auto flex max-w-[1220px] items-center justify-between gap-4 px-8 py-4 text-caption text-fg-tertiary">
            <span className="font-medium text-fg-secondary">{t.app.name} · Companion Space</span>
            <span>{t.richUi.footerTagline}</span>
            <span className="font-mono">127.0.0.1</span>
          </div>
        </footer>

        <nav
          data-testid="mobile-tab-bar"
          aria-label={`${t.app.name}导航`}
          className="fixed inset-x-0 bottom-0 z-dock flex md:hidden items-center justify-around gap-1 border-t border-line-subtle/90 bg-surface-card/95 px-2 pt-1.5 backdrop-blur-xl shadow-[0_-4px_16px_rgb(16_24_32/0.06)] pb-[max(0.35rem,env(safe-area-inset-bottom))]"
        >
          {DESK_NAV.map(({ to, label, icon: Icon }) => {
            const active = navActive(to, location.pathname);
            return (
              <Link
                key={to}
                to={to}
                aria-current={active ? "page" : undefined}
                className={clsx(
                  "relative flex min-h-12 flex-1 flex-col items-center justify-center gap-0.5 rounded-lg text-caption transition-colors duration-fast ease-out active:scale-[0.97]",
                  active
                    ? "bg-accent-soft/80 font-semibold text-accent-strong"
                    : "font-medium text-fg-secondary",
                )}
              >
                {active ? (
                  <span
                    aria-hidden="true"
                    className="absolute top-0.5 h-0.5 w-6 rounded-full bg-accent"
                  />
                ) : null}
                <Icon size={20} strokeWidth={active ? 2.2 : 1.85} aria-hidden="true" />
                <span>{label}</span>
              </Link>
            );
          })}
        </nav>

        {scheduledCallCourse ? (
          <TutorCallOverlay
            open
            courseId={scheduledCallCourse.courseId}
            courseName={scheduledCallCourse.courseName}
            tutorName={tutor?.name ?? t.classroom.teacher}
            tutorAvatarUrl={tutor?.appearance.src}
            preferredTime={scheduledCallCourse.preferredTime}
            onStartLesson={() => {
              const stamp = todayStamp(new Date());
              markCallDismissedToday(scheduledCallCourse.courseId, stamp);
              setDismissedIds((prev) => ({ ...prev, [scheduledCallCourse.courseId]: true }));
              void navigate(`/courses/${scheduledCallCourse.courseId}`);
            }}
            onSnooze={(minutes) => {
              setSnoozedUntil((prev) => ({
                ...prev,
                [scheduledCallCourse.courseId]: Date.now() + minutes * 60_000,
              }));
            }}
            onDismiss={() => {
              const stamp = todayStamp(new Date());
              markCallDismissedToday(scheduledCallCourse.courseId, stamp);
              setDismissedIds((prev) => ({ ...prev, [scheduledCallCourse.courseId]: true }));
            }}
          />
        ) : null}
      </div>
      <Toaster mobileBottomOffset />
    </TooltipProvider>
  );
}
