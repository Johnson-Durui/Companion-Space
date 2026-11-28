import { describe, expect, it } from "vitest";
import { AudioVisemeAnalyzer, SILENT_LIPSYNC_FRAME } from "../viseme-analyzer";

function makeSine(sampleRate: number, freqHz: number, amplitude: number, length = 1024): Float32Array {
  const out = new Float32Array(length);
  for (let i = 0; i < length; i += 1) {
    out[i] = amplitude * Math.sin((2 * Math.PI * freqHz * i) / sampleRate);
  }
  return out;
}

function makeSpectrumWithPeak(
  sampleRate: number,
  fftSize: number,
  peakLowHz: number,
  peakHighHz: number,
  peakDb = -6,
  floorDb = -80,
): Float32Array {
  const bins = new Float32Array(fftSize / 2);
  bins.fill(floorDb);
  const binHz = sampleRate / fftSize;
  const start = Math.max(1, Math.floor(peakLowHz / binHz));
  const end = Math.min(bins.length - 1, Math.ceil(peakHighHz / binHz));
  for (let i = start; i <= end; i += 1) {
    bins[i] = peakDb;
  }
  return bins;
}

describe("AudioVisemeAnalyzer", () => {
  const sampleRate = 48000;
  const fftSize = 1024;

  it("classifies dominant spectral bands into distinct visemes (aa, ee/ih, ou/oh, fv) and closes cleanly on silence", () => {
    const analyzer = new AudioVisemeAnalyzer({ hangoverMs: 60 });

    // 1. Initial silence -> sil
    const quiet = new Float32Array(fftSize);
    const quietFrame = analyzer.analyzeSamples(quiet, null, sampleRate, 0);
    expect(quietFrame.voiced).toBe(false);
    expect(quietFrame.viseme).toBe("sil");
    expect(quietFrame.open).toBe(0);

    // 2. Strong F1 jaw-open band (450-1000 Hz) -> "aa"
    const wave = makeSine(sampleRate, 700, 0.25, fftSize);
    const f1Spec = makeSpectrumWithPeak(sampleRate, fftSize, 550, 900, -4);
    const aaFrame = analyzer.analyzeSamples(wave, f1Spec, sampleRate, 20);
    expect(aaFrame.voiced).toBe(true);
    expect(aaFrame.viseme).toBe("aa");
    expect(aaFrame.open).toBeGreaterThan(0.4);

    // 3. Strong F2 spread band (1000-2600 Hz) -> "ee" or "ih"
    const spreadAnalyzer = new AudioVisemeAnalyzer();
    const f2Spec = makeSpectrumWithPeak(sampleRate, fftSize, 1300, 2300, -4);
    const eeFrame = spreadAnalyzer.analyzeSamples(
      makeSine(sampleRate, 1800, 0.22, fftSize),
      f2Spec,
      sampleRate,
      20,
    );
    expect(eeFrame.voiced).toBe(true);
    expect(["ee", "ih"]).toContain(eeFrame.viseme);
    expect(eeFrame.spread).toBeGreaterThan(eeFrame.round);

    // 4. Low rounded band (120-450 Hz) -> "oh" or "ou"
    const roundAnalyzer = new AudioVisemeAnalyzer();
    const lowSpec = makeSpectrumWithPeak(sampleRate, fftSize, 180, 380, -4);
    const roundFrame = roundAnalyzer.analyzeSamples(
      makeSine(sampleRate, 260, 0.22, fftSize),
      lowSpec,
      sampleRate,
      20,
    );
    expect(roundFrame.voiced).toBe(true);
    expect(["oh", "ou"]).toContain(roundFrame.viseme);
    expect(roundFrame.round).toBeGreaterThan(roundFrame.spread);

    // 5. High fricative/sibilant band (3000-7500 Hz) + high ZCR -> "fv"
    const sibAnalyzer = new AudioVisemeAnalyzer();
    const highSpec = makeSpectrumWithPeak(sampleRate, fftSize, 3600, 6800, -4);
    const highWave = makeSine(sampleRate, 5200, 0.16, fftSize);
    const fvFrame = sibAnalyzer.analyzeSamples(highWave, highSpec, sampleRate, 20);
    expect(fvFrame.voiced).toBe(true);
    expect(fvFrame.viseme).toBe("fv");
    expect(fvFrame.sibilant).toBeGreaterThan(0.35);

    // 6. Hysteresis hangover: brief 20ms dip stays voiced, 80ms breath pause closes cleanly to "sil"
    const briefPause = analyzer.analyzeSamples(quiet, null, sampleRate, 40);
    expect(briefPause.voiced).toBe(true);
    const longPause = analyzer.analyzeSamples(quiet, null, sampleRate, 110);
    expect(longPause.voiced).toBe(false);
    expect(longPause.viseme).toBe("sil");

    // 7. Reset snaps back to silent frame
    expect(analyzer.reset()).toEqual(SILENT_LIPSYNC_FRAME);
  });

  it("works cleanly with stubbed AnalyserNode lacking getFloatFrequencyData", () => {
    const analyzer = new AudioVisemeAnalyzer();
    const stubAnalyser = {
      fftSize: 64,
      getFloatTimeDomainData(buf: Float32Array) {
        buf.fill(0.18);
      },
    } as unknown as AnalyserNode;

    const frame = analyzer.sampleFromAnalyser(stubAnalyser, 24000, 50);
    expect(frame.voiced).toBe(true);
    expect(frame.rms).toBeCloseTo(0.18, 2);
    expect(frame.viseme).not.toBe("sil");
  });
});
