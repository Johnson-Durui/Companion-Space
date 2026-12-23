// @vitest-environment happy-dom
import { afterEach, describe, expect, it, vi } from "vitest";
import { SpeechOutput } from "../speech-output";
import { playBrowserSpeech } from "../../features/voice/use-tutor-speech";
import { voiceOnThisDevice, whenVoicesAreListed } from "../browser-voice";

const online = { name: "Online (Natural)", voiceURI: "online", lang: "zh-CN", localService: false };
const onThisDevice = { name: "Huihui", voiceURI: "huihui", lang: "zh-CN", localService: true };
const cantonese = { name: "Tracy", voiceURI: "tracy", lang: "zh_HK", localService: true };

function browserWith(...voices: object[]) {
  const spoken: Array<{ voice: unknown; onstart?: () => void; onend?: () => void }> = [];
  vi.stubGlobal("SpeechSynthesisUtterance", class {
    voice = null;
    constructor(public text: string) {}
  });
  vi.stubGlobal("speechSynthesis", {
    getVoices: () => voices,
    addEventListener: () => undefined,
    removeEventListener: () => undefined,
    cancel: () => undefined,
    speak: (utterance: (typeof spoken)[number]) => {
      spoken.push(utterance);
      utterance.onstart?.();
      utterance.onend?.();
    },
  });
  return spoken;
}

afterEach(() => vi.unstubAllGlobals());

describe("the browser's own voice", () => {
  it("uses a voice on this device even if the browser lists an online one first", async () => {
    const spoken = browserWith(online, cantonese, onThisDevice);
    await new Promise<void>((resolve, reject) => playBrowserSpeech("第一句。", { onEnd: resolve, onError: reject }));
    await new SpeechOutput().useBrowser(0, 1, "第二句。", { lang: "zh-CN" }, new AbortController().signal);
    expect(spoken.map((utterance) => utterance.voice)).toEqual([onThisDevice, onThisDevice]);
  });

  it("does not take an online voice that was named in an old setting", () => {
    browserWith(online, cantonese);
    expect(voiceOnThisDevice("zh-CN", online.voiceURI)).toBe(cantonese);
  });

  it("waits until the browser has listed its voices", async () => {
    const voices: object[] = [];
    browserWith();
    let listed: () => void = () => undefined;
    vi.stubGlobal("speechSynthesis", {
      getVoices: () => voices,
      addEventListener: (_: string, listener: () => void) => { listed = listener; },
    });
    const found = new Promise((resolve) => whenVoicesAreListed(() => resolve(voiceOnThisDevice())));
    voices.push(onThisDevice);
    listed();
    expect(await found).toBe(onThisDevice);
  });

  it("stays silent when every voice needs the internet", async () => {
    const spoken = browserWith(online);
    await expect(
      new Promise<void>((resolve, reject) =>
        playBrowserSpeech("第一句。", { onEnd: resolve, onError: () => reject(new Error("silent")) })),
    ).rejects.toThrow("silent");
    const inClass = new SpeechOutput().useBrowser(0, 1, "第二句。", { lang: "zh-CN" }, new AbortController().signal);
    await expect(inClass).rejects.toThrow();
    expect(spoken).toEqual([]);
  });
});
