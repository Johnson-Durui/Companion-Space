import { useEffect, useRef, useState, type PointerEvent } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Link, useNavigate, useParams } from "react-router";
import clsx from "clsx";
import { ApiError, type Character } from "../../app/api";
import { Loading } from "../../app/ui";
import { ChevronLeft, ChevronRight, Button, Field, Textarea, X } from "../../ui";
import { FocusShell } from "../../shell/FocusShell";
import t from "../../locales/zh-CN.json";
import { resolveCharacterStill } from "../characters/video-config";
import { ConnectWizardDialog } from "../settings/connect-wizard";
import { RuntimeDataNotice } from "../settings/runtime-data-notice";
import { useReadiness } from "../settings/use-readiness";
import { tutorGreeting, useActiveTutor } from "../tutors/use-active-tutor";
import { useVoiceQuestion } from "../voice/voice-question";
import {
  fetchPage, fetchPageLesson, pageKeys, pictureOf, startPageLesson, type PageLesson, type PageView, type Region,
} from "./api";
import "../onboarding/welcome.css";
import "./onepage.css";

const copy = t.onepage;
const POLL_MS = 1200;
const LARGEST_GRID = 60;

function Shell({ title, wide = true, children }: { title: string; wide?: boolean; children: React.ReactNode }) {
  return (
    <FocusShell className={clsx("welcome-shell onepage-shell", wide && "is-wide")} flowName={title} exitTo="/page" exitLabel={copy.another}>
      {children}
    </FocusShell>
  );
}

function Problem({ error }: { error: Error }) {
  return (
    <section className="onepage-lost">
      <h1>{copy.lostTitle}</h1>
      <p role="alert">{error.message}</p>
      <Link className="button primary" to="/page">{copy.lostAction}</Link>
    </section>
  );
}

function GoTo({ materialId, count, current }: { materialId: string; count: number; current?: number }) {
  const navigate = useNavigate();
  const [value, setValue] = useState(current ? String(current) : "");
  const number = Number(value);
  const valid = Number.isInteger(number) && number >= 1 && number <= count;
  return (
    <form className="onepage-goto" onSubmit={(event) => { event.preventDefault(); if (valid) navigate(`/page/${materialId}/${number}`); }}>
      <label>
        {copy.goTo}
        <input inputMode="numeric" value={value} aria-invalid={value !== "" && !valid} data-testid="page-number"
          onChange={(event) => setValue(event.target.value.replace(/\D/g, ""))} />
        {copy.goToOf.replace("{count}", String(count))}
      </label>
      <Button type="submit" variant="secondary" size="sm" disabled={!valid || number === current}>{copy.goToAction}</Button>
    </form>
  );
}

/** Which page of the file is it? */
export function PagePicker() {
  const { materialId = "" } = useParams();
  const first = useQuery({ queryKey: pageKeys.page(materialId, 1), queryFn: () => fetchPage(materialId, 1) });
  const [shown, setShown] = useState(LARGEST_GRID);
  if (first.isPending) return <Shell title={copy.flowName}><Loading /></Shell>;
  if (first.isError) return <Shell title={copy.flowName}><Problem error={first.error} /></Shell>;
  const { source } = first.data;
  return (
    <Shell title={source.title}>
      <section className="onepage-picker" data-testid="page-picker">
        <div className="welcome-question">
          <h1>{copy.pickTitle}</h1>
          <p>{copy.pickLead.replace("{title}", source.title).replace("{count}", String(source.page_count))}</p>
        </div>
        <GoTo materialId={materialId} count={source.page_count} />
        <ol>
          {Array.from({ length: Math.min(shown, source.page_count) }, (_, index) => index + 1).map((number) => (
            <li key={number}>
              <Link to={`/page/${materialId}/${number}`}>
                <Thumbnail materialId={materialId} number={number} />
                <span>{number}</span>
              </Link>
            </li>
          ))}
        </ol>
        {shown < source.page_count ? (
          <Button variant="secondary" onClick={() => setShown((count) => count + LARGEST_GRID)}>{copy.morePages}</Button>
        ) : null}
      </section>
    </Shell>
  );
}

/** A small picture, or the first words of a page that has none. */
function Thumbnail({ materialId, number }: { materialId: string; number: number }) {
  const [missing, setMissing] = useState(false);
  const words = useQuery({
    queryKey: pageKeys.page(materialId, number), queryFn: () => fetchPage(materialId, number), enabled: missing,
  });
  if (missing) return <span className="onepage-words">{words.data?.passages.map(({ text }) => text).join(" ").slice(0, 90)}</span>;
  return (
    <img src={pictureOf(materialId, number, "small")} loading="lazy" onError={() => setMissing(true)}
      alt={copy.pageAlt.replace("{page}", String(number))} />
  );
}

function PageSheet({ page, marked, onMark, region, onRegion, framing }: {
  page: PageView; marked: number[]; onMark: (number: number) => void;
  region: Region | null; onRegion: (region: Region | null) => void; framing: boolean;
}) {
  const sheet = useRef<HTMLDivElement>(null);
  const start = useRef<[number, number] | null>(null);
  const moved = useRef(false);
  const [draft, setDraft] = useState<Region | null>(null);
  const placed = page.has_picture;
  const at = (event: PointerEvent): [number, number] => {
    const box = sheet.current!.getBoundingClientRect();
    const share = (value: number) => Math.min(1, Math.max(0, value));
    return [share((event.clientX - box.left) / box.width), share((event.clientY - box.top) / box.height)];
  };
  const frameOf = (event: PointerEvent): Region | null => {
    if (!start.current) return null;
    const [x, y] = at(event);
    const [x0, y0] = start.current;
    return [Math.min(x, x0), Math.min(y, y0), Math.max(x, x0), Math.max(y, y0)];
  };
  const large = (frame: Region | null) => Boolean(frame && frame[2] - frame[0] > 0.03 && frame[3] - frame[1] > 0.012);
  const area = (box: readonly number[]) => ({
    left: `${box[0]! * 100}%`, top: `${box[1]! * 100}%`, width: `${(box[2]! - box[0]!) * 100}%`, height: `${(box[3]! - box[1]!) * 100}%`,
  });
  const frame = draft ?? region;

  if (!placed) {
    return (
      <div className="onepage-sheet is-text" data-testid="page-sheet">
        {page.passages.map(({ number, text }) => (
          <button key={number} type="button" aria-pressed={marked.includes(number)} data-testid={`passage-${number}`} onClick={() => onMark(number)}>{text}</button>
        ))}
      </div>
    );
  }
  return (
    <div
      ref={sheet} className="onepage-sheet" data-framing={framing || undefined} data-testid="page-sheet"
      onPointerDown={(event) => {
        if (event.button !== 0 || (event.pointerType !== "mouse" && !framing)) return;
        start.current = at(event);
        moved.current = false;
      }}
      onPointerMove={(event) => {
        const next = frameOf(event);
        if (!large(next)) return;
        if (!moved.current) sheet.current?.setPointerCapture(event.pointerId);
        moved.current = true;
        setDraft(next);
      }}
      onPointerUp={(event) => {
        const next = frameOf(event);
        start.current = null;
        setDraft(null);
        if (moved.current && large(next)) onRegion(next);
      }}
      onPointerCancel={() => { start.current = null; moved.current = false; setDraft(null); }}
      onClickCapture={(event) => { if (moved.current) { event.preventDefault(); event.stopPropagation(); moved.current = false; } }}
    >
      <img src={pictureOf(page.source.material_id, page.page_no, "full")} alt={copy.pageAlt.replace("{page}", String(page.page_no))} draggable={false} />
      {page.passages.filter(({ bbox }) => bbox).map(({ number, text, bbox }) => (
        <button
          key={number} type="button" className="onepage-passage" style={area(bbox!)} aria-pressed={marked.includes(number)}
          aria-label={text} data-testid={`passage-${number}`} onClick={() => onMark(number)}
        />
      ))}
      {frame ? <span className="onepage-frame" style={area(frame)} aria-hidden="true" /> : null}
    </div>
  );
}

function TutorRow({ tutors, chosen, onChoose }: { tutors: Character[]; chosen: string; onChoose: (id: string) => void }) {
  return (
    <div className="onepage-tutors" role="radiogroup" aria-label={copy.tutor}>
      {tutors.map((tutor) => (
        <button key={tutor.id} type="button" role="radio" aria-checked={tutor.id === chosen} onClick={() => onChoose(tutor.id)}>
          <img src={resolveCharacterStill(tutor, "today_greeting").url} alt="" loading="lazy" />
          <span>{tutor.name}</span>
        </button>
      ))}
    </div>
  );
}

/** The page itself: mark what is not clear, say it in your own words, and the lesson begins there. */
export function PageRoom() {
  const { materialId = "", pageNo = "1" } = useParams();
  const number = Number(pageNo);
  const navigate = useNavigate();
  const queries = useQueryClient();
  const page = useQuery({ queryKey: pageKeys.page(materialId, number), queryFn: () => fetchPage(materialId, number) });
  const { tutor, characters } = useActiveTutor(true);
  const readiness = useReadiness();
  const [marked, setMarked] = useState<number[]>([]);
  const [region, setRegion] = useState<Region | null>(null);
  const [framing, setFraming] = useState(false);
  const [question, setQuestion] = useState("");
  const [tutorId, setTutorId] = useState("");
  const [connecting, setConnecting] = useState(false);
  const [waiting, setWaiting] = useState<string | null>(null);

  const voice = useVoiceQuestion(tutorId || tutor?.id);
  const withSound = useRef(true);

  const enter = (lesson: PageLesson) => {
    void queries.invalidateQueries({ queryKey: pageKeys.desk });
    navigate(`/lessons/${lesson.lesson_id}`, { state: { fromLobby: true, autoStartAudio: withSound.current } });
  };
  const start = useMutation({
    mutationFn: () => startPageLesson(materialId, number, {
      question: question.trim(), passages: marked, region, character_id: tutorId || tutor?.id || null,
    }),
    onSuccess: (lesson) => { if (lesson.lesson_id) enter(lesson); else setWaiting(lesson.id); },
  });
  const progress = useQuery({
    queryKey: ["page-lessons", waiting], queryFn: () => fetchPageLesson(waiting!), enabled: waiting !== null,
    refetchInterval: (query) => (query.state.data?.status === "reading" || !query.state.data ? POLL_MS : false),
  });
  const entered = useRef(false);
  useEffect(() => {
    if (progress.data?.lesson_id && !entered.current) { entered.current = true; enter(progress.data); }
  });

  if (page.isPending) return <Shell title={copy.flowName}><Loading /></Shell>;
  if (page.isError) return <Shell title={copy.flowName}><Problem error={page.error} /></Shell>;

  const { source, passages, readable } = page.data;
  const chosen = characters.find(({ id }) => id === tutorId) ?? tutor;
  const failed = progress.data?.status === "failed" ? progress.data.error : null;
  const reading = waiting !== null && !failed && !progress.isError;
  const busy = start.isPending || reading;
  const connected = readiness.canTeach && readiness.canAnalyze;
  const blind = !readable && readiness.canSeeImages === false && connected;
  const errorText = failed ? t.errors[failed as keyof typeof t.errors] ?? t.errors.page_plan_failed
    : (start.error ?? progress.error)?.message;
  const errorCode = failed ?? (start.error instanceof ApiError ? start.error.code : undefined);
  const quiet = readiness.isPending ? null : connected ? null : copy.connectFirst;

  const go = () => voice.ask((audio) => {
    withSound.current = audio;
    entered.current = false;
    setWaiting(null);
    start.mutate();
  });
  const begin = () => { if (connected) go(); else setConnecting(true); };
  const mark = (passage: number) => setMarked((all) => (
    all.includes(passage) ? all.filter((entry) => entry !== passage) : [...all, passage].slice(-12)
  ));

  return (
    <Shell title={source.title}>
      <div className="onepage-room" data-testid="page-room">
        <div className="onepage-desk">
          {source.page_count > 1 ? (
            <nav className="onepage-turn" aria-label={copy.turn}>
              <Link aria-label={copy.previous} aria-disabled={number <= 1} to={`/page/${materialId}/${Math.max(1, number - 1)}`}><ChevronLeft size={18} aria-hidden="true" /></Link>
              <GoTo key={number} materialId={materialId} count={source.page_count} current={number} />
              <Link aria-label={copy.next} aria-disabled={number >= source.page_count} to={`/page/${materialId}/${Math.min(source.page_count, number + 1)}`}><ChevronRight size={18} aria-hidden="true" /></Link>
              <Link className="onepage-all" to={`/page/${materialId}`}>{copy.allPages}</Link>
            </nav>
          ) : null}
          <PageSheet key={number} page={page.data} marked={marked} onMark={mark} region={region} framing={framing}
            onRegion={(next) => { setRegion(next); setFraming(false); }} />
        </div>

        <section className="onepage-ask">
          <h1>{copy.askTitle}</h1>
          <p className="onepage-lead">
            <span className="onepage-by-mouse">{readable ? copy.askLead : copy.askLeadPhoto}</span>
            <span className="onepage-by-touch">{readable ? copy.askLeadTouch : copy.askLeadPhotoTouch}</span>
          </p>
          {page.data.has_picture ? (
            <div className="onepage-touch">
              <Button size="sm" variant={framing ? "primary" : "secondary"} aria-pressed={framing} onClick={() => setFraming((on) => !on)}>
                {framing ? copy.framing : copy.frame}
              </Button>
            </div>
          ) : null}
          {marked.length || region ? (
            <ul className="onepage-marks" data-testid="page-marks">
              {marked.map((entry) => {
                const text = passages[entry - 1]?.text ?? "";
                return (
                  <li key={entry}><span>{text}</span>
                    <button type="button" aria-label={copy.unmark.replace("{text}", text.slice(0, 20))} onClick={() => mark(entry)}><X size={14} aria-hidden="true" /></button></li>
                );
              })}
              {region ? (
                <li><span>{copy.framed}</span>
                  <button type="button" aria-label={copy.frameClear} onClick={() => setRegion(null)}><X size={14} aria-hidden="true" /></button></li>
              ) : null}
            </ul>
          ) : null}
          <Field label={copy.question}>
            <Textarea rows={3} maxLength={600} value={question} placeholder={copy.questionPlaceholder} data-testid="page-question"
              onChange={(event) => setQuestion(event.target.value)} />
          </Field>
          {chosen ? (
            <>
              <figure className="onepage-tutor">
                <img src={resolveCharacterStill(chosen, "today_greeting").url} alt="" />
                <figcaption><b>{chosen.name}</b><span>{tutorGreeting(chosen)}</span></figcaption>
              </figure>
              <TutorRow tutors={characters} chosen={chosen.id} onChoose={setTutorId} />
            </>
          ) : null}
          <div className="onepage-start">
            {errorText ? (
              <p role="alert" className="onepage-problem">{errorText}{" "}
                {errorCode === "vision_model_missing" || errorCode === "page_unreadable" ? <Link to="/page" state={{ text: true }}>{copy.pasteInstead}</Link> : null}
                {errorCode === "vision_model_missing" || errorCode === "model_role_missing" ? <Link to="/settings/ai">{copy.toConnections}</Link> : null}
              </p>
            ) : null}
            {blind && !errorText ? (
              <p className="onepage-problem">{copy.noVision}{" "}
                <Link to="/settings/ai">{copy.toConnections}</Link> <Link to="/page" state={{ text: true }}>{copy.pasteInstead}</Link></p>
            ) : null}
            <Button variant="primary" size="lg" pending={busy} disabled={blind} data-testid="start-page-lesson" onClick={begin}>
              {reading ? copy.reading : start.isPending ? copy.starting : copy.start}
            </Button>
            {quiet ? <p className="onepage-quiet">{quiet}</p> : (
              <>
                <RuntimeDataNotice className="onepage-quiet" roles={readable ? ["live", "analysis"] : ["vision", "live", "analysis"]} />
                {voice.service ? <p className="onepage-quiet">{t.voiceChoice.goesTo.replace("{service}", voice.service)}</p> : null}
              </>
            )}
          </div>
        </section>
      </div>
      <ConnectWizardDialog open={connecting} onOpenChange={setConnecting} onConnected={() => { setConnecting(false); readiness.refetch(); go(); }} />
      {voice.question}
    </Shell>
  );
}
