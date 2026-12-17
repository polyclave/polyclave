// One decision record: the verdict as a headline, how each seat leans, the numbers, the steps in
// order, who backs which claim, the clerk's summary and every seat's answer. On the right: follow-up,
// move or tag, archive, print, the folder and the rules that applied, tags, where the brief went.
'use strict';

document.addEventListener('DOMContentLoaded', async () => {
  const $ = (id) => document.getElementById(id);
  const id = location.pathname.split('/').pop();
  let rec;
  try { rec = await PC.api('/api/runs/' + encodeURIComponent(id)); } catch (e) {
    $('verdict').textContent = 'Record not found';
    $('brief').textContent = 'It does not exist, or it is in a folder that is not shared with you.';
    $('back').addEventListener('click', () => PC.back('/'));
    return;
  }
  let lib = null;
  try { lib = await PC.lib.load(); } catch (e) { /* the record still shows */ }
  const folder = rec.folder_id && lib && lib.byId.get(rec.folder_id);
  const folderHref = rec.folder_id ? '/folders/' + rec.folder_id : '/folders/unfiled';
  $('back').addEventListener('click', () => PC.back(folderHref));

  const st = (rec.clerk && rec.clerk.structure) || null;
  const briefs = rec.brief.filter((m) => m.role === 'user').map((m) => m.content);
  const verdict = st ? st.verdict : (rec.clerk && rec.clerk.ok ? 'The council\'s summary' : `Council run, ${rec.status}`);
  document.title = verdict + ' · Polyclave';
  $('verdict').textContent = verdict;
  $('brief').textContent = 'Brief: ' + briefs[briefs.length - 1] + (briefs.length > 1 ? ` (a follow-up; ${briefs.length - 1} earlier)` : '');
  $('when').textContent = new Date(rec.created_at).toLocaleString('en-US', { weekday: 'short', month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit', hour12: false })
    + (rec.archived ? ' · archived' : '');

  // folder: chip, breadcrumb, card
  const color = lib ? PC.lib.colorOf(lib, rec.folder_id) : 'unfiled';
  const fname = folder ? folder.name : rec.folder_id ? (rec.rules ? rec.rules.path : 'A folder') : 'Unfiled';
  PC.paint($('fswatch'), color);
  $('fname').textContent = fname;
  $('fchip').href = folderHref;
  const crumbs = [PC.el('a', { href: '/', text: 'Folders' })];
  if (folder) {
    const chain = [];
    for (let f = folder; f; f = f.parent_id ? lib.byId.get(f.parent_id) : null) chain.unshift(f);
    for (const f of chain) crumbs.push(PC.el('span', { text: '›' }), PC.el('a', { href: '/folders/' + f.id, text: f.name }));
  } else crumbs.push(PC.el('span', { text: '›' }), PC.el('a', { href: folderHref, text: fname }));
  crumbs.push(PC.el('span', { text: '›' }), PC.el('span', { class: 'here', text: 'Decision' }));
  $('crumbs').replaceChildren(...crumbs);
  const fcard = PC.paint($('fcard'), color);
  fcard.classList.toggle('unfiled', color === 'unfiled');
  fcard.href = folderHref;
  $('fcard-name').textContent = fname;
  const total = lib ? lib.seats.length : rec.seats.length;
  const r = rec.rules;
  $('fcard-rules').textContent = r
    ? `Rules applied to this run: ${r.zero_retention ? 'zero-retention seats only, ' : ''}${r.seats.length} of ${total} seats. The record keeps this copy even if the folder changes.`
    : 'Convened before folders, or from the workspace: every seat could read it.';

  // how each seat leans
  const stance = Object.fromEntries((st ? st.seats : []).map((x) => [x.role, x]));
  if (st && st.seats.length) {
    $('lean-sec').hidden = false;
    const label = { agree: 'Agrees', caution: 'With a caution', disagree: 'Disagrees' };
    $('blocks').replaceChildren(...rec.seats.map((s) => {
      const x = stance[s.role];
      return PC.el('span', { class: 'sblock ' + (x ? x.lean : ''), tabindex: '0',
        'data-tip': `${s.role} · ${s.model}` + (x && x.point ? ` · ${x.point}` : s.ok ? '' : ' · no answer') },
        PC.el('b', { text: s.role }), PC.el('span', { text: x ? (x.stance || label[x.lean]) : (s.ok ? 'No stance' : 'No answer') }));
    }));
    const missing = lib && r ? lib.seats.map((s) => s.role).filter((role) => !r.seats.includes(role)) : [];
    $('legend').textContent = 'Green agrees with the verdict, amber agrees with a caution, orange disagrees.'
      + (missing.length ? ` ${missing.join(' and ')} did not see this brief: the folder's rules left them out.` : '');
  }

  // the numbers
  const agree = st ? st.seats.filter((x) => x.lean === 'agree').length : 0;
  const answered = rec.seats.filter((s) => s.ok).length;
  const tile = (cls, k, v) => PC.el('div', { class: 'tile ' + cls }, PC.el('span', { class: 'k', text: k }), PC.el('span', { class: 'v', text: v }));
  $('tiles').replaceChildren(
    st ? tile('', 'Agree', `${agree} of ${st.seats.length}`) : tile('', 'Seats answered', `${answered} of ${rec.seats.length}`),
    tile('blue', 'Seats allowed', `${rec.seats.length} / ${total}`),
    tile('cream', 'Cost', PC.money(rec.cost_usd).replace(/(\.\d\d\d)\d$/, '$1')),
    tile('lilac', 'Time', PC.secs(rec.duration_ms)));

  if (st && st.steps.length) {
    $('steps-sec').hidden = false;
    $('steps').replaceChildren(...st.steps.map((s, i) => PC.el('li', {},
      PC.el('span', { class: 'n', text: String(i + 1) }),
      PC.el('span', {}, PC.el('b', { text: s.title }), s.risk ? PC.el('span', { class: 'risk', text: 'Main risk: ' + s.risk }) : null))));
  }
  if (st && st.claims.length) {
    $('map-sec').hidden = false;
    const roles = rec.seats.map((s) => s.role);
    const short = (x) => { const w = x.split(' ')[0]; return w.length > 6 ? w.slice(0, 4) + '.' : w; };
    const mark = { agree: '●', disagree: '○', silent: '–' };
    const say = { agree: 'agrees', disagree: 'disagrees', silent: 'silent' };
    $('map').replaceChildren(PC.el('thead', {}, PC.el('tr', {}, PC.el('th', { text: 'Claim' }), roles.map((x) => PC.el('th', { title: x, text: short(x) })))),
      PC.el('tbody', {}, st.claims.map((c) => PC.el('tr', {}, PC.el('td', { text: c.text }),
        roles.map((x) => { const m = c.marks[x] || 'silent'; return PC.el('td', { class: 'm-' + m, title: `${x} ${say[m]}`, text: mark[m] }); })))));
  }
  $('summary').innerHTML = rec.clerk && rec.clerk.ok ? PC.md(rec.clerk.text) : '<p>No summary: ' + PC.esc((rec.clerk || {}).error || 'the clerk did not answer') + '</p>';

  $('answers').replaceChildren(...rec.seats.map((s) => {
    const x = stance[s.role];
    const dot = PC.el('span', { class: 'dot' });
    dot.style.setProperty('--sc', s.color || '#8B9BB4');
    const body = PC.el('div', { class: 'md' });
    body.innerHTML = s.ok ? PC.md(s.text) : `<p>No answer: ${PC.esc(s.error)}</p>`;
    return PC.el('details', {}, PC.el('summary', {}, dot, PC.el('span', { class: 'role', text: s.role }),
      PC.el('span', { class: 'point', text: x ? x.point : (s.ok ? '' : 'No answer') }),
      PC.el('span', { class: 'mm', text: `${s.model} · ${s.seconds} s` })), body);
  }));

  // right side
  const followHref = '/new?followup=' + encodeURIComponent(rec.id);
  $('follow').href = followHref;
  $('print').addEventListener('click', () => window.print());
  const drawTags = () => $('tags').replaceChildren(
    ...(rec.tags || []).map((t) => PC.el('a', { class: 'tg', href: '/folders/all?tag=' + encodeURIComponent(t), text: t })),
    ...(lib && !locked ? [PC.el('button', { type: 'button', class: 'addtag', text: '+ tag', onclick: () => moveOrTag() })] : []));
  const locked = folder && folder.rules.confidential && !folder.can_file;
  const reload = async () => {
    rec = await PC.api('/api/runs/' + encodeURIComponent(id));
    location.reload();
  };
  const moveOrTag = async () => { if (await PC.lib.move(lib, [rec.id], rec.folder_id)) await reload(); };
  drawTags();
  if (lib && !locked) {
    $('move').hidden = false;
    $('move').addEventListener('click', moveOrTag);
    $('archive').hidden = false;
    $('archive').textContent = rec.archived ? 'Restore' : 'Archive';
    $('archive').addEventListener('click', async () => {
      try {
        await PC.send('PATCH', '/api/runs', { ids: [rec.id], archived: !rec.archived });
        if (rec.archived) await reload(); else location.href = folderHref;
      } catch (e) { $('archive').textContent = e.message; }
    });
  }
  for (const s of rec.seats) {
    $('keeps').append(PC.el('div', {}, PC.el('span', { text: s.role }), PC.el('span', { class: 'mono ' + PC.keepsClass(s.keeps), text: s.keeps || 'unknown' })));
  }
  if (st && st.open_questions.length) {
    $('questions').hidden = false;
    $('questions-list').replaceChildren(...st.open_questions.map((x) => PC.el('p', { text: x })));
  }
  $('facts').append(
    PC.el('dt', { text: 'By' }), PC.el('dd', { text: (rec.user || '').replace(/^web:/, '') || 'the workspace' }),
    PC.el('dt', { text: 'Seats' }), PC.el('dd', { class: 'mono', text: `${answered} of ${rec.seats.length} answered` }),
    PC.el('dt', { text: 'Record' }), PC.el('dd', { class: 'mono', text: rec.id.slice(0, 8) }));

  // keys: F follow-up, Esc back, ← → the previous or next record of the list it was opened from
  PC.keys.f = () => { location.href = followHref; };
  PC.keys.Escape = () => PC.back(folderHref);
  try {
    const list = JSON.parse(sessionStorage.getItem('pc-list') || 'null');
    const i = list ? list.ids.indexOf(rec.id) : -1;
    if (i >= 0) {
      $('navhint').hidden = false;
      PC.keys.ArrowLeft = () => { if (i > 0) location.href = '/records/' + list.ids[i - 1]; };
      PC.keys.ArrowRight = () => { if (i < list.ids.length - 1) location.href = '/records/' + list.ids[i + 1]; };
    }
  } catch (e) { /* no list */ }
});
