// New brief: write it, pick the folder (its rules decide which seats may read it), add tags,
// then convene the council or save the brief as a draft for later.
'use strict';

document.addEventListener('DOMContentLoaded', async () => {
  const $ = (id) => document.getElementById(id);
  const params = new URLSearchParams(location.search);
  const followUpOf = params.get('followup');
  let draftId = params.get('draft');
  const text = $('brief-text');
  const sel = $('folder');
  const tagBox = PC.lib.tagBox();
  $('tags-slot').append(tagBox.el);
  const err = (m) => { $('error').hidden = !m; $('error').textContent = m || ''; };

  let lib;
  try { lib = await PC.lib.load(); } catch (e) { err('Could not load the folders: ' + e.message); return; }
  for (const f of lib.folders.filter((x) => x.can_file && lib.live(x))) {
    sel.append(PC.el('option', { value: f.id, text: f.rules.path }));
  }
  let folder = params.get('folder') || '';
  let followFolder = null;

  const reads = (rules) => {
    const allowed = new Set(rules.seats);
    $('reads').replaceChildren(...lib.seats.map((s) => {
      const chip = PC.el('span', { class: 'seat-chip' + (allowed.has(s.role) ? '' : ' off'), title: allowed.has(s.role) ? `${s.model} · keeps ${s.keeps}` : 'Not allowed in this folder' },
        PC.el('span', { class: 'dot' }), s.role);
      chip.querySelector('.dot').style.background = s.color || '#8B9BB4';
      return chip;
    }));
    const n = allowed.size;
    $('reads-note').textContent = n === lib.seats.length ? `All ${n} seats will read this brief`
      : `${n} of ${lib.seats.length} seats will read this brief${rules.zero_retention ? ' (zero-retention seats only)' : ''}; the others never see it`;
    $('convene').disabled = !n;
  };
  const rulesOf = (id) => (id && lib.byId.has(id) ? lib.byId.get(id).rules : { seats: lib.seats.map((s) => s.role), zero_retention: false });

  if (followUpOf) {
    $('follow-note').hidden = false;
    $('h1').textContent = 'Your follow-up for the council';
    text.placeholder = 'Your follow-up question for the council';
    $('folder-field').hidden = true; $('follow-field').hidden = false;
    $('save').hidden = true;
    try {
      const rec = await PC.api('/api/runs/' + encodeURIComponent(followUpOf));
      followFolder = rec.folder_id || null;
      $('follow-folder').textContent = lib.path(followFolder);
      tagBox.set(rec.tags || []);
    } catch (e) { err('Could not load the earlier record: ' + e.message); }
    reads(rulesOf(followFolder));
  } else {
    if (folder && ![...sel.options].some((o) => o.value === folder)) folder = '';
    sel.value = folder;
    reads(rulesOf(folder));
    sel.addEventListener('change', () => { folder = sel.value; reads(rulesOf(folder)); });
  }

  // saved briefs
  const drafts = async () => {
    let list = [];
    try { list = (await PC.api('/api/drafts')).drafts; } catch (e) { return; }
    $('drafts').hidden = !list.length;
    $('drafts-list').replaceChildren(...list.map((d) => PC.el('div', { class: 'rec' },
      PC.el('a', { class: 'txt', href: '/new?draft=' + d.id },
        PC.el('span', { class: 'verdict', text: d.brief.split('\n')[0].slice(0, 140) }),
        PC.el('span', { class: 'where', text: lib.path(d.folder_id) })),
      PC.el('span', { class: 'meta', text: PC.when(d.updated_at) }),
      PC.el('button', { type: 'button', class: 'btn small plain', text: 'Delete', 'aria-label': 'Delete this draft',
        onclick: async () => { try { await PC.send('DELETE', '/api/drafts/' + d.id); if (d.id === draftId) draftId = null; drafts(); } catch (e) { err(e.message); } } }))));
    if (draftId) {
      const d = list.find((x) => x.id === draftId);
      if (d) {
        text.value = d.brief;
        if (d.folder_id && [...sel.options].some((o) => o.value === d.folder_id)) { sel.value = folder = d.folder_id; reads(rulesOf(folder)); }
        $('saved').hidden = false; $('saved').textContent = 'Editing a saved brief. Convening the council uses it up.';
      } else draftId = null;
    }
  };
  await drafts();
  if (location.hash === '#drafts' && !$('drafts').hidden) $('drafts').scrollIntoView();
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

  $('brief-form').addEventListener('submit', async (e) => {
    e.preventDefault();
    const brief = text.value.trim();
    if (!brief) return;
    if (draftId) { try { await PC.send('DELETE', '/api/drafts/' + draftId); } catch (x) { /* the run matters more */ } }
    sessionStorage.setItem('pc-brief', JSON.stringify({
      brief, followUpOf, folder_id: followUpOf ? followFolder : (folder || null), tags: tagBox.tags(),
    }));
    location.href = '/run';
  });
});
