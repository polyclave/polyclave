// A folder (or All records, Unfiled, Archive): the folder as a colored panel with its rules and
// numbers, then its records as cards grouped by month. Tick records to move, tag, archive or restore
// them; the page updates in place. Esc clears a selection, or goes back.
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
    const allowed = new Set(here ? here.rules.seats : lib.seats.map((s) => s.role));
    $('seatchips').replaceChildren(...(view === 'archive' ? [] : lib.seats.map((s) => {
      const c = PC.el('span', { class: 'seatchip' + (allowed.has(s.role) ? '' : ' off'), title: `${s.model} · keeps ${s.keeps}` }, PC.el('i'), s.role);
      c.style.setProperty('--sc', s.color || '#8B9BB4');
      return c;
    })));
    $('t-records').textContent = String(here ? here.total : view === 'unfiled' ? lib.unfiled : view === 'archive' ? lib.archived : lib.all);
    $('t-cost').textContent = PC.money(here ? here.month_cost : view === 'all' ? lib.month.cost : 0).replace(/(\.\d\d)\d+$/, '$1');
    if (here && here.mine) { $('settings').hidden = false; $('settings').href = `/folders/${here.id}/settings`; }
    const canBrief = view !== 'archive' && (!here || (here.can_file && lib.live(here)));
    $('brief-here').hidden = !canBrief;
    PC.newHref = here && canBrief ? '/new?folder=' + here.id : '/new';
    $('brief-here').href = PC.newHref;
    $('nav-new').href = PC.newHref;
    if (!here) $('brief-here').firstChild.textContent = 'New brief ';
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
    document.querySelectorAll('.rcard').forEach((c) => c.classList.toggle('picked', picked.has(c.dataset.id)));
  };
  const draw = () => {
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
