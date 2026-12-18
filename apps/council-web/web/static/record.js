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
  const round2 = (rec.rounds || []).find((x) => x.round === 2);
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
    const ch = round2 ? round2.answers.find((a) => a.role === s.role) : null;
    body.innerHTML = (s.ok ? PC.md(s.text) : `<p>No answer: ${PC.esc(s.error)}</p>`)
      + (ch ? `<h3>Round 2: the challenge</h3>${ch.ok ? PC.md(ch.text) : '<p>No challenge.</p>'}` : '');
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
  const estd = rec.rules && rec.rules.estimate;
  // compact (Phase 7.2): estimated and actual as two thin bars, the estimate marked on each
  if (estd) {
    const bar = (k, got, est, txt, estTxt, cls) => {
      const top = Math.max(got, est) || 1;
      const fill = PC.el('span', { class: 'efill ' + cls });
      fill.style.setProperty('--w', ((100 * got) / top).toFixed(1) + '%');
      const mark = PC.el('span', { class: 'emark' });
      mark.style.setProperty('--at', ((100 * est) / top).toFixed(1) + '%');
      return PC.el('div', { class: 'erow' }, PC.el('span', { class: 'row' }, PC.el('span', { text: k }),
        PC.el('span', {}, txt, PC.el('span', { class: 'of', text: ' / est ' + estTxt }))), PC.el('span', { class: 'ebar' }, fill, mark));
    };
    $('estcard').hidden = false;
    $('estbars').replaceChildren(
      bar('cost', rec.cost_usd, estd.about_usd, '$' + Number(rec.cost_usd).toFixed(3), '$' + Number(estd.about_usd).toFixed(3), 'cost'),
      bar('time', rec.duration_ms / 1000, estd.seconds, PC.secs(rec.duration_ms), PC.secs(estd.seconds * 1000), 'time'));
  }
  $('facts').append(
    PC.el('dt', { text: 'By' }), PC.el('dd', { text: (rec.user || '').replace(/^web:/, '') || 'the workspace' }),
    PC.el('dt', { text: 'Seats' }), PC.el('dd', { class: 'mono', text: `${answered} of ${rec.seats.length} answered` }),
    PC.el('dt', { text: 'Cost' }), PC.el('dd', { class: 'mono', text: PC.money(rec.cost_usd) + (estd ? ` (estimated ${PC.money(estd.about_usd)})` : '') }),
    PC.el('dt', { text: 'Time' }), PC.el('dd', { class: 'mono', text: PC.secs(rec.duration_ms) + (estd ? ` (estimated ${PC.secs(estd.seconds * 1000)})` : '') }),
    PC.el('dt', { text: 'Record' }), PC.el('dd', { class: 'mono', text: rec.id.slice(0, 8) }));

  // Phase 7.1: how the council worked, the scored points, the person's call on each, the final decision
  const SCEN = { one: 'One model', draft: 'Draft and check', focused: 'Focused council', full: 'Full council' };
  const sc = rec.scenario;
  if (sc) {
    $('scen-chip').hidden = false;
    $('scen-chip').textContent = `${SCEN[sc]} · ${rec.seats.length} seat${rec.seats.length === 1 ? '' : 's'}${round2 ? ' · 2 rounds' : ''}`;
  }
  const pts = (st && st.points) || [];
  const how = sc === 'full' ? [['Answers', `${rec.seats.length} seats, at once`], ['Cross-examination', 'each seat challenges one claim'], ['Scores', 'the clerk scores each point'], ['Your call', 'accept, reject or edit each point']]
    : sc === 'draft' ? [['Draft', rec.seats[0] ? rec.seats[0].model : ''], ['Check', 'lists what is wrong in the draft'], ['Scores', 'the clerk scores each point'], ['Your call', 'accept, reject or edit each point']]
      : sc ? [['Answers', sc === 'one' ? 'one model' : `${rec.seats.length} seats, at once`], ['Scores', 'the clerk scores each point'], ['Your call', 'accept, reject or edit each point']] : null;
  if (how && pts.length) {
    $('howstrip').hidden = false;
    $('howstrip').replaceChildren(...how.map(([t, d], i) => PC.el('li', { class: i < how.length - 1 ? 'done' : 'now' },
      PC.el('span', { class: 'n', text: String(i + 1) }), PC.el('span', {}, PC.el('b', { text: t }), PC.el('span', { text: d })))));
  }
  let mine = false;
  const colorOf = Object.fromEntries(rec.seats.map((s) => [s.role, s.color || '#8B9BB4']));
  let calls = rec.calls || {};
  const LABEL = { accepted: 'Accepted', rejected: 'Rejected', edited: 'Edited by you' };
  const drawFinal = (f) => {
    if (!f) return;
    $('final-sec').hidden = false;
    $('final').replaceChildren(PC.el('p', { class: 'by', text: `Written ${PC.when(f.at)} from your calls` }),
      PC.el('ol', {}, ...f.kept.map((t) => PC.el('li', { text: t }))),
      f.rejected.length ? PC.el('p', { class: 'rej' }, PC.el('b', { text: 'Not adopted: ' }), f.rejected.join(' · ')) : null);
  };
  const drawCalls = () => {
    if (!pts.length) return;
    $('points-sec').hidden = false;
    const editing = new Set([...document.querySelectorAll('.point.editing')].map((e) => e.dataset.n));
    editing.delete(closing);
    // compact (Phase 7.2): the points as a table; this row names its columns
    const head = PC.el('div', { class: 'phead only-compact', 'aria-hidden': 'true' },
      PC.el('span', { text: '#' }), PC.el('span', { text: 'point and challenge' }), PC.el('span', { text: 'evid · feas · cost' }),
      PC.el('span', { text: 'status' }), PC.el('span', { text: mine ? 'your call' : '' }));
    $('points').replaceChildren(head, ...pts.map((p, n) => {
      const c = calls[String(n)];
      const stt = c ? c.state : 'open';
      const scores = [['Evidence', p.scores.evidence, 'mint'], ['Feasibility', p.scores.feasibility, 'blue'], ['Cost to act', p.scores.cost, 'cream']];
      const box = PC.el('div', { class: `point st-${stt}`, 'data-n': String(n) },
        PC.el('div', { class: 'ptop' }, PC.el('span', { class: 'pn', text: String(n + 1) }),
          PC.el('span', { class: 'ptext', text: p.text }),
          PC.el('span', { class: 'pstat', text: LABEL[stt] || (mine ? 'Your call' : 'Open') })),
        PC.el('div', { class: 'pscores' },
          PC.el('span', { class: 'scs', 'aria-label': `Evidence ${p.scores.evidence}, feasibility ${p.scores.feasibility}, cost to act ${p.scores.cost}, out of 5` },
            ...scores.map(([k, v, cls]) => PC.el('span', { class: 'sc ' + cls, 'aria-hidden': 'true' }, PC.el('span', { class: 'k', text: k + ' ' }), PC.el('b', {}, String(v), PC.el('span', { class: 'of', text: '/5' }))))),
          p.backers.length ? PC.el('span', { class: 'backers', text: 'backed by ' + p.backers.join(', ') }) : null),
        p.challenge && p.challenge.text ? PC.el('p', { class: 'pch' }, (() => { const d = PC.el('span', { class: 'sdot2' }); d.style.setProperty('--dot', colorOf[p.challenge.by] || '#8B9BB4'); return d; })(),
          PC.el('b', { text: p.challenge.by ? p.challenge.by + ' ' : '' }), 'challenged: ', p.challenge.text) : null,
        stt === 'edited' ? PC.el('div', { class: 'pword' }, PC.el('span', { class: 'k', text: 'Your wording' }), PC.el('p', { text: c.wording })) : null);
      if (mine) {
        const ta = PC.el('textarea', { maxlength: '400', 'aria-label': `Your wording for point ${n + 1}` });
        ta.value = c && c.wording ? c.wording : p.text;
        const save = PC.el('button', { type: 'button', class: 'pb solid', text: 'Save wording', onclick: () => call(n, 'edited', ta.value.trim()) });
        const editor = PC.el('div', { class: 'peditor' }, ta, PC.el('span', { class: 'row' }, save,
          PC.el('button', { type: 'button', class: 'pb', text: 'Cancel', onclick: () => { box.classList.remove('editing'); } })));
        const btn = (label, s2, cls) => PC.el('button', { type: 'button', class: `pb ${cls}`, 'aria-pressed': String(stt === s2),
          onclick: () => (s2 === 'edited' ? (box.classList.add('editing'), ta.focus()) : call(n, stt === s2 ? 'open' : s2)) }, label);
        box.append(PC.el('div', { class: 'pbtns' }, btn('Accept', 'accepted', 'acc'), btn('Reject', 'rejected', 'rej'), btn('Edit', 'edited', 'ed')), editor);
        if (editing.has(String(n))) box.classList.add('editing');
      }
      return box;
    }));
    const count = (k) => pts.filter((_, n) => (calls[String(n)] ? calls[String(n)].state : 'open') === k).length;
    // the last step of the strip, "Your call", is done when no point is open
    const last = $('howstrip').lastElementChild;
    if (last) last.classList.toggle('done', count('open') === 0);
    if (mine) {
      $('callcard').hidden = false;
      $('calltiles').replaceChildren(...[['Accepted', 'accepted', 'mint'], ['Rejected', 'rejected', 'rose'], ['Edited', 'edited', 'lilac'], ['Open', 'open', 'grey']]
        .map(([k, s2, cls]) => PC.el('div', { class: 'ct ' + cls }, PC.el('span', { text: k }), PC.el('b', { text: String(count(s2)) }))));
      $('write-final').disabled = count('open') > 0;
      $('write-final').textContent = rec.final ? 'Write the final decision again' : 'Write the final decision';
    }
  };
  const callErr = (m) => { $('call-err').hidden = !m; $('call-err').textContent = m || ''; };
  let closing = null;   // the editor of a point whose wording was just saved
  const call = async (n, state, wording = '') => {
    callErr('');
    closing = state === 'edited' ? String(n) : null;
    try {
      calls = (await PC.send('PUT', `/api/runs/${encodeURIComponent(rec.id)}/calls/${n}`, { state, wording })).calls;
      drawCalls();
    } catch (e) { callErr('Could not save your call: ' + e.message); }
  };
  $('write-final').addEventListener('click', async () => {
    callErr('');
    try {
      rec.final = await PC.send('POST', `/api/runs/${encodeURIComponent(rec.id)}/final`, {});
      drawFinal(rec.final);
      drawCalls();
      $('final-sec').scrollIntoView({ behavior: 'smooth', block: 'start' });
    } catch (e) { callErr('Could not write the final decision: ' + e.message); }
  });
  const council = rec.seats.map((s) => [s.role, s.model, s.color]).concat(rec.clerk && rec.clerk.model ? [['Clerk', rec.clerk.model, '#178A4A']] : []);
  if (rec.rules && rec.rules.models) {
    $('council-card').hidden = false;
    $('council-models').replaceChildren(...council.map(([r, m, c]) => {
      const d = PC.el('span', { class: 'sdot2' }); d.style.setProperty('--dot', c || '#8B9BB4');
      return PC.el('div', {}, d, PC.el('span', { text: r }), PC.el('span', { class: 'mono', text: m }));
    }));
  }
  // the calls are the convener's: the buttons appear once the page knows who is signed in
  const ready = () => { mine = Boolean(PC.me) && rec.user === 'web:' + PC.me.username; drawCalls(); };
  drawFinal(rec.final);
  ready();
  if (!PC.me) document.addEventListener('pc:me', ready, { once: true });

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
