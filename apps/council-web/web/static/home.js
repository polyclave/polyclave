// Home: write a brief and convene the council; the list of decision records.
'use strict';

document.addEventListener('DOMContentLoaded', async () => {
  const params = new URLSearchParams(location.search);
  const followUpOf = params.get('followup');
  const text = document.getElementById('brief-text');
  if (followUpOf) {
    document.getElementById('follow-note').hidden = false;
    text.placeholder = 'Your follow-up question for the council';
  }
  text.focus();

  document.getElementById('brief-form').addEventListener('submit', (e) => {
    e.preventDefault();
    const brief = text.value.trim();
    if (!brief) return;
    sessionStorage.setItem('pc-brief', JSON.stringify({ brief, followUpOf }));
    location.href = '/run';
  });

  const box = document.getElementById('runs');
  let runs = [];
  const draw = (filter = '') => {
    const f = filter.trim().toLowerCase();
    const shown = runs.filter((r) => !f || (r.verdict || '').toLowerCase().includes(f) || (r.brief || '').toLowerCase().includes(f));
    box.replaceChildren();
    if (!shown.length) {
      box.append(PC.el('div', { class: 'empty', text: runs.length ? 'No record matches that search.' : 'No decision records yet. Write a brief above to convene the council.' }));
      return;
    }
    for (const r of shown) {
      const leans = PC.el('span', { class: 'leans', 'aria-label': `${r.leans.filter((l) => l === 'agree').length} of ${r.seats} seats agree` });
      const n = Math.max(r.seats, r.leans.length);
      for (let i = 0; i < n; i++) leans.append(PC.el('span', { class: r.leans[i] ? 'lean-' + r.leans[i] : '' }));
      box.append(PC.el('a', { class: 'run-row', href: '/records/' + r.id },
        PC.el('span', { class: 'txt' },
          PC.el('span', { class: 'verdict', text: r.verdict || (r.status === 'complete' ? 'Record without a verdict' : `Council run, ${r.status}`) }),
          PC.el('span', { class: 'brief', text: r.brief || '' })),
        leans,
        PC.el('span', { class: 'meta' }, PC.when(r.created_at), PC.el('br'), `${PC.money(r.cost_usd)} · ${PC.secs(r.duration_ms)}`)));
    }
  };
  try {
    runs = (await PC.api('/api/runs?limit=60')).runs;
    draw();
  } catch (e) {
    box.replaceChildren(PC.el('div', { class: 'err', text: 'Could not load the records: ' + e.message }));
  }
  document.getElementById('search').addEventListener('input', (e) => draw(e.target.value));
});
