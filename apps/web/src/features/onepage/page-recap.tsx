import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Link, useNavigate } from "react-router";
import { Button } from "../../ui";
import t from "../../locales/zh-CN.json";
import { courseFromPage } from "./api";
import "./onepage.css";

const copy = t.onepage;

/** What the learner believed when they came, and how they put it themselves at the end. */
export function PageBelief({ believed, ownWords }: { believed?: string | null; ownWords?: string | null }) {
  if (!believed && !ownWords) return null;
  return (
    <section className="onepage-belief" data-testid="recap-belief">
      {believed ? <div><h2>{copy.recapBelieved}</h2><p>{believed}</p></div> : null}
      {ownWords ? <div className="is-own"><h2>{copy.recapOwnWords}</h2><p>{ownWords}</p></div> : null}
    </section>
  );
}

export function PageNext({ pageLessonId }: { pageLessonId: string }) {
  const navigate = useNavigate();
  const queries = useQueryClient();
  const course = useMutation({
    mutationFn: () => courseFromPage(pageLessonId),
    onSuccess: ({ id }) => { void queries.invalidateQueries({ queryKey: ["courses"] }); navigate(`/courses/${id}`); },
  });
  return (
    <>
      <Link className="button primary min-h-11 justify-center" to="/page">{copy.recapAnother}</Link>
      <Button variant="secondary" pending={course.isPending} onClick={() => course.mutate()}>{copy.recapCourse}</Button>
      {course.isError ? <p role="alert" className="text-ui text-danger-text">{course.error.message}</p> : null}
    </>
  );
}
