// Home: a greeting with this month's totals, a quick brief, the latest records, and the folders as
// a stack of real folders (the most recently used in front), then every folder.
'use strict';

document.addEventListener('DOMContentLoaded', async () => {
  const $ = (id) => document.getElementById(id);
  // addresses from before Phase 7.0 still work
  const old = new URLSearchParams(location.search);
  if (old.get('followup')) { location.replace('/new?followup=' + encodeURIComponent(old.get('followup'))); return; }
  if (old.get('folder') || old.get('tag')) {
    const t = old.get('tag') ? '?tag=' + encodeURIComponent(old.get('tag')) : '';
    location.replace('/folders/' + encodeURIComponent(old.get('folder') || 'all') + t);
    return;
  }

  const now = new Date();
  $('today').textContent = now.toLocaleDateString('en-US', { weekday: 'long', month: 'long', day: 'numeric' });
  const part = now.getHours() < 12 ? 'Good morning' : now.getHours() < 18 ? 'Good afternoon' : 'Good evening';
  $('hello').textContent = part + '.';
  document.addEventListener('pc:me', (e) => {
    const first = (e.detail.name || e.detail.username || '').split(/\s+/)[0];
    if (first) $('hello').textContent = `${part}, ${first}.`;
  });

  let lib;
  try { lib = await PC.lib.load(); } catch (e) {
    $('error').hidden = false; $('error').textContent = 'Could not load your folders: ' + e.message; return;
  }
  const total = lib.seats.length;
  const allRoles = lib.seats.map((s) => s.role);
  const rulesOf = (id) => (id && lib.byId.has(id) ? lib.byId.get(id).rules : { seats: allRoles, zero_retention: false, limited: false });

  // totals
  const runs = lib.month.runs;
  let drafts = [];
  try { drafts = (await PC.api('/api/drafts')).drafts; } catch (e) { /* drafts are optional */ }
  const n = (k, one, many) => `${k === 0 ? 'No' : k} ${k === 1 ? one : many}`;
  $('sum').textContent = `${n(runs, 'decision', 'decisions')} this month for ${PC.money(lib.month.cost).replace(/(\.\d\d)\d+$/, '$1')}.`
    + (drafts.length ? ` ${n(drafts.length, 'saved brief is', 'saved briefs are')} waiting.` : '');

  // quick brief
  const sel = $('ask-folder');
  for (const f of lib.folders.filter((x) => x.can_file && lib.live(x))) sel.append(PC.el('option', { value: f.id, text: f.rules.path }));
  const seatsNote = () => {
    const r = rulesOf(sel.value);
    $('ask-seats').textContent = `${r.seats.length} of ${total} seats`;
  };
  sel.addEventListener('change', seatsNote);
  seatsNote();
  const text = $('ask-text');
  const convene = () => {
    const brief = text.value.trim();
    if (!brief) { text.focus(); return; }
    sessionStorage.setItem('pc-brief', JSON.stringify({ brief, followUpOf: null, folder_id: sel.value || null, tags: [] }));
    location.href = '/run';
  };
  $('ask').addEventListener('submit', (e) => { e.preventDefault(); convene(); });
  text.addEventListener('keydown', (e) => { if (e.key === 'Enter' && (e.metaKey || e.ctrlKey)) { e.preventDefault(); convene(); } });

  // latest records
  try {
    const recent = (await PC.api('/api/runs?folder=all&limit=3')).runs;
    if (recent.length) {
      $('recent-box').hidden = false;
      $('recent').replaceChildren(...recent.map((r) => {
        const sw = PC.paint(PC.el('span', { class: 'swatch' }), PC.lib.colorOf(lib, r.folder_id));
        const agree = r.leans.filter((l) => l === 'agree').length;
        return PC.el('a', { class: 'rrow', href: '/records/' + r.id }, sw,
          PC.el('span', { class: 'tx' },
            PC.el('span', { class: 't', text: r.verdict || r.brief || 'Council run' }),
            PC.el('span', { class: 'w', text: `${r.folder_path} · ${PC.when(r.created_at)}` })),
          PC.el('span', { class: 'a', text: r.leans.length ? `${agree}/${r.leans.length}` : '' }));
      }));
    }
  } catch (e) { /* the folders still show */ }

  // the stack: the four most recently used top-level folders, the latest in front
  const tops = lib.folders.filter((f) => f.depth === 0 && lib.live(f))
    .sort((a, b) => ((b.latest && b.latest.at) || '').localeCompare((a.latest && a.latest.at) || '') || b.total - a.total);
  const stack = $('stack');
  const rulesText = (f) => (f.rules.zero_retention ? 'Zero-retention seats only' : f.rules.limited ? `${f.rules.seats.length} of ${total} seats`
    : f.visibility === 'shared' ? 'Shared with every member' : 'Private');
  const tab = (f) => PC.el('span', { class: 'tab' }, f.visibility === 'private' ? PC.el('span', { class: 'lockic', 'aria-hidden': 'true' }) : null, f.name);
  const label = (f) => `${f.name}, ${f.total} record${f.total === 1 ? '' : 's'}${f.visibility === 'private' ? ', private' : ''}${f.rules.zero_retention ? ', zero-retention seats only' : ''}`;
  if (!tops.length) {
    stack.append(PC.el('a', { class: 'stack-empty', href: '/folders/new/settings' },
      PC.el('b', { text: 'Make your first folder' }),
      PC.el('span', { class: 'quiet', text: 'Folders keep decisions together, and can limit which seats read them.' })));
  }
  tops.slice(0, 4).forEach((f, i) => {
    const card = PC.paint(PC.el('a', { class: `fold s${i}`, href: '/folders/' + f.id, 'aria-label': label(f) }, tab(f)), f.color);
    if (i === 0) {
      const allowed = new Set(f.rules.seats);
      card.append(
        PC.el('span', { class: 'fhead' }, PC.el('b', { text: rulesText(f) }), PC.el('span', { class: 'arrow', 'aria-hidden': 'true' })),
        PC.el('span', { class: 'tiles' },
          PC.el('span', { class: 'tile' }, PC.el('span', { class: 'k', text: 'Latest verdict' }),
            PC.el('span', { class: 'verd', text: (f.latest && f.latest.verdict) || 'No records yet' })),
          PC.el('span', { class: 'tile blue' }, PC.el('span', { class: 'head' }, PC.el('span', { class: 'k', text: 'Seats' }), PC.ring(lib.seats, allowed, 24)),
            PC.el('span', { class: 'v', text: `${allowed.size} / ${total}` })),
          PC.el('span', { class: 'tile cream' }, PC.el('span', { class: 'k', text: 'This month' }),
            PC.el('span', { class: 'v', text: PC.money(f.month_cost).replace(/(\.\d\d)\d+$/, '$1') })),
          PC.el('span', { class: 'tile' }, PC.el('span', { class: 'k', text: 'Records' }), PC.el('span', { class: 'v', text: String(f.total) }))));
    } else {
      card.append(PC.el('span', { class: 'fhead' }, `${f.total} record${f.total === 1 ? '' : 's'} · ${f.visibility}`, PC.el('span', { 'aria-hidden': 'true', text: '↗' })));
      if (f.latest && f.latest.verdict) {
        card.append(i === 2
          ? PC.el('span', { class: 'paper p1' }, PC.el('b', { text: f.latest.verdict }), PC.when(f.latest.at))
          : PC.el('span', { class: 'minicard' }, PC.el('b', { text: f.latest.verdict }), PC.when(f.latest.at)));
      }
    }
    stack.append(card);
  });

  // every folder
  const mini = (href, name, count, color, extra) => PC.paint(PC.el('a', { class: 'mini' + (extra || ''), href }, PC.el('b', { text: name }), PC.el('span', { text: String(count) })), color);
  $('minis').replaceChildren(
    ...tops.map((f) => mini('/folders/' + f.id, f.name, f.total, f.color)),
    mini('/folders/unfiled', 'Unfiled', lib.unfiled, 'unfiled', ' unfiled'),
    mini('/folders/archive', 'Archive', lib.archived, 'archive'),
    PC.el('a', { class: 'mini new', href: '/folders/new/settings', text: '+ New folder' }));
});
