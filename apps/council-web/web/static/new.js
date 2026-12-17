// New brief (dark): write the brief, choose where it is filed (the folder's rules decide which seats
// read it, shown as a ring), add tags, then convene the council or save the brief as a draft.
'use strict';

document.addEventListener('DOMContentLoaded', async () => {
  const $ = (id) => document.getElementById(id);
  const params = new URLSearchParams(location.search);
  const followUpOf = params.get('followup');
  let draftId = params.get('draft');
  let folder = params.get('folder') || '';
  const text = $('brief-text');
  const tagBox = PC.lib.tagBox();
  $('tags-slot').append(tagBox.el);
  const err = (m) => { $('error').hidden = !m; $('error').textContent = m || ''; };
  $('back').addEventListener('click', () => PC.back(folder ? '/folders/' + folder : '/'));

  let lib;
  try { lib = await PC.lib.load(); } catch (e) { err('Could not load the folders: ' + e.message); return; }
  const total = lib.seats.length;
  const rulesOf = (fid) => (fid && lib.byId.has(fid) ? lib.byId.get(fid).rules : { seats: lib.seats.map((s) => s.role), zero_retention: false });
  const filable = lib.folders.filter((f) => f.can_file && lib.live(f));
  if (folder && !filable.some((f) => f.id === folder)) folder = '';

  const reads = (fid) => {
    const r = rulesOf(fid);
    const allowed = new Set(r.seats);
    $('ring').replaceChildren(PC.ring(lib.seats, allowed, 240, `${allowed.size} of ${total}`));
    const left = lib.seats.filter((s) => !allowed.has(s.role)).map((s) => s.role);
    $('reads-note').textContent = !left.length ? `All ${total} seats read it.`
      : `${left.join(' and ')} ${left.length === 1 ? 'is' : 'are'} left out by this folder's rules${r.zero_retention ? ' (zero-retention seats only)' : ''}, so ${left.length === 1 ? 'it never sees' : 'they never see'} the brief.`;
    $('convene').disabled = !allowed.size;
  };
  const crumb = () => {
    const c = [PC.el('a', { href: '/', text: 'Folders' })];
    if (folder && lib.byId.has(folder)) c.push(PC.el('span', { text: '›' }), PC.el('a', { href: '/folders/' + folder, text: lib.byId.get(folder).name }));
    c.push(PC.el('span', { text: '›' }), PC.el('span', { class: 'here', text: followUpOf ? 'Follow-up' : 'New brief' }));
    $('crumbs').replaceChildren(...c);
  };
  const pick = () => {
    const opts = [{ id: '', name: 'Unfiled', rule: 'every member', color: 'unfiled' }]
      .concat(filable.map((f) => ({ id: f.id, name: f.rules.path, color: f.color,
        rule: f.rules.zero_retention ? 'zero-retention' : f.rules.limited ? `${f.rules.seats.length} of ${total} seats` : f.visibility })));
    $('fpick').replaceChildren(...opts.map((o) => PC.paint(PC.el('button', { type: 'button', 'aria-pressed': String(o.id === folder),
      onclick: () => { folder = o.id; pick(); reads(folder); crumb(); } },
    PC.el('b', { text: o.name }), PC.el('span', { class: 'r', text: o.rule }), PC.el('span', { class: 'tick', 'aria-hidden': 'true', text: o.id === folder ? '✓' : '' })), o.color)));
  };

  if (followUpOf) {
    $('h1').textContent = 'Your follow-up for the council';
    text.placeholder = 'Your follow-up question for the council';
    $('save').hidden = true;
    $('follow-note').hidden = false;
    try {
      const rec = await PC.api('/api/runs/' + encodeURIComponent(followUpOf));
      folder = rec.folder_id || '';
      tagBox.set(rec.tags || []);
      $('follow-note').textContent = `A follow-up stays in its record's folder, under its rules: ${lib.path(rec.folder_id || null)}.`;
    } catch (e) { err('Could not load the earlier record: ' + e.message); }
    $('fpick').hidden = true;
  } else pick();
  reads(folder);
  crumb();

  // saved briefs
  const drafts = async () => {
    let list = [];
    try { list = (await PC.api('/api/drafts')).drafts; } catch (e) { return; }
    $('drafts').hidden = !list.length || Boolean(followUpOf);
    $('drafts-list').replaceChildren(...list.map((d) => PC.el('div', { class: 'dcard' },
      PC.el('b', { text: d.brief.split('\n')[0].slice(0, 140) }),
      PC.el('span', { text: `${lib.path(d.folder_id)} · ${PC.when(d.updated_at)}` }),
      PC.el('span', { class: 'row' },
        PC.el('button', { type: 'button', text: 'Open', onclick: () => { location.href = '/new?draft=' + d.id; } }),
        PC.el('button', { type: 'button', text: 'Delete', 'aria-label': 'Delete this draft',
          onclick: async () => { try { await PC.send('DELETE', '/api/drafts/' + d.id); if (d.id === draftId) draftId = null; drafts(); } catch (e) { err(e.message); } } })))));
    if (draftId) {
      const d = list.find((x) => x.id === draftId);
      if (d && !text.value) {
        text.value = d.brief;
        if (d.folder_id && filable.some((f) => f.id === d.folder_id)) { folder = d.folder_id; pick(); reads(folder); crumb(); }
        $('saved').hidden = false; $('saved').textContent = 'Editing a saved brief. Convening the council uses it up.';
      } else if (!d) draftId = null;
    }
  };
  await drafts();
  text.focus();

  $('save').addEventListener('click', async () => {
    err('');
    const brief = text.value.trim();
    if (!brief) { err('Write the brief first.'); return; }
    try {
      const r = await PC.send('POST', '/api/drafts', { id: draftId, brief, folder_id: folder || null });
      draftId = r.id;
      history.replaceState(null, '', '/new?draft=' + draftId);
      $('saved').hidden = false; $('saved').textContent = `Saved in ${lib.path(folder || null)}. Only you see your saved briefs.`;
      drafts();
    } catch (e) { err('Could not save the brief: ' + e.message); }
  });
  const convene = async () => {
    const brief = text.value.trim();
    if (!brief) { text.focus(); return; }
    if (draftId) { try { await PC.send('DELETE', '/api/drafts/' + draftId); } catch (x) { /* the run matters more */ } }
    sessionStorage.setItem('pc-brief', JSON.stringify({ brief, followUpOf, folder_id: folder || null, tags: tagBox.tags() }));
    location.href = '/run';
  };
  $('brief-form').addEventListener('submit', (e) => { e.preventDefault(); convene(); });
  text.addEventListener('keydown', (e) => { if (e.key === 'Enter' && (e.metaKey || e.ctrlKey)) { e.preventDefault(); convene(); } });
  PC.keys.Escape = () => PC.back(folder ? '/folders/' + folder : '/');
});
