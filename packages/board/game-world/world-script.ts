import { GA_KERNEL_JS_SOURCE } from "./kernel-source";
import { GA_RENDERERS_JS_SOURCE } from "./renderers-source";

/** The browser runs no script that stands inside a document of the app, so the frame of a world loads this file. */
export const WORLD_SCRIPT_URL = "/play/world.js";
/** The data block in the frame that says which world to build. */
export const WORLD_DATA_ID = "ga-world";

/** What the file holds. The build writes it, and the development server answers with it. */
export function worldScript(): string {
  return [
    GA_KERNEL_JS_SOURCE,
    GA_RENDERERS_JS_SOURCE,
    `window.__GA_BOOTSTRAP__(JSON.parse(document.getElementById("${WORLD_DATA_ID}").textContent));`,
  ].join("\n;\n");
}
