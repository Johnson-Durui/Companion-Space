# Third-Party Notices

Companion Space source code is licensed under Apache License 2.0. The code and
character assets listed below retain their upstream notices and remain governed
by their respective license terms. Keep this notice with redistributed copies.

## The Other End of Light

- The 86-second film and its covers use original artwork created with OpenAI image generation, including adaptations of existing Companion Space character art. The closing photo wall uses 19 original tutor illustrations. See the [character notices](avatars/LICENSES.md) and [film credits](../docs/film/index.html#credits). The Chinese and English covers are at `docs/film/light-zh.webp` and `docs/film/light-en.webp`.
- The original score uses [Salamander Grand Piano v3](https://github.com/sfzinstruments/SalamanderGrandPiano/tree/3382bf9496bba2486f5ab0de55a264d1dfc38404) samples by Alexander Holm, remapped by kinwie, under [CC BY 3.0](https://creativecommons.org/licenses/by/3.0/). Companion Space resampled selected notes, adjusted pitch and dynamics, and mixed them with equalization, stereo placement, convolution reverb, and dynamic processing.
- Cello and violin samples come from [VSCO 2 Community Edition](https://github.com/sgossner/VSCO-2-CE) by Versilian Studios under [CC0](https://creativecommons.org/publicdomain/zero/1.0/). The film's sound effects were synthesized for the production.

## A Physics Lesson in a Cup of Tea (2026-12-12)

- OpenAI image generation produced the lesson illustrations and three film images featuring Ji Mingge, amber tea and refracted light on a celadon surface. The portrait reinterprets the project’s existing artwork of Ji Mingge. A sunlit classroom, a glass cup, a brass gauge, a pendulum, water, a satellite, an hourglass and a notebook appear across the set.
- The web illustrations are in `apps/web/public/atelier/` and `docs/demo/assets/slides/`. The sample course uses labeled versions in `content/sample-course/flagship-showcase/slides/`. The editable PowerPoint is `docs/demo/assets/lesson.pptx`. The two promotional covers are `docs/images/hero-demo.webp` and `docs/film/cover-en.webp`.
- The film includes recordings of the interactive lesson, original music, existing tutor art, and footage credited in [the original film player](../docs/film/one-cup.html#credits). The player lists the source links and credits for NASA, Pexels, Mixkit and the VSCO 2 Community Edition samples. Keep those credits and the [character notices](avatars/LICENSES.md) with the media. The repository's code license does not replace the separate media terms.
- The original score *Refraction* uses piano notes from [Salamander Grand Piano v3](https://github.com/sfzinstruments/SalamanderGrandPiano/tree/3382bf9496bba2486f5ab0de55a264d1dfc38404) by Alexander Holm, remapped by kinwie, under [CC BY 3.0](https://creativecommons.org/licenses/by/3.0/). Companion Space trimmed, retuned, equalized and mixed selected samples with reverb in an original arrangement for the film. The piano samples retain their license. Bowed strings use Versilian Studios' VSCO 2 Community Edition samples (CC0).

## Original observatory room background

- Desktop file: `assets/avatars/backgrounds/observatory.webp`, created for Companion Space on 2026-11-11 using OpenAI image generation.
- Mobile file: `assets/avatars/backgrounds/observatory-mobile.webp`, created on 2026-11-12 using OpenAI image generation from a text prompt. SHA-256: `7a8448596b2637c0617be20a710be56ded926603d3f6601cec1130ed9367dc74`.
- No Eciyuan images or character assets were supplied as generation inputs. Eciyuan reports were used only to study interaction patterns.
- Both original environment images are distributed under Apache-2.0. Character-model terms below remain separate.

## Qwen3-TTS

- Optional runtime model: `Qwen/Qwen3-TTS-12Hz-0.6B-CustomVoice` (and optional zero-shot `Qwen/Qwen3-TTS-12Hz-0.6B-Base`)
- Pinned revision: `85e237c12c027371202489a0ec509ded67b5e4b5`
- Upstream: [QwenLM/Qwen3-TTS](https://github.com/QwenLM/Qwen3-TTS)
- License: Apache License 2.0.
- Distribution: model weights are downloaded on first use and are not bundled
  with Companion Space release archives.

## Local Offline Neural TTS (`sherpa-onnx` ZipVoice & Kokoro)

- Optional runtime models (downloaded locally to the user's cache directory, never bundled with release archives):
  - **ZipVoice Distill INT8 (`sherpa-onnx-zipvoice-distill-int8-zh-en-emilia`)**: Upstream [k2-fsa/ZipVoice](https://github.com/k2-fsa/ZipVoice) & [k2-fsa/sherpa-onnx](https://github.com/k2-fsa/sherpa-onnx), Apache License 2.0. Used for runtime zero-shot inference conditioning only, with a voice sample; no sample is used for training or fine-tuning.
  - **Vocos 24 kHz ONNX Vocoder (`vocos_24khz.onnx`)**: Upstream [charactr/vocos-mel-24khz](https://huggingface.co/charactr/vocos-mel-24khz), MIT License.
  - **Kokoro v1.1-zh INT8 (`kokoro-int8-multi-lang-v1_1`)**: Upstream [hexgrad/Kokoro-82M-v1.1-zh](https://huggingface.co/hexgrad/Kokoro-82M-v1.1-zh), Apache License 2.0.

## edge-tts

- Dependency, installed from PyPI and not changed: `edge-tts` 7.3.1, [rany2/edge-tts](https://github.com/rany2/edge-tts), GNU Lesser General Public License v3. The portable download holds the package as published.
- It speaks with the voices of Microsoft Edge: the sentences that a tutor says are sent to Microsoft. The app asks before the first of them.

## Spoken lines of the robotics lesson

- `docs/demo/assets/audio/*.mp3` (98 files, added on 2026-12-04) are synthetic speech. Which voice made them was not written down, so no license is claimed for them here.

## Browser voice activity detection

- Bundled dependency: `@ricky0123/vad-web` 0.0.31, including its AudioWorklet and Silero V5 ONNX model.
- Upstream: [ricky0123/vad](https://github.com/ricky0123/vad)
- License: ISC.
- Runtime dependency: `onnxruntime-web` 1.31.1, MIT License.
- The model, AudioWorklet, and WASM runtime are copied from the pinned packages into the built application so voice detection never loads code or model data from a CDN.

## py-fsrs

- Bundled dependency: `fsrs` 6.3.2
- Upstream project: [open-spaced-repetition/py-fsrs](https://github.com/open-spaced-repetition/py-fsrs)
- Copyright (c) 2022 Open Spaced Repetition
- License: MIT

```text
Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
```

## DeepTutor Mermaid loading pattern

- Adapted file: `legacy/web-next/components/lesson/lesson-board.tsx`
- Upstream project: [HKUDS/DeepTutor](https://github.com/HKUDS/DeepTutor)
- Upstream source: `web/components/Mermaid.tsx`, commit `740ec413`
- Copyright: 2025 Data Intelligence Lab, The University of Hong Kong
- License: Apache License 2.0; the full license text is included in the root
  `LICENSE` file.
- Modifications: removed upstream UI, theme, i18n, and Tailwind coupling; kept
  local dynamic loading; added strict Mermaid isolation, deterministic text
  fallback, and Companion Space board-action handling.

## Mermaid

- Bundled dependency: `mermaid`
- Upstream project: [mermaid-js/mermaid](https://github.com/mermaid-js/mermaid)
- Copyright (c) 2014 - 2022 Knut Sveidqvist
- License: MIT

```text
Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
```

## Original Twelve Anime Tutor Anchor Portraits & OpenAI Expression Stills (2026-11-19 – 2026-11-26)

- Bundled files (`1080×1920` 9:16 vertical WebP anchors under `assets/avatars/portraits/*.webp` and OpenAI-generated expression stills for tutors 01–06 under `assets/avatars/packs/tutor-*/stills/*.webp`):
  - Tutors 01–06: `xuechuan.webp` (雪川), `shenyan.webp` (沈砚), `lanyue.webp` (岚玥), `chutang.webp` (初棠), `qingheng.webp` (青衡), `lanyin.webp` (澜音) plus 42 expression stills.
  - Tutors 07–12: `lingyao.webp` (凌曜), `xiaxingye.webp` (夏星野), `guqingyan.webp` (顾清晏), `tangling.webp` (唐零), `lumian.webp` (鹿眠), `sufeiyu.webp` (苏绯羽).
- Author: Companion Space project owner.
- Provenance: **AI-generated** original artwork created specifically for Companion Space using **OpenAI Images 2.6** (do not represent as human-painted). None of the images copy a third-party franchise, celebrity, or mascot.
- License: OpenAI's terms assign output rights to the creator; the project owner distributes these anchor portrait and OpenAI expression still images under Apache License 2.0.
- Runtime boundary: these are 9:16 2D anime anchor portraits and expression stills (Tier 0) and base frames for `.tutorpack` loop packs (Tier 1) and optional local GPU sidecar drivers (Tier 2); they do not include Cubism Live2D runtimes.

## Eleven Anime Tutor 720p Flow HD Video Loop Packs & Viseme Atlases (Google Flow Omni 1.2 Flash, 2026-12-04 – 2026-12-10)

- Files (`assets/avatars/packs/tutor-{xuechuan,shenyan,lanyue,chutang,qingheng,lanyin,lingyao,xiaxingye,luzhixing,yuwanci,jimingge}/clips/*.mp4`, `mouth_atlas.webp`, plus compact 432×768 preview loops and atlases bundled inside `docs/demo/assets/tutors/` for the interactive demo):
  - 297 silent H.264 `.mp4` closed-mouth motion clips (`720×1280`, 24 fps, `yuv420p`, `mouth_mode: "closed_base"`) and 11 art-matched 720p `mouth_atlas.webp` viseme strips.
- Provenance: **AI-generated** from the eleven original Companion Space anchor portraits (OpenAI Images 2.6 for tutors 01–08; Gemini Nano Banana 3 for all three Flagship V2 tutors: `tutor-luzhixing`, `tutor-yuwanci`, and `tutor-jimingge`) using **Google Flow Omni 1.2 Flash** (720p Frames Loop & viseme calibration clips).
- License & Restrictions: **NOT Apache-2.0**. Governed by **Google AI Terms**; marked `allow_redistribution: false` (disclose AI-generated; D19-free) in pack manifests and [Avatar asset licenses](avatars/LICENSES.md). Excluded automatically when building Apache-2.0 static-portrait portable releases with `scripts/build-portable.ps1 -ExcludeVideoClips`.

## Media made with MiniMax H3 (taken out in 2.0)

- Until 1.0.0 this repository held 108 motion clips and 4 mouth pictures of 顾清晏, 唐零, 鹿眠 and 苏绯羽, and 12 voice samples, all made with **MiniMax H3-Base**. Section V.4 of the [MiniMax H3 Community License](https://huggingface.co/MiniMaxAI/MiniMax-H3/blob/main/LICENSE) does not let such results be used, passed on or displayed in the European Union, the United Kingdom, South Korea and the United States, so a public repository is no place for them.
- The four tutors move from their portraits now. The code still finds such files when somebody has made their own and put them at the same paths or under `<data_dir>/avatar_packs/<tutor-id>/`; git ignores them there.
- Section V.3 of the same license forbids using the results to train or improve another model. That holds for whoever keeps copies from an earlier version.

## Gemini Nano Banana 3 Expression Stills & Flagship V2 Tutor Artwork (2026-12-09)

- Files:
  - Clean single-step expression stills (`1080×1920` WebP, registered to anchor ≤ 9 px) replacing all MiniMax H3 video-frame stills for tutors 07–12: `assets/avatars/packs/tutor-{lingyao,xiaxingye,guqingyan,tangling,lumian,sufeiyu}/stills/*.webp` (42 files; 7/7 each).
  - Three Flagship V2 original anime tutors (`tutor-luzhixing` 陆知行, `tutor-yuwanci` 虞晚瓷, `tutor-jimingge` 纪明歌): anchor portraits (`assets/avatars/portraits/*.webp`, `packs/tutor-*/anchor.webp`), complete expression stills (`stills/*.webp`, 21 files; 7/7 each), and Apache-2.0 2.5D layered depth rigs (`rig25d/`).
- Provenance: **AI-generated** original artwork created for Companion Space using **Gemini Nano Banana 3** (and separated into 2.5D layers via `tools/puppet/rig25d_general.py`; zero MiniMax-derived frames).
- License: Distributed under Apache License 2.0 (`allow_redistribution: true`; disclose AI-generated).

## Four Original Layered Puppets & Experimental 2.5D Rig (Apache-2.0)

- Files:
  - Layered puppet packs (`assets/avatars/packs/tutor-{panda,rabbit,hero,robot}/`): original 13-layer puppet assets (`puppet.json`, layers, and 7 expression stills per tutor; each pack < 0.65 MB; originality checklists in `tools/puppet/originality-checklists.md`).
  - Experimental 2.5D rig (`assets/avatars/packs/tutor-xuechuan/rig25d/`): layered parts derived from the Apache-2.0 `tutor-xuechuan` anchor portrait.
- License: Distributed under Apache License 2.0 (`allow_redistribution: true`).

## Fonts

The bundled variable fonts below are distributed as font assets under SIL Open Font License 1.1. Full license texts are shipped under `assets/fonts/LICENSES/`.

- **Geist** (`Geist Variable`)
  - Version: `5.3.0` (source package: `@fontsource-variable/geist@5.3.0`)
  - Copyright: Copyright 2024 The Geist Project Authors (https://github.com/vercel/geist-font)
  - License: SIL Open Font License 1.1 ([assets/fonts/LICENSES/geist-OFL-1.1.txt](fonts/LICENSES/geist-OFL-1.1.txt))
- **Noto Sans SC** (`Noto Sans SC Variable`)
  - Version: `5.3.1` (source package: `@fontsource-variable/noto-sans-sc@5.3.1`)
  - Copyright: Google Inc.
  - License: SIL Open Font License 1.1 ([assets/fonts/LICENSES/noto-sans-sc-OFL-1.1.txt](fonts/LICENSES/noto-sans-sc-OFL-1.1.txt))

- **Noto Serif SC**, weight 600, cut down to the characters of the three recorded lessons (`docs/lesson/serif.woff2`)
  - Version: 2.02
  - Copyright: © 2017-2023 Adobe (http://www.adobe.com/). Noto is a trademark of Google Inc.
  - License: SIL Open Font License 1.1 ([assets/fonts/LICENSES/noto-serif-sc-OFL-1.1.txt](fonts/LICENSES/noto-serif-sc-OFL-1.1.txt))

## The three sample pages

- `content/pages/` (a page on refraction, one on conditional probability, one on an old Chinese story) and the pictures of them under `docs/lessons/` were written and set for this project and are given away under [CC0 1.0](https://creativecommons.org/publicdomain/zero/1.0/). The story 刻舟求剑 itself is from the third century BC.

## Distribution Rules

- See [Avatar asset licenses](avatars/LICENSES.md) for all retained assets.
- Retired 3D VRM models (`assets-archive/retired-vrm/`) and retired v0.x/v1 portraits (`assets-archive/retired-portraits/`) are excluded from product distributions.
- Exclude [archived assets](../assets-archive/README.md) from product distributions.
