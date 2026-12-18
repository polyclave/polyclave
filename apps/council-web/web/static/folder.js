// A folder (or All records, Unfiled, Archive): the folder as a colored panel with its rules and
// numbers, then its records as cards grouped by month. Tick records to move, tag, archive or restore
// them; the page updates in place. Esc clears a selection, or goes back.
// Compact (Phase 7.2): the folders down the left, the records as dense rows (J and K move, Enter
// opens) and the picked record in a preview pane on the right.
'use strict';

document.addEventListener('DOMContentLoaded', async () => {
  const $ = (id) => document.getElementById(id);
  const view = decodeURIComponent(location.pathname.split('/')[2] || 'all');
  const params = new URLSearchParams(location.search);
  let tag = params.get('tag') || '';
  let q = params.get('q') || '';
  let offset = 0;
  let shown = [];
  const picked = new Set();
  const err = (m) => { $('error').hidden = !m; $('error').textContent = m || ''; };
  const special = { all: 'All records', unfiled: 'Unfiled', archive: 'Archive' };

  let lib;
  try { lib = await PC.lib.load(); } catch (e) { err('Could not load the folders: ' + e.message); return; }
  let here = lib.byId.get(view) || null;
  if (!special[view] && !here) {
    $('title').textContent = 'Folder not found';
    $('groups').replaceChildren(PC.el('div', { class: 'empty2', text: 'That folder does not exist, or it is not shared with you.' }));
    return;
  }
  const parentHref = () => (here && here.parent_id ? '/folders/' + here.parent_id : '/');
  $('back').addEventListener('click', () => PC.back(parentHref()));
  $('search').value = q;
  if (q) $('gsearch').value = q;

  // ---- the panel
  const drawHero = () => {
    const hero = $('hero');
    const color = PC.lib.colorOf(lib, here ? here.id : view);
    PC.paint(hero, color);
    hero.classList.toggle('unfiled', color === 'unfiled');
    const crumbs = [PC.el('a', { href: '/', text: 'Folders' })];
    if (here) {
      const chain = [];
      for (let f = here; f; f = f.parent_id ? lib.byId.get(f.parent_id) : null) chain.unshift(f);
      chain.forEach((f, i) => crumbs.push(PC.el('span', { text: '›' }),
        i < chain.length - 1 ? PC.el('a', { href: '/folders/' + f.id, text: f.name }) : PC.el('span', { class: 'here', text: f.name })));
    } else crumbs.push(PC.el('span', { text: '›' }), PC.el('span', { class: 'here', text: special[view] }));
    $('crumbs').replaceChildren(...crumbs);
    const name = here ? here.name : special[view];
    document.title = name + ' · Polyclave';
    $('title').textContent = q && view === 'all' ? `Search: ${q}` : name;
    $('tab').replaceChildren(here && here.visibility === 'private' ? PC.el('span', { class: 'lockic', 'aria-hidden': 'true' }) : '', name);
    const b = [];
    if (here) {
      b.push(here.visibility === 'private' ? PC.el('span', { class: 'b2 priv', text: 'Private · ' + (here.mine ? 'you' : here.owner.replace(/^web:/, '')) })
        : PC.el('span', { class: 'b2', text: 'Shared with every member' }));
      if (here.rules.zero_retention) b.push(PC.el('span', { class: 'b2 zero', text: 'Zero-retention seats only' }));
      else if (here.rules.limited) b.push(PC.el('span', { class: 'b2 zero', text: `${here.rules.seats.length} of ${lib.seats.length} seats` }));
      if (here.rules.confidential) b.push(PC.el('span', { class: 'b2 conf', text: 'Confidential' }));
      if (here.archived || here.archived_above) b.push(PC.el('span', { class: 'b2', text: 'Archived' }));
    } else if (view === 'archive') b.push(PC.el('span', { class: 'b2', text: 'Nothing here is deleted; restore what you need' }));
    else if (view === 'unfiled') b.push(PC.el('span', { class: 'b2', text: 'Seen by every member' }));
    if (tag) b.push(PC.el('a', { class: 'b2', href: location.pathname + (q ? '?q=' + encodeURIComponent(q) : ''), text: `Tag: ${tag} ×` }));
    $('badges').replaceChildren(...b);
    $('ctitle').textContent = $('title').textContent;
    $('cbadges').replaceChildren(...b.map((x) => PC.el('span', { class: 'cb ' + x.className.replace('b2', '').trim(), text: x.textContent })));
    const allowed = new Set(here ? here.rules.seats : lib.seats.map((s) => s.role));
    $('seatchips').replaceChildren(...(view === 'archive' ? [] : lib.seats.map((s) => {
      const c = PC.el('span', { class: 'seatchip' + (allowed.has(s.role) ? '' : ' off'), title: `${s.model} · keeps ${s.keeps}` }, PC.el('i'), s.role);
      c.style.setProperty('--sc', s.color || '#8B9BB4');
      return c;
    })));
    $('t-records').textContent = String(here ? here.total : view === 'unfiled' ? lib.unfiled : view === 'archive' ? lib.archived : lib.all);
    $('t-cost').textContent = PC.money(here ? here.month_cost : view === 'all' ? lib.month.cost : 0).replace(/(\.\d\d)\d+$/, '$1');
    if (here && here.mine) {
      $('settings').hidden = false; $('settings').href = `/folders/${here.id}/settings`;
      $('csettings').hidden = false; $('csettings').href = `/folders/${here.id}/settings`;
    }
    const canBrief = view !== 'archive' && (!here || (here.can_file && lib.live(here)));
    $('brief-here').hidden = !canBrief;
    PC.newHref = here && canBrief ? '/new?folder=' + here.id : '/new';
    $('brief-here').href = PC.newHref;
    $('nav-new').href = PC.newHref;
    $('cbrief').hidden = !canBrief;
    $('cbrief').href = PC.newHref;
    if (!here) { $('brief-here').firstChild.textContent = 'New brief '; $('cbrief').firstChild.textContent = 'New brief '; }
    // tags
    const chips = [PC.el('a', { class: 'tchip', href: location.pathname, 'aria-current': tag ? null : 'true', text: 'All' })]
      .concat(lib.tags.slice(0, 10).map((t) => PC.el('a', { class: 'tchip', href: `${location.pathname}?tag=${encodeURIComponent(t.tag)}`, 'aria-current': t.tag === tag ? 'true' : null, text: t.tag })));
    $('tagchips').replaceChildren(...(view === 'archive' ? [] : chips));
  };
  drawHero();

  // ---- the records
  const selbar = () => {
    $('selbar').hidden = !picked.size;
    $('sel-count').textContent = `${picked.size} selected`;
    $('sel-archive').hidden = view === 'archive';
    $('sel-restore').hidden = view !== 'archive';
    document.querySelectorAll('.rcard, .trow').forEach((c) => c.classList.toggle('picked', picked.has(c.dataset.id)));
  };
  const draw = () => {
    if (PC.compact()) return drawTable();
    const box = $('groups');
    box.replaceChildren();
    let agree = 0, leans = 0;
    for (const r of shown) { agree += r.leans.filter((l) => l === 'agree').length; leans += r.leans.length; }
    $('t-agree').textContent = leans ? Math.round((100 * agree) / leans) + '%' : '–';
    if (!shown.length) {
      const msg = q || tag ? 'No record here matches that.' : view === 'archive' ? 'The archive is empty.'
        : here ? 'No records in this folder yet. Write a brief here, or move records in from another folder.'
          : 'No decision records yet. Write a brief to convene the council.';
      box.append(PC.el('div', { class: 'rgrid' }, PC.el('div', { class: 'empty2', text: msg })));
      return;
    }
    let month = null, grid = null;
    for (const r of shown) {
      const m = PC.month(r.created_at);
      if (m !== month) {
        month = m;
        grid = PC.el('div', { class: 'rgrid' });
        box.append(PC.el('h2', { class: 'mo', text: m }), grid);
      }
      // one bar per seat, in its lean's color; hovering a bar names the seat and its model
      const band = PC.el('span', { class: 'band', 'aria-hidden': 'true' });
      const n = Math.max(r.seats, r.leans.length);
      const say = { agree: 'agrees', caution: 'agrees with a caution', disagree: 'disagrees' };
      for (let i = 0; i < n; i++) {
        const s = (r.lean_seats || [])[i];
        band.append(PC.el('i', { class: r.leans[i] || '', 'data-tip': s ? `${s.role} · ${s.model || 'model unknown'} · ${say[s.lean] || 'no stance'}` : 'No stance' }));
      }
      const agreeN = r.leans.filter((l) => l === 'agree').length;
      const elsewhere = here ? r.folder_id !== here.id : view !== 'unfiled';
      const check = PC.el('input', { type: 'checkbox', class: 'rcheck', 'aria-label': 'Select: ' + (r.verdict || r.brief || 'record'), checked: picked.has(r.id),
        onchange: (e) => { if (e.target.checked) picked.add(r.id); else picked.delete(r.id); selbar(); } });
      grid.append(PC.el('div', { class: 'rcard' + (picked.has(r.id) ? ' picked' : ''), 'data-id': r.id },
        PC.el('a', { href: '/records/' + r.id },
          PC.el('span', { class: 'rtop' }, PC.dayBlock(r.created_at),
            PC.el('span', { class: 't' },
              PC.el('span', { class: 'v', text: r.verdict || (r.status === 'complete' ? 'Record without a verdict' : `Council run, ${r.status}`) }),
              PC.el('span', { class: 'br', text: r.brief || '' }),
              elsewhere ? PC.el('span', { class: 'wh', text: r.folder_path }) : null)),
          band,
          PC.el('span', { class: 'rfoot' },
            r.leans.length ? PC.el('span', { class: 'ag', text: `${agreeN}/${r.leans.length}` }) : null,
            r.tags.map((t) => PC.el('span', { class: 'tg', text: t })),
            PC.el('span', { class: 'cost', text: `${PC.money(r.cost_usd).replace(/(\.\d\d\d)\d$/, '$1')} · ${PC.secs(r.duration_ms)}` }))),
        check));
    }
    // the order of this list, for ← and → on a record
    try { sessionStorage.setItem('pc-list', JSON.stringify({ from: location.pathname + location.search, ids: shown.map((r) => r.id) })); } catch (e) { /* optional */ }
  };
  const load = async (more = false) => {
    if (!more) { offset = 0; shown = []; }
    const p = new URLSearchParams({ folder: view, limit: '60', offset: String(offset) });
    if (tag) p.set('tag', tag);
    if (q) p.set('q', q);
    try {
      const got = await PC.api('/api/runs?' + p);
      shown = shown.concat(got.runs);
      offset += got.runs.length;
      $('more').hidden = !got.more;
      draw();
    } catch (e) { err('Could not load the records: ' + e.message); }
  };


  // ---- compact: the folders down the left
  const drawRail = async () => {
    const rail = $('rail');
    const item = (href, name, n, color, depth, on) => {
      const a = PC.el('a', { class: 'rl' + (on ? ' on' : ''), href, 'aria-current': on ? 'page' : null },
        PC.paint(PC.el('span', { class: 'swatch' }), color), PC.el('span', { class: 'nm', text: name }), PC.el('span', { class: 'n', text: String(n) }));
      a.style.setProperty('--d', String(depth));
      return a;
    };
    const items = [PC.el('span', { class: 'rk', text: 'folders' }), item('/folders/all', 'All records', lib.all, 'all', 0, view === 'all')];
    const walk = (pid, depth) => {
      for (const f of (lib.children.get(pid) || []).filter(lib.live)) {
        items.push(item('/folders/' + f.id, f.name, f.total, f.color, depth, here && here.id === f.id));
        if (depth < 4) walk(f.id, depth + 1);
      }
    };
    walk('', 0);
    items.push(item('/folders/unfiled', 'Unfiled', lib.unfiled, 'unfiled', 0, view === 'unfiled'),
      item('/folders/archive', 'Archive', lib.archived, 'archive', 0, view === 'archive'));
    const bud = PC.el('div', { class: 'rbud' });
    items.push(PC.el('span', { class: 'rk', text: 'this month' }), bud);
    rail.replaceChildren(...items);
    try {
      const b = await PC.api('/api/budget');
      const fill = PC.el('span', { class: 'efill' + (b.left_usd < b.limit_usd * 0.1 ? ' low' : '') });
      fill.style.setProperty('--w', Math.min(100, (100 * b.spent_usd) / (b.limit_usd || 1)).toFixed(1) + '%');
      bud.replaceChildren(PC.el('span', { class: 'row' }, PC.el('span', { text: '$' + Number(b.spent_usd).toFixed(2) }),
        PC.el('span', { class: 'of', text: 'of $' + Number(b.limit_usd).toFixed(2) })), PC.el('span', { class: 'ebar' }, fill),
        b.you_usd !== undefined ? PC.el('span', { class: 'of', text: 'yours $' + Number(b.you_usd).toFixed(2) }) : '');
    } catch (e) { bud.remove(); }
  };

  // ---- compact: the records as rows, and the picked one in the preview pane
  const SCEN = { one: 'One model', draft: 'Draft and check', focused: 'Focused', full: 'Full council' };
  let sel = null;
  const cache = new Map();
  const mineOf = (r) => Boolean(PC.me) && r.user === 'web:' + PC.me.username;
  const countLine = () => {
    const n = here ? here.total : view === 'unfiled' ? lib.unfiled : view === 'archive' ? lib.archived : lib.all;
    const open = shown.filter((r) => mineOf(r) && r.open_calls > 0).length;
    $('ccount').textContent = `${n} record${n === 1 ? '' : 's'}` + (open ? ` · ${open} waiting for your call` : '');
  };
  const callBar = (r) => {
    if (!r.points) return PC.el('span', { class: 'cbar none', text: '–' });
    const c = r.calls || {};
    const bar = PC.el('span', { class: 'cbar', role: 'img',
      'aria-label': `${c.accepted || 0} accepted, ${c.edited || 0} edited, ${c.rejected || 0} rejected, ${r.open_calls} open` });
    for (const [k, v] of [['acc', c.accepted], ['ed', c.edited], ['rej', c.rejected], ['open', r.open_calls]]) {
      if (!v) continue;
      const seg = PC.el('i', { class: k });
      seg.style.setProperty('--n', String(v));
      bar.append(seg);
    }
    return bar;
  };
  const drawTable = () => {
    const box = $('groups');
    box.replaceChildren();
    countLine();
    let agree = 0, leans = 0;
    for (const r of shown) { agree += r.leans.filter((l) => l === 'agree').length; leans += r.leans.length; }
    $('t-agree').textContent = leans ? Math.round((100 * agree) / leans) + '%' : '–';
    if (!shown.length) {
      const msg = q || tag ? 'No record here matches that.' : view === 'archive' ? 'The archive is empty.'
        : here ? 'No records in this folder yet. Write a brief here, or move records in from another folder.'
          : 'No decision records yet. Write a brief to convene the council.';
      box.append(PC.el('div', { class: 'empty2', text: msg }));
      $('preview').replaceChildren(PC.el('p', { class: 'pv-empty', text: 'Pick a record to see it here.' }));
      return;
    }
    const th = (t, cls) => PC.el('th', { class: cls || null, scope: 'col', text: t });
    const body = PC.el('tbody');
    const table = PC.el('table', { class: 'rtable' }, PC.el('thead', {}, PC.el('tr', {},
      PC.el('th', { class: 'ck' }, PC.el('span', { class: 'sr', text: 'Select' })), th('record'), th('scenario'), th('your call', 'cl'),
      th('agree', 'num'), th('cost', 'num'), th('time', 'num'), th('when', 'num'))), body);
    let month = null;
    for (const r of shown) {
      const m = PC.month(r.created_at);
      if (m !== month) { month = m; body.append(PC.el('tr', { class: 'mrow' }, PC.el('td', { colspan: '8', text: m }))); }
      const elsewhere = here ? r.folder_id !== here.id : view !== 'unfiled';
      const agreeN = r.leans.filter((l) => l === 'agree').length;
      const waiting = mineOf(r) && r.open_calls > 0;
      const row = PC.el('tr', { class: 'trow' + (r.id === sel ? ' on' : '') + (picked.has(r.id) ? ' picked' : '') + (waiting ? ' waiting' : ''), 'data-id': r.id },
        PC.el('td', { class: 'ck' }, PC.el('input', { type: 'checkbox', 'aria-label': 'Select: ' + (r.verdict || r.brief || 'record'), checked: picked.has(r.id),
          onchange: (e) => { if (e.target.checked) picked.add(r.id); else picked.delete(r.id); selbar(); } })),
        PC.el('td', { class: 'rt' }, PC.el('a', { href: '/records/' + r.id },
          PC.el('span', { class: 'st ' + (waiting ? 'wait' : r.status === 'complete' ? 'ok' : 'bad'), 'aria-hidden': 'true' }),
          PC.el('span', { class: 'v', text: r.verdict || (r.status === 'complete' ? 'Record without a verdict' : `Council run, ${r.status}`) }),
          elsewhere ? PC.el('span', { class: 'wh', text: r.folder_path }) : null,
          ...r.tags.map((t) => PC.el('span', { class: 'tg', text: t })))),
        PC.el('td', { class: 'sc', text: SCEN[r.scenario] || 'Council' }),
        PC.el('td', { class: 'cl' }, callBar(r)),
        PC.el('td', { class: 'num', text: r.leans.length ? `${agreeN}/${r.leans.length}` : '–' }),
        PC.el('td', { class: 'num', text: '$' + Number(r.cost_usd).toFixed(3) }),
        PC.el('td', { class: 'num', text: PC.secs(r.duration_ms) }),
        PC.el('td', { class: 'num when', text: PC.stamp(r.created_at) }));
      row.addEventListener('click', (e) => { if (!e.target.closest('a, input')) pick(r.id); });
      row.addEventListener('dblclick', (e) => { if (!e.target.closest('a, input')) location.href = '/records/' + r.id; });
      body.append(row);
    }
    box.append(PC.el('div', { class: 'tablebox' }, table));
    try { sessionStorage.setItem('pc-list', JSON.stringify({ from: location.pathname + location.search, ids: shown.map((r) => r.id) })); } catch (e) { /* optional */ }
    if (!sel || !shown.some((r) => r.id === sel)) pick(shown[0].id); else pick(sel);
  };
  const LABEL = { accepted: ['accepted', 'acc'], edited: ['edited', 'ed'], rejected: ['rejected', 'rej'] };
  const pick = async (id, scroll = false) => {
    sel = id;
    document.querySelectorAll('.trow').forEach((t) => t.classList.toggle('on', t.dataset.id === id));
    const row = document.querySelector(`.trow[data-id="${id}"]`);
    if (scroll && row) row.scrollIntoView({ block: 'nearest' });
    const box = $('preview');
    let rec = cache.get(id);
    if (!rec) {
      try { rec = await PC.api('/api/runs/' + encodeURIComponent(id)); cache.set(id, rec); } catch (e) {
        if (sel === id) box.replaceChildren(PC.el('p', { class: 'pv-empty', text: 'Could not load this record.' }));
        return;
      }
    }
    if (sel !== id) return;
    const st = (rec.clerk && rec.clerk.structure) || null;
    const briefs = rec.brief.filter((m) => m.role === 'user').map((m) => m.content);
    const pts = (st && st.points) || [];
    const calls = rec.calls || {};
    const round2 = (rec.rounds || []).some((x) => x.round === 2);
    const open = pts.filter((_, n) => !calls[String(n)]).length;
    const num = (k, v) => PC.el('div', {}, PC.el('span', { text: k }), PC.el('b', { text: v }));
    box.replaceChildren(
      PC.el('div', { class: 'pv-top' }, PC.el('span', { text: 'preview' }),
        PC.el('span', { text: [SCEN[rec.scenario] || 'Council', `${rec.seats.length} seat${rec.seats.length === 1 ? '' : 's'}`, round2 ? '2 rounds' : ''].filter(Boolean).join(' · ') })),
      PC.el('h2', { text: st ? st.verdict : `Council run, ${rec.status}` }),
      PC.el('p', { class: 'pv-brief', text: 'Brief: ' + (briefs[briefs.length - 1] || '') }),
      PC.el('div', { class: 'pv-device' }, PC.councilMark(rec.seats),
        PC.el('div', { class: 'pv-nums' }, num('points', String(pts.length)), num('open', String(open)),
          num('cost', '$' + Number(rec.cost_usd).toFixed(3)), num('time', PC.secs(rec.duration_ms)))),
      pts.length ? PC.el('ol', { class: 'pv-points' }, ...pts.map((p, n) => {
        const c = calls[String(n)];
        const [word, cls] = c ? LABEL[c.state] : ['open', 'open'];
        return PC.el('li', {}, PC.el('span', { class: 'k ' + cls, text: word }), PC.el('span', { text: c && c.state === 'edited' && c.wording ? c.wording : p.text }));
      })) : PC.el('p', { class: 'pv-empty', text: st ? 'No scored points on this record.' : 'No summary on this record.' }),
      PC.el('a', { class: 'btn3 solid wide', href: '/records/' + rec.id }, 'Open record ', PC.el('kbd', { text: '↵' })));
  };
  const step = (d) => {
    if (!PC.compact() || !shown.length) return;
    const i = Math.max(0, shown.findIndex((r) => r.id === sel));
    pick(shown[Math.min(shown.length - 1, Math.max(0, i + d))].id, true);
  };
  PC.keys.j = () => step(1);
  PC.keys.k = () => step(-1);
  PC.keys.Enter = (e) => {
    if (e.target && e.target.closest && e.target.closest('a, button, input, summary')) { e.target.click(); return; }
    if (PC.compact() && sel) location.href = '/records/' + sel;
  };
  // the look changed in the account menu, or the window got narrow or wide: lay the list out again
  document.addEventListener('pc:look', () => draw());
  document.addEventListener('pc:me', () => { if (PC.compact()) draw(); });
  drawRail();

  // ---- below: folders inside, saved briefs, archived folders
  const drawBelow = async () => {
    const below = [];
    if (here) {
      for (const f of (lib.children.get(here.id) || []).filter(lib.live)) {
        below.push(PC.paint(PC.el('a', { class: 'mini', href: '/folders/' + f.id }, PC.el('b', { text: f.name }),
          PC.el('span', { text: `${f.total} record${f.total === 1 ? '' : 's'} · inside` })), f.color));
      }
    }
    if (view !== 'archive') {
      try {
        const d = (await PC.api('/api/drafts' + (here ? '?folder=' + here.id : ''))).drafts.filter((x) => here || view === 'all' || !x.folder_id);
        for (const x of d.slice(0, 3)) {
          below.push(PC.el('a', { class: 'draftline', href: '/new?draft=' + x.id }, PC.el('span', { class: 'tagd', text: 'Draft' }),
            PC.el('span', { text: x.brief.split('\n')[0].slice(0, 120) }), PC.el('span', { class: 'open', text: 'Open ↗' })));
        }
      } catch (e) { /* drafts are optional */ }
    }
    $('below').replaceChildren(...below);
    const box = $('archived-folders');
    box.replaceChildren();
    if (view === 'archive') {
      const gone = lib.folders.filter((f) => f.archived && !f.archived_above);
      if (gone.length) {
        box.append(PC.el('h2', { class: 'mo', text: 'Archived folders' }), ...gone.map((f) => PC.el('div', { class: 'afold' },
          PC.paint(PC.el('span', { class: 'swatch' }), f.color),
          PC.el('span', { class: 'n' }, PC.el('b', { text: f.rules.path }), PC.el('span', { text: `${f.total} record${f.total === 1 ? '' : 's'} inside` })),
          f.mine ? PC.el('button', { type: 'button', text: 'Restore', onclick: async () => {
            try { await PC.send('PATCH', '/api/folders/' + f.id, { archived: false }); await refresh(); } catch (x) { err(x.message); }
          } }) : PC.el('span', { class: 'quiet small', text: 'owner: ' + f.owner.replace(/^web:/, '') }))));
      }
    }
  };
  // after a change: everything again, in place
  const refresh = async () => {
    picked.clear();
    lib = await PC.lib.load();
    here = lib.byId.get(view) || null;
    drawHero();
    selbar();
    cache.clear();
    drawRail();
    await Promise.all([load(), drawBelow()]);
  };
  await Promise.all([load(), drawBelow()]);

  $('more').addEventListener('click', () => load(true));
  let timer = null;
  $('search').addEventListener('input', (e) => {
    clearTimeout(timer);
    timer = setTimeout(() => {
      q = e.target.value.trim();
      const p = new URLSearchParams(location.search);
      if (q) p.set('q', q); else p.delete('q');
      history.replaceState(null, '', location.pathname + (p.toString() ? '?' + p : ''));
      load();
    }, 250);
  });
  $('sel-move').addEventListener('click', async () => { if (await PC.lib.move(lib, [...picked], here ? here.id : null)) await refresh(); });
  $('sel-clear').addEventListener('click', () => { picked.clear(); selbar(); });
  const archive = async (on) => {
    try { await PC.send('PATCH', '/api/runs', { ids: [...picked], archived: on }); await refresh(); } catch (e) { err(e.message); }
  };
  $('sel-archive').addEventListener('click', () => archive(true));
  $('sel-restore').addEventListener('click', () => archive(false));
  PC.keys.Escape = () => { if (picked.size) { picked.clear(); selbar(); } else PC.back(parentHref()); };
});
