// Small, single-stroke symbols shared by the lesson controls.
const paths = {
  book: "M12 6C8 3 5 3 2 4v15c4-1 7-1 10 1 3-2 6-2 10-1V4c-3-1-6-1-10 2v14",
  board: "M3 3v18h18M3 12c4 0 4-7 7-7s3 12 6 12 3-5 5-5",
  game: "M8 7h8c3 0 4 2 5 6l1 5a2.4 2.4 0 0 1-4 2l-3-3H9l-3 3a2.4 2.4 0 0 1-4-2l1-5c1-4 2-6 5-6zM6 12h4m-2-2v4m7-1h.1m2.4-2.2h.1M12 7V3",
  quiz: "M4 13 13 3l7 6-9 11-7-7zM2 16l9 7 10-11M10 11l1.8 1.6L15 9",
  people: "M15 21v-1a6 6 0 0 0-12 0v1M13 7a4 4 0 1 1-8 0 4 4 0 0 1 8 0Zm3-3c5 1 5 6 0 7m1 4q5 0 5 6",
  recap: "M5 20V4h14v16H5ZM9 9h6m-6 4h6m-6 4h3",
  film: "M21 12a9 9 0 1 1-18 0 9 9 0 0 1 18 0ZM10 8.5l5.5 3.5-5.5 3.5z",
  forward:"M5 12h14m-6-6 6 6-6 6", back:"M19 12H5m6 6-6-6 6-6",
  left:"m15 5-7 7 7 7",right:"m9 5 7 7-7 7",
  play:"M6.5 3.5v17l14-8.5z",pause:"M6 4h4v16H6zM15 4h4v16h-4z",
  volume:"M3 9h4l5-5v16l-5-5H3V9zM16 8a6 6 0 0 1 0 8m3-11a10 10 0 0 1 0 14",
  muted:"M3 9h4l5-5v16l-5-5H3V9zM16 9l6 6m0-6-6 6",
  focus:"M3 9V4h5M16 4h5v5m0 6v5h-5m-8 0H3v-5",shrink:"M8 4v5H3m13-5v5h5m0 6h-5v5M8 20v-5H3",
  again:"M4 5v6h6M4 10a8 8 0 1 1 1.5 7",
  link:"M6 18 18 6M8 6h10v10",
  down:"m5 9 7 7 7-7",
  download:"M12 3v12m-5-5 5 5 5-5M4 15v5h16v-5",
  talk:"M4 4h16v12H9l-5 4V4zm5 6v1m3-3v5m3-4v2",
  panel:"M3 4h18v16H3zM15 4v16",
  check:"m4 12 5 5L20 6",
  cup:"M3 9h14v5a6 6 0 0 1-6 6H9a6 6 0 0 1-6-6zm14 1h2a3 3 0 0 1 0 6h-2M6 3v2m4-2v2m4-2v2",
  bot:"M4 7h16v13H4zM12 3v4M9 12v1m6-1v1M1 12v3m22-3v3M10 17h4",
};
export function icon(name, size = 18) {
  const solid = name === "play" || name === "pause";
  return `<svg aria-hidden="true" width="${size}" height="${size}" viewBox="0 0 24 24" fill="${solid ? "currentColor" : "none"}" stroke="currentColor" stroke-width="1.65" stroke-linecap="round" stroke-linejoin="round"><path d="${paths[name]}"/></svg>`;
}
