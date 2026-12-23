import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router";
import t from "../../locales/zh-CN.json";
import { fetchPageDesk, pageKeys, type PageLesson } from "./api";
import { PageDrop } from "./page-drop";

const copy = t.onepage;
const RECENT = 3;

function Recent({ lesson }: { lesson: PageLesson }) {
  const open = lesson.lesson_status === "active" || lesson.lesson_status === "paused";
  return (
    <li>
      <Link to={`/lessons/${lesson.lesson_id}`}>
        <b>{lesson.title}</b>
        <span>{lesson.believed ? copy.believed.replace("{text}", lesson.believed) : lesson.question || lesson.source?.title}</span>
        <em>{open ? copy.recentGoOn : copy.recentAgain}</em>
      </Link>
    </li>
  );
}

/** The top of the start page: a place for the next page, and what the last ones left behind. */
export function PageDesk() {
  const desk = useQuery({ queryKey: pageKeys.desk, queryFn: fetchPageDesk });
  const recent = (desk.data?.lessons ?? []).filter(({ lesson_id }) => lesson_id).slice(0, RECENT);
  const due = desk.data?.due_review_count ?? 0;
  return (
    <section className="onepage-strip" aria-label={copy.heading} data-testid="page-desk">
      <PageDrop compact />
      {due > 0 && desk.data?.course_id ? (
        <p className="onepage-due">
          <span>{copy.due.replace("{count}", String(due))}</span>
          <Link className="button primary" to={`/courses/${desk.data.course_id}/review/session`}>{copy.dueAction}</Link>
        </p>
      ) : null}
      {recent.length ? <ul className="onepage-recent" aria-label={copy.recent}>{recent.map((lesson) => <Recent key={lesson.id} lesson={lesson} />)}</ul> : null}
    </section>
  );
}
