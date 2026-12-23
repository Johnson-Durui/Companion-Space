/** How long a browser may take to list its voices. Chrome fills the list only after the first request. */
const LISTING_MS = 1000;

/**
 * The browser's voices are of two kinds. Some run on this device; the others send every sentence to a service on
 * the internet, and the browser may pick one of those by itself. Only the first kind is used here.
 */
export function voiceOnThisDevice(lang = "zh-CN", preferred?: string): SpeechSynthesisVoice | undefined {
  const here = window.speechSynthesis.getVoices().filter((voice) => voice.localService);
  const wanted = normalized(lang);
  return (
    here.find((voice) => preferred && (voice.voiceURI === preferred || voice.name === preferred)) ??
    here.find((voice) => normalized(voice.lang) === wanted) ??
    here.find((voice) => normalized(voice.lang).split("-")[0] === wanted.split("-")[0])
  );
}

/** Go on as soon as the browser has listed its voices, which is at once except after the page was opened. */
export function whenVoicesAreListed(next: () => void) {
  const synth = window.speechSynthesis;
  if (synth.getVoices().length) {
    next();
    return;
  }
  let waiting = true;
  const once = () => {
    if (waiting) next();
    waiting = false;
  };
  synth.addEventListener("voiceschanged", once, { once: true });
  window.setTimeout(once, LISTING_MS);
}

function normalized(lang: string) {
  return lang.toLowerCase().replaceAll("_", "-");
}
