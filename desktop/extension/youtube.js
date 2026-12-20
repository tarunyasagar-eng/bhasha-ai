// YouTube: the search results for the request are open; open the first real result (not an ad) and make sure it
// plays (Chrome may hold back autoplay on a page the user hasn't clicked yet).
if (!window.__bhashaYoutube) {
  window.__bhashaYoutube = true;
  const B = window.__bhasha;

  async function resultsStage(task) {
    const link = await B.waitFor(() => [...document.querySelectorAll('a[href^="/watch"]')].find(a => {
      const box = a.closest('ytd-video-renderer, ytd-radio-renderer, yt-lockup-view-model, ytd-rich-item-renderer') || a;
      return B.visible(a) && !/sponsored|^ad\b/i.test(box.innerText || '');
    }), 15000);
    if (!link) return B.finish('needs_user', 'no_match', task.query);
    const box = link.closest('ytd-video-renderer, ytd-radio-renderer, yt-lockup-view-model') || link;
    const title = (box.querySelector('#video-title')?.getAttribute('title') || box.innerText || '').split('\n').find(s => s.trim().length > 3) || '';
    B.report('opening', title.trim().slice(0, 80));
    B.nextStage('watch');
    location.href = link.href;
  }

  async function watchStage(task) {
    const video = await B.waitFor(() => document.querySelector('video.html5-main-video') || document.querySelector('video'), 15000);
    if (!video) return B.finish('needs_user', 'no_match', task.query);
    await B.waitFor(() => !video.paused, 4000, 250);
    if (video.paused) {
      document.querySelector('.ytp-large-play-button, .ytp-play-button')?.click();
      await B.waitFor(() => !video.paused, 2000, 250);
    }
    if (video.paused) { try { await video.play(); } catch {} }
    const title = (document.title || '').replace(/^\(\d+\)\s*/, '').replace(/ - YouTube$/, '');
    if (video.paused) {
      B.banner('press play: Chrome did not let the video start by itself.');
      return B.finish('needs_user', 'press_play', title.slice(0, 80));
    }
    return B.finish('done', 'playing', title.slice(0, 80));
  }

  chrome.runtime.onMessage.addListener(msg => {
    if (msg?.bhasha !== 'run' || msg.stage === 'agent') return;
    B.setCtx({ id: msg.id, task: msg.task });
    const run = { results: resultsStage, watch: watchStage }[msg.stage];
    (run ? run(msg.task) : B.finish('failed', 'unknown_stage', msg.stage))
      .catch(e => B.finish('failed', 'script_error', String(e).slice(0, 200)));
  });
}
