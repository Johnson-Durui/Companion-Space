// Keep the charts readable on narrow screens. The browser owns fullscreen captions.
function attachFilmCaptions(video, strip) {
  const track = video.textTracks[0];
  const narrow = matchMedia('(max-width: 760px)');
  let enabled = false;
  function displayCue() {
    const visible = video.currentTime > 0 && !video.ended && track.mode === 'hidden';
    strip.hidden = !visible;
    strip.textContent = visible ? Array.from(track.activeCues || [], cue => cue.text).join(' ') : '';
  }
  function sync() {
    const fullscreen = document.fullscreenElement || video.webkitDisplayingFullscreen || document.pictureInPictureElement === video;
    track.mode = !enabled ? 'disabled' : narrow.matches && !fullscreen ? 'hidden' : 'showing';
    displayCue();
  }
  narrow.addEventListener('change', sync);
  document.addEventListener('fullscreenchange', sync);
  for (const event of ['webkitbeginfullscreen', 'webkitendfullscreen', 'enterpictureinpicture', 'leavepictureinpicture']) {
    video.addEventListener(event, sync);
  }
  for (const event of ['playing', 'seeked', 'ended']) video.addEventListener(event, displayCue);
  video.textTracks.addEventListener('change', displayCue);
  track.addEventListener('cuechange', displayCue);
  return on => { enabled = on; sync(); };
}
