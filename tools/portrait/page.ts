import { compilePortrait, parsePortrait } from "../../packages/avatar-engine/src/portrait-landmarks";
import { PortraitRenderer, restPose } from "../../packages/avatar-engine/src/portrait-renderer";
import type { PortraitPose, PortraitView } from "../../packages/avatar-engine/src/portrait-renderer";

async function picture(url: string) {
  const image = new Image();
  image.src = url;
  await image.decode();
  return image;
}

let renderer: PortraitRenderer | null = null;
let shown = "";
let expression = "";
let geometry: ReturnType<typeof compilePortrait>;

async function load(tutor: string) {
  const pack = `/assets/avatars/packs/tutor-${tutor}`;
  const landmarks = parsePortrait(await (await fetch(`${pack}/portrait.json?${Date.now()}`)).json());
  geometry = compilePortrait(landmarks);
  const anchor = await picture(`${pack}/anchor.webp`);
  renderer?.dispose();
  renderer = await PortraitRenderer.create(geometry, landmarks.canvas, anchor);
  if (!renderer) throw new Error("WebGL2 is not available");
  shown = tutor;
  expression = "";
}

async function shot(tutor: string, pose: Partial<PortraitPose>, view: PortraitView, width: number, height: number, still = "") {
  if (shown !== tutor) await load(tutor);
  if (expression !== still) {
    renderer!.setStill(still ? await picture(`/assets/avatars/packs/tutor-${tutor}/stills/${still}.webp`) : null, geometry.stills.get(still) ?? null);
    expression = still;
  }
  const { canvas } = renderer!;
  canvas.width = width;
  canvas.height = height;
  const rest = restPose();
  renderer!.draw({ ...rest, still: still ? 1 : 0, ...pose }, view);
  return canvas.toDataURL("image/png");
}

Object.assign(window, {
  lab: { load, shot, info: () => {
    const gl = document.createElement("canvas").getContext("webgl2")!;
    const extension = gl.getExtension("WEBGL_debug_renderer_info");
    return extension ? gl.getParameter(extension.UNMASKED_RENDERER_WEBGL) : "unknown";
  } },
});
