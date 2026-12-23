# Licences of pictures, clips, voices and fonts

The code is Apache-2.0. Pictures, clips, voices, fonts and pages have their own terms, and the code licence does not
cover them. Three lists say what each file is:

- [assets/avatars/LICENSES.md](../assets/avatars/LICENSES.md): one row for every picture and clip of the tutors, with the
  generator that made it and whether it may be passed on. A test compares the table with the files.
- [assets/THIRD_PARTY_NOTICES.md](../assets/THIRD_PARTY_NOTICES.md): fonts, music, libraries, models, sample pages.
- [NOTICE](../NOTICE): the short version that travels with every copy.

## What comes with the app

- **Portraits, expressions and puppets** of the 19 tutors are original AI-generated pictures under Apache-2.0.
- **297 motion clips** of eleven tutors were made with Google Flow. The table marks them `allow_redistribution: false`:
  they lie in the repository, and no download carries them. Without them the tutors move straight from their portraits.
- **Nothing made with MiniMax H3** is here any more. Its licence does not let the results be shown or passed on in the EU,
  the United Kingdom, South Korea and the United States.
- **Three voice samples** (纪明歌, 陆知行, 虞晚瓷) were spoken by voices of Microsoft Edge, for the optional voice cloning on
  your own graphics card. They are marked `allow_redistribution: false` too and are not in the downloads.

## When you add your own tutor

A `.tutorpack` names its author, its terms, and whether it may be passed on (`license` in its `manifest.json`). What you
import stays in your data folder. Please do not import pictures or voices of real people who have not agreed.

## When you send a change

- Say for every new file where it comes from and add its row to the table, or the tests fail.
- No Live2D, Mixamo or VRMA files, no voices of real people, no pages of textbooks under copyright.
- Fonts under OFL 1.1 are welcome, with their licence text in `assets/fonts/LICENSES/`.
