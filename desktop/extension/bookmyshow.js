// BookMyShow: find the movie among those showing in the city, open its page, press "Book tickets" (not a payment
// step) and hand over at the language / format / show / seat choices, which are the user's.
if (!window.__bhashaBms) {
  window.__bhashaBms = true;
  const B = window.__bhasha;

  async function listStage(task) {
    const cards = await B.waitFor(() => { const l = [...document.querySelectorAll('a[href*="/movies/"]')].filter(B.visible); return l.length > 2 && l; }, 15000);
    if (!cards) return B.finish('needs_user', 'no_match', task.movie);
    const title = a => (a.innerText || '').split('\n')[0].trim();
    const pick = B.best(task.movie, cards, title, 50);
    if (!pick) { B.banner(`"${task.movie}" isn't in this city's list. Here are the movies showing now.`); return B.finish('needs_user', 'no_match', task.movie); }
    B.report('movie', title(pick));
    B.nextStage('movie');
    location.href = pick.href;
  }

  async function movieStage(task) {
    const book = await B.waitFor(() => B.byText(/^book tickets$/i, 20), 15000);
    if (!book) {
      B.banner('bookings are not open for this movie yet.');
      return B.finish('needs_user', 'no_match', 'bookings not open');
    }
    B.safeClick(book);
    const dialog = await B.waitFor(() => B.byText(/select language and format/i, 40), 6000);
    const target = dialog ? (B.up(dialog, n => /2D|3D|IMAX|4DX/.test(n.innerText || ''), 6) || dialog) : book;
    B.handOver(target, 'BHASHA AI: choose the language and format, then the show and seats. Booking is yours.');
    return B.finish('ready', 'movie_open', { movie: document.querySelector('h1')?.innerText || task.movie });
  }

  chrome.runtime.onMessage.addListener(msg => {
    if (msg?.bhasha !== 'run' || msg.stage === 'agent') return;
    B.setCtx({ id: msg.id, task: msg.task });
    const run = { list: listStage, movie: movieStage }[msg.stage];
    (run ? run(msg.task) : B.finish('failed', 'unknown_stage', msg.stage))
      .catch(e => B.finish('failed', 'script_error', String(e).slice(0, 200)));
  });
}
