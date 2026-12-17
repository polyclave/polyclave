// Records: the folder tree with tags and the archive on the left; the records of the chosen
// folder on the right, newest first and grouped by month. Pick records to move, tag or archive.
'use strict';

document.addEventListener('DOMContentLoaded', async () => {
  const $ = (id) => document.getElementById(id);
  const params = new URLSearchParams(location.search);
  if (params.get('followup')) { location.replace('/new?followup=' + encodeURIComponent(params.get('followup'))); return; }
  const view = params.get('folder') || 'all';          // all, unfiled, archive or a folder id
  const tag = params.get('tag') || '';
  let q = '';
  let offset = 0;
  const picked = new Set();
  const link = (folder, t) => {
    const p = new URLSearchParams();
    if (folder && folder !== 'all') p.set('folder', folder);
    if (t) p.set('tag', t);
    return '/' + (p.toString() ? '?' + p : '');
  };

  let lib;
  try { lib = await PC.lib.load(); } catch (e) {
    $('groups').replaceChildren(PC.el('div', { class: 'err', text: 'Could not load the folders: ' + e.message }));
    return;
  }
  const here = lib.byId.get(view) || null;
  if (!['all', 'unfiled', 'archive'].includes(view) && !here) {
    $('groups').replaceChildren(PC.el('div', { class: 'empty', text: 'That folder does not exist or is not shared with you.' }));
    return;
  }

  // ---- the tree
  $('n-all').textContent = lib.all;
  $('n-unfiled').textContent = lib.unfiled;
  $('n-archive').textContent = lib.archived || '';
  document.querySelectorAll('[data-view]').forEach((a) => {
    if (a.dataset.view === view) { a.classList.add('on'); a.setAttribute('aria-current', 'page'); }
  });
  const open = new Set(here ? lib.folders.filter((f) => here.rules.path.startsWith(f.rules.path + ' › ') || f.id === here.id).map((f) => f.id) : []);
  const drawTree = () => {
    const out = [];
    const walk = (pid) => {
      for (const f of (lib.children.get(pid) || []).filter(lib.live)) {
        const kids = (lib.children.get(f.id) || []).filter(lib.live);
        const row = PC.el('div', { class: 'node d' + Math.min(f.depth, 6) + (f.id === view ? ' on' : '') });
        if (kids.length) {
          row.append(PC.el('button', { type: 'button', class: 'chev' + (open.has(f.id) ? ' open' : ''), 'aria-expanded': String(open.has(f.id)),
            'aria-label': (open.has(f.id) ? 'Close ' : 'Open ') + f.name,
            onclick: () => { if (open.has(f.id)) open.delete(f.id); else open.add(f.id); drawTree(); } }));
        } else row.append(PC.el('span', { class: 'chev-space' }));
        const a = PC.el('a', { href: link(f.id), 'aria-current': f.id === view ? 'page' : null }, PC.el('span', { class: 'nm', text: f.name }));
        if (f.visibility === 'private') a.append(PC.el('span', { class: 'lock', role: 'img', 'aria-label': 'Private' }));
        if (f.rules.confidential && f.confidential) a.append(PC.el('span', { class: 'conf-dot', role: 'img', 'aria-label': 'Confidential' }));
        a.append(PC.el('span', { class: 'n', text: String(f.total) }));
        row.append(a);
        out.push(row);
        if (kids.length && open.has(f.id)) walk(f.id);
      }
    };
    walk('');
    $('folders').replaceChildren(...out);
    if (!out.length) $('folders').append(PC.el('p', { class: 'quiet small pad', text: 'No folders yet. Records you file go here.' }));
  };
  drawTree();
  if (lib.tags.length) {
    $('tags-rule').hidden = false; $('tags-label').hidden = false;
    $('tags').replaceChildren(...lib.tags.slice(0, 30).map((t) => PC.el('a', {
      class: 'tag' + (t.tag === tag ? ' on' : ''), href: link(view === 'archive' ? 'all' : view, t.tag === tag ? '' : t.tag),
      'aria-current': t.tag === tag ? 'true' : null, text: t.tag })));
  }

  // ---- the heading
  const crumb = $('crumb');
  if (here) {
    const ids = [];
    for (let f = here; f; f = f.parent_id ? lib.byId.get(f.parent_id) : null) ids.unshift(f);
    ids.forEach((f, i) => {
      if (i) crumb.append(' › ');
      crumb.append(i < ids.length - 1 ? PC.el('a', { href: link(f.id), text: f.name }) : f.name);
    });
    $('title').textContent = here.name;
    $('badges').replaceChildren(...PC.lib.badges(lib, here));
    if (here.mine) { $('settings').hidden = false; $('settings').href = `/folders/${here.id}/settings`; }
    $('new-folder').href = here.can_file ? `/folders/new/settings?parent=${here.id}` : '/folders/new/settings';
  } else {
    crumb.textContent = view === 'archive' ? 'Archive' : view === 'unfiled' ? 'Unfiled' : 'All records';
    $('title').textContent = view === 'archive' ? 'Archive' : view === 'unfiled' ? 'Unfiled records' : 'Decision records';
    if (view === 'archive') $('badges').append(PC.el('span', { class: 'badge', text: 'Nothing here is deleted; restore what you need' }));
  }
  if (tag) $('badges').append(PC.el('a', { class: 'badge tagged', href: link(view), text: 'Tag: ' + tag + ' ×' }));
  if (view === 'archive' || (here && (!here.can_file || !lib.live(here)))) $('brief-here').hidden = true;
  else {
    $('brief-here').href = here ? '/new?folder=' + here.id : '/new';
    if (!here) $('brief-here').textContent = 'New brief';
    $('nav-new').href = $('brief-here').href;
  }
  $('search').placeholder = here ? 'this folder' : 'brief or verdict';

  // archived folders can be restored from the archive by their owner
  if (view === 'archive') {
    const gone = lib.folders.filter((f) => f.archived && !f.archived_above);
    if (gone.length) {
      $('archived-folders').append(PC.el('h2', { class: 'month', text: 'Archived folders' }),
        PC.el('div', { class: 'list' }, gone.map((f) => PC.el('div', { class: 'rec' },
          PC.el('span', { class: 'folder-ic', 'aria-hidden': 'true' }),
          PC.el('span', { class: 'txt' }, PC.el('span', { class: 'verdict', text: f.rules.path }),
            PC.el('span', { class: 'brief', text: `${f.total} record${f.total === 1 ? '' : 's'} inside` })),
          f.mine ? PC.el('button', { type: 'button', class: 'btn small', text: 'Restore', onclick: async (e) => {
            e.target.disabled = true;
            try { await PC.send('PATCH', '/api/folders/' + f.id, { archived: false }); location.reload(); } catch (x) { e.target.disabled = false; alertBox(x.message); }
          } }) : PC.el('span', { class: 'quiet small', text: 'owner: ' + f.owner.replace(/^web:/, '') })))));
    }
  }

  // ---- the records
  const box = $('groups');
  const alertBox = (msg) => box.prepend(PC.el('div', { class: 'err', text: msg }));
  const month = (iso) => new Date(iso).toLocaleDateString('en-US', { month: 'long', year: 'numeric' });
  const selbar = () => {
    $('selbar').hidden = !picked.size;
    $('sel-count').textContent = `${picked.size} selected`;
    $('sel-archive').hidden = view === 'archive';
    $('sel-restore').hidden = view !== 'archive';
  };
  let shown = [];
  const draw = () => {
    box.replaceChildren();
    if (!shown.length) {
      const msg = q || tag ? 'No record here matches that.' : view === 'archive' ? 'The archive is empty.'
        : here ? 'No records in this folder yet. Write a brief here, or move records in from another folder.'
          : 'No decision records yet. Write a brief to convene the council.';
      box.append(PC.el('div', { class: 'empty', text: msg }));
      return;
    }
    let group = null;
    let list = null;
    for (const r of shown) {
      const m = month(r.created_at);
      if (m !== group) {
        group = m;
        list = PC.el('div', { class: 'list' });
        box.append(PC.el('section', {}, PC.el('h2', { class: 'month', text: m }), list));
      }
      const check = PC.el('input', { type: 'checkbox', 'aria-label': 'Select record', checked: picked.has(r.id),
        onchange: (e) => { if (e.target.checked) picked.add(r.id); else picked.delete(r.id); selbar(); } });
      const leans = PC.el('span', { class: 'leans', 'aria-label': `${r.leans.filter((l) => l === 'agree').length} of ${r.seats} seats agree` });
      for (let i = 0; i < Math.max(r.seats, r.leans.length); i++) leans.append(PC.el('span', { class: r.leans[i] ? 'lean-' + r.leans[i] : '' }));
      const where = (here ? r.folder_id !== here.id : view !== 'unfiled') ? PC.el('span', { class: 'where', text: r.folder_path }) : null;
      list.append(PC.el('div', { class: 'rec' }, check,
        PC.el('a', { class: 'txt', href: '/records/' + r.id },
          PC.el('span', { class: 'verdict', text: r.verdict || (r.status === 'complete' ? 'Record without a verdict' : `Council run, ${r.status}`) }),
          PC.el('span', { class: 'brief', text: r.brief || '' }), where),
        PC.el('span', { class: 'chips' }, r.tags.map((t) => PC.el('span', { class: 'chip', text: t }))),
        leans,
        PC.el('span', { class: 'meta' }, PC.when(r.created_at), PC.el('br'), `${PC.money(r.cost_usd)} · ${PC.secs(r.duration_ms)}`)));
    }
  };
  const load = async (more = false) => {
    if (!more) { offset = 0; shown = []; }
    const p = new URLSearchParams({ folder: view, limit: '50', offset: String(offset) });
    if (tag) p.set('tag', tag);
    if (q) p.set('q', q);
    try {
      const got = await PC.api('/api/runs?' + p);
      shown = shown.concat(got.runs);
      offset += got.runs.length;
      $('more').hidden = !got.more;
      draw();
    } catch (e) {
      box.replaceChildren(PC.el('div', { class: 'err', text: 'Could not load the records: ' + e.message }));
    }
  };
  await load();
  $('more').addEventListener('click', () => load(true));
  let timer = null;
  $('search').addEventListener('input', (e) => {
    clearTimeout(timer);
    timer = setTimeout(() => { q = e.target.value.trim(); load(); }, 250);
  });

  const after = async (changed) => {
    if (!changed) return;
    picked.clear(); selbar();
    lib = await PC.lib.load();
    location.reload();
  };
  $('sel-move').addEventListener('click', async () => after(await PC.lib.move(lib, [...picked], here ? here.id : null)));
  $('sel-clear').addEventListener('click', () => { picked.clear(); selbar(); draw(); });
  const archive = async (on) => {
    try { await PC.send('PATCH', '/api/runs', { ids: [...picked], archived: on }); after(true); } catch (e) { alertBox(e.message); }
  };
  $('sel-archive').addEventListener('click', () => archive(true));
  $('sel-restore').addEventListener('click', () => archive(false));

  // saved briefs in this folder (yours only)
  try {
    const d = (await PC.api('/api/drafts' + (here ? '?folder=' + here.id : ''))).drafts.filter((x) => here || !x.folder_id || view === 'all');
    if (d.length && view !== 'archive') {
      $('drafts').hidden = false;
      $('drafts-text').textContent = `${here ? 'Saved briefs in this folder' : 'Your saved briefs'}: ${d.length} draft${d.length === 1 ? '' : 's'}, not yet convened`;
      $('drafts-open').href = here ? '/new?folder=' + here.id + '#drafts' : '/new#drafts';
    }
  } catch (e) { /* drafts are a convenience; the records still show */ }
});
