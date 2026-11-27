import "./compete.css";
import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { useSearchParams } from "react-router";
import {
  Award,
  Clock,
  EmptyState,
  Field,
  Select,
  Sparkles,
  Tabs,
  Users,
  Wifi,
} from "../../ui";
import t from "../../locales/zh-CN.json";
import { courseKeys, listCourses } from "../courses/api";
import type { GhostReplay } from "./api";
import { AiSparringPanel } from "./ai-sparring-panel";
import { ChallengeCodesPanel } from "./challenge-codes-panel";
import { CoopGoalsPanel } from "./coop-goals-panel";
import { GhostRacePanel } from "./ghost-race-panel";
import { LanRoomPanel } from "./lan-room-panel";

export type CompeteTabId = "ghost" | "sparring" | "challenge" | "lanRoom" | "coop";

export interface CompetePageProps {
  initialCourseId?: string;
  initialTab?: CompeteTabId;
  primaryTheme?: boolean;
}

export function CompetePage({
  initialCourseId,
  initialTab = "ghost",
  primaryTheme = false,
}: CompetePageProps) {
  const [searchParams] = useSearchParams();
  const [activeTab, setActiveTab] = useState<CompeteTabId>(
    (searchParams.get("tab") as CompeteTabId | null) || initialTab,
  );
  const [selectedCourseId, setSelectedCourseId] = useState<string>(
    initialCourseId ?? searchParams.get("courseId") ?? "",
  );
  const [importedReplay, setImportedReplay] = useState<GhostReplay | null>(null);

  const coursesQuery = useQuery({
    queryKey: courseKeys.all,
    queryFn: listCourses,
    enabled: !initialCourseId,
  });

  const courses = coursesQuery.data ?? [];
  const effectiveCourseId = selectedCourseId || courses[0]?.id || "";
  const urlRoomId = searchParams.get("roomId") ?? "";
  const urlJoinCode = searchParams.get("joinCode") ?? "";

  return (
    <div className="grid min-w-0 gap-5 py-4 sm:py-7" data-testid="compete-hub-page">
      <div className="cs-hero-stage rounded-xl p-5 sm:p-6">
        <div className="grid gap-3 sm:flex sm:items-end sm:justify-between">
          <div className="grid gap-1">
            <h1 className="text-title font-semibold text-fg-primary sm:text-headline">
              {t.compete.heading}
            </h1>
            <p className="text-ui text-fg-secondary">{t.compete.lead}</p>
          </div>

          {courses.length > 0 ? (
            <div className="w-full sm:w-64">
              <Field label={t.compete.common.courseSelect}>
                <Select
                  value={effectiveCourseId}
                  onValueChange={setSelectedCourseId}
                  options={courses.map((course) => ({ value: course.id, label: course.name }))}
                  aria-label={t.compete.common.courseSelect}
                />
              </Field>
            </div>
          ) : null}
        </div>
      </div>

      {!effectiveCourseId && activeTab !== "coop" && activeTab !== "lanRoom" ? (
        <EmptyState title={t.compete.common.noItems} />
      ) : (
        <Tabs
          value={activeTab}
          onValueChange={(next) => setActiveTab(next as CompeteTabId)}
          items={[
            {
              value: "ghost",
              label: t.compete.tabs.ghost,
              icon: <Clock size={15} aria-hidden="true" />,
              content: (
                <GhostRacePanel
                  courseId={effectiveCourseId}
                  externalReplay={importedReplay}
                  onClearExternalReplay={() => setImportedReplay(null)}
                />
              ),
            },
            {
              value: "sparring",
              label: t.compete.tabs.sparring,
              icon: <Sparkles size={15} aria-hidden="true" />,
              content: (
                <AiSparringPanel
                  courseId={effectiveCourseId}
                  primaryTheme={primaryTheme}
                />
              ),
            },
            {
              value: "challenge",
              label: t.compete.tabs.challenge,
              icon: <Award size={15} aria-hidden="true" />,
              content: (
                <ChallengeCodesPanel
                  courseId={effectiveCourseId}
                  onStartImportedRace={(replay) => {
                    setImportedReplay(replay);
                    setActiveTab("ghost");
                  }}
                />
              ),
            },
            {
              value: "lanRoom",
              label: t.compete.tabs.lanRoom,
              icon: <Wifi size={15} aria-hidden="true" />,
              content: (
                <LanRoomPanel
                  courseId={effectiveCourseId}
                  initialMode={urlRoomId ? "guest" : "host"}
                  initialRoomId={urlRoomId}
                  initialJoinCode={urlJoinCode}
                />
              ),
            },
            {
              value: "coop",
              label: t.compete.tabs.coop,
              icon: <Users size={15} aria-hidden="true" />,
              content: <CoopGoalsPanel courseId={effectiveCourseId || undefined} />,
            },
          ]}
        />
      )}
    </div>
  );
}

export default CompetePage;
