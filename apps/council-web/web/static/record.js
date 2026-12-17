// One decision record: the verdict, the steps, who backs which claim, every seat's answer,
// and where the brief went.
'use strict';

document.addEventListener('DOMContentLoaded', async () => {
  const $ = (id) => document.getElementById(id);
  const id = location.pathname.split('/').pop();
  $('print').addEventListener('click', () => window.print());
  $('follow').href = '/new?followup=' + encodeURIComponent(id);
  let rec;
  try { rec = await PC.api('/api/runs/' + encodeURIComponent(id)); } catch (e) {
    $('verdict').textContent = 'Record not found';
    $('brief').textContent = e.message;
    return;
  }
  const st = (rec.clerk && rec.clerk.structure) || null;
  const briefs = rec.brief.filter((m) => m.role === 'user').map((m) => m.content);
  const agree = st ? st.seats.filter((x) => x.lean === 'agree').length : 0;
  const date = new Date(rec.created_at).toLocaleDateString('en-US', { month: 'short', day: 'numeric', year: 'numeric' }).toUpperCase();
  $('eyebrow').textContent = st ? `DECISION · ${date} · ${agree} OF ${rec.seats.length} SEATS AGREE` : `DECISION RECORD · ${date}`;
  $('verdict').textContent = st ? st.verdict : (rec.clerk && rec.clerk.ok ? 'The council\'s summary' : `Council run, ${rec.status}`);
  document.title = ($('verdict').textContent || 'Decision record') + ' · Polyclave';
  $('brief').textContent = 'Brief: ' + briefs[briefs.length - 1] + (briefs.length > 1 ? ` (follow-up; ${briefs.length - 1} earlier)` : '');

  if (st && st.steps.length) {
    $('steps-sec').hidden = false;
    st.steps.forEach((s, i) => $('steps').append(PC.el('li', {},
      PC.el('span', { class: 'n', text: String(i + 1) }),
      PC.el('div', {}, PC.el('div', { class: 'title', text: s.title }), s.risk ? PC.el('div', { class: 'risk', text: 'Main risk: ' + s.risk }) : null))));
  }
  if (st && st.claims.length) {
    $('map-sec').hidden = false;
    const roles = rec.seats.map((s) => s.role);
    const short = (r) => { const w = r.split(' ')[0]; return w.length > 6 ? w.slice(0, 4) + '.' : w; };
    const head = PC.el('tr', {}, PC.el('th', { text: 'Claim' }), roles.map((r) => PC.el('th', { title: r, text: short(r) })));
    const mark = { agree: '●', disagree: '○', silent: '–' };
    const label = { agree: 'agrees', disagree: 'disagrees', silent: 'silent' };
    $('map').append(PC.el('thead', {}, head), PC.el('tbody', {}, st.claims.map((c) => PC.el('tr', {},
      PC.el('td', { text: c.text }),
      roles.map((r) => PC.el('td', { class: 'm-' + (c.marks[r] || 'silent'), title: `${r} ${label[c.marks[r] || 'silent']}`, text: mark[c.marks[r] || 'silent'] }))))));
  }
  $('summary').innerHTML = rec.clerk && rec.clerk.ok ? PC.md(rec.clerk.text) : '<p>No summary: ' + PC.esc((rec.clerk || {}).error || 'the clerk did not answer') + '</p>';

  const stance = Object.fromEntries((st ? st.seats : []).map((x) => [x.role, x]));
  for (const s of rec.seats) {
    const x = stance[s.role];
    const det = PC.el('details', {},
      PC.el('summary', {},
        PC.el('span', { class: 'dot' }),
        PC.el('span', { class: 'role', text: s.role }),
        x ? PC.el('span', { class: 'stance ' + x.lean, text: x.stance }) : null,
        PC.el('span', { class: 'point', text: x ? x.point : (s.ok ? '' : 'No answer: ' + s.error) }),
        PC.el('span', { class: 'meta', text: `${s.model} · ${s.seconds} s · ${PC.money(s.cost_usd)}` })),
      PC.el('div', { class: 'md' }));
    det.querySelector('.dot').style.background = s.color || '#8B9BB4';
    det.querySelector('.dot').classList.add('big');
    det.querySelector('.md').innerHTML = s.ok ? PC.md(s.text) : `<p>No answer: ${PC.esc(s.error)}</p>`;
    $('seats').append(det);
  }

  const by = (rec.user || '').replace(/^web:/, '') || 'the workspace';
  $('facts').append(
    PC.el('dt', { text: 'Folder' }), PC.el('dd', { id: 'folder-dd', text: rec.folder_id ? (rec.rules ? rec.rules.path : 'a folder') : 'Unfiled' }),
    PC.el('dt', { text: 'Council' }), PC.el('dd', { text: rec.rules && rec.rules.limited ? `${rec.seats.length} seats, ${rec.rules.zero_retention ? 'zero-retention only' : 'limited by the folder'}` : `General, ${rec.seats.length} seats` }),
    ...(rec.tags && rec.tags.length ? [PC.el('dt', { text: 'Tags' }), PC.el('dd', { class: 'chips' }, rec.tags.map((t) => PC.el('a', { class: 'chip', href: '/?tag=' + encodeURIComponent(t), text: t })))] : []),
    PC.el('dt', { text: 'Cost' }), PC.el('dd', { class: 'mono', text: PC.money(rec.cost_usd) }),
    PC.el('dt', { text: 'Time' }), PC.el('dd', { class: 'mono', text: PC.secs(rec.duration_ms) }),
    PC.el('dt', { text: 'Seats' }), PC.el('dd', { class: 'mono', text: `${rec.seats.filter((s) => s.ok).length} of ${rec.seats.length} answered` }),
    PC.el('dt', { text: 'By' }), PC.el('dd', { text: by }),
    PC.el('dt', { text: 'Record' }), PC.el('dd', { class: 'mono', text: rec.id.slice(0, 8) }));
  for (const s of rec.seats) {
    $('keeps').append(PC.el('div', {}, PC.el('span', { text: s.role }), PC.el('span', { class: 'mono ' + PC.keepsClass(s.keeps), text: s.keeps || 'unknown' })));
  }
  if (st && st.open_questions.length) {
    $('questions').hidden = false;
    for (const q of st.open_questions) $('questions-list').append(PC.el('p', { text: q }));
  }

  // filing: move or tag this record, archive or restore it
  try {
    const lib = await PC.lib.load();
    if (rec.folder_id && lib.byId.has(rec.folder_id)) $('folder-dd').replaceChildren(PC.el('a', { href: '/?folder=' + rec.folder_id, text: lib.path(rec.folder_id) }));
    const where = rec.folder_id ? lib.byId.get(rec.folder_id) : null;
    const locked = where && where.rules.confidential && !where.can_file;
    if (!locked) {
      $('move').hidden = false;
      $('move').addEventListener('click', async () => { if (await PC.lib.move(lib, [rec.id], rec.folder_id)) location.reload(); });
      $('archive').hidden = false;
      $('archive').textContent = rec.archived ? 'Restore from the archive' : 'Archive';
      $('archive').addEventListener('click', async () => {
        try { await PC.send('PATCH', '/api/runs', { ids: [rec.id], archived: !rec.archived }); location.reload(); } catch (e) { $('archive').textContent = e.message; }
      });
    }
    if (rec.archived) $('eyebrow').textContent += ' · ARCHIVED';
  } catch (e) { /* filing controls are optional; the record still shows */ }
});
