import { useMutation, useQuery } from "@tanstack/react-query";
import { Link, useLocation, useNavigate } from "react-router";
import { ArrowRight, Play } from "../../ui";
import { FocusShell } from "../../shell/FocusShell";
import t from "../../locales/zh-CN.json";
import { fetchSample, sampleKey } from "../replay/sample-api";
import { PageDrop, useBegun } from "./page-drop";
import "../onboarding/welcome.css";

const copy = t.onepage;

/** The first screen of the app, and the place to come back to with the next page. */
export default function WelcomePage() {
  const navigate = useNavigate();
  const location = useLocation();
  const begun = useBegun();
  const sample = useQuery({ queryKey: sampleKey, queryFn: fetchSample, staleTime: Infinity });
  const leave = useMutation({ mutationFn: begun, onSettled: () => navigate("/") });
  return (
    <FocusShell className="welcome-shell" flowName={copy.flowName} exitLabel={copy.exit} onExit={() => leave.mutate()}>
      <div className="welcome-flow" data-step="1" data-testid="page-welcome">
        <aside className="welcome-art" aria-hidden={!sample.data}>
          <img className="welcome-plate" src="/atelier/lecture.webp" alt="" fetchPriority="high" />
          {sample.data ? (
            <Link className="welcome-lesson" to="/sample-lesson" data-testid="welcome-flagship-sample-link">
              <span className="welcome-lesson-title">{t.onboarding.sampleTitle}</span>
              <span className="welcome-lesson-action">
                <span className="welcome-play"><Play size={16} aria-hidden="true" /></span>
                <span>{t.onboarding.trySampleNoConfig}</span>
                <span>{t.onboarding.trySampleHint}</span>
              </span>
            </Link>
          ) : null}
        </aside>
        <section className="welcome-setup">
          <div className="welcome-question">
            <h1>{copy.heading}</h1>
            <p>{copy.lead}</p>
          </div>
          <PageDrop startWithText={(location.state as { text?: boolean } | null)?.text === true} />
          <p className="onepage-course">
            <Link to="/welcome/course" data-testid="welcome-course-link">{copy.courseInstead}<ArrowRight size={15} aria-hidden="true" /></Link>
          </p>
        </section>
      </div>
    </FocusShell>
  );
}
