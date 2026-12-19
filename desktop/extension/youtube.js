// YouTube: the search results for the request are open; play the first real result (not an ad).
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
    await B.finish('done', 'playing', title.trim().slice(0, 80));
    location.href = link.href;
  }

  chrome.runtime.onMessage.addListener(msg => {
    if (msg?.bhasha !== 'run') return;
    B.setCtx({ id: msg.id, task: msg.task });
    (msg.stage === 'results' ? resultsStage(msg.task) : B.finish('failed', 'unknown_stage', msg.stage))
      .catch(e => B.finish('failed', 'script_error', String(e).slice(0, 200)));
  });
}
