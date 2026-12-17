// Folders, tags and archive, shared by the records page, the record page and the brief page:
// loading the folder tree, folder badges, and the "move and tag" dialog.
'use strict';

PC.lib = {};

PC.lib.load = async () => {
  const lib = await PC.api('/api/library');
  lib.byId = new Map(lib.folders.map((f) => [f.id, f]));
  lib.children = new Map();
  for (const f of lib.folders) {
    const k = f.parent_id || '';
    if (!lib.children.has(k)) lib.children.set(k, []);
    lib.children.get(k).push(f);
  }
  lib.path = (id) => (id && lib.byId.has(id) ? lib.byId.get(id).rules.path : 'Unfiled');
  lib.live = (f) => !f.archived && !f.archived_above;
  return lib;
};

// The small badges that say who sees a folder and which seats may read its briefs.
PC.lib.badges = (lib, f) => {
  const out = [];
  const total = lib.seats.length;
  if (f.visibility === 'private') out.push(PC.el('span', { class: 'badge private', text: 'Private · ' + (f.mine ? 'you' : f.owner.replace(/^web:/, '')) }));
  else out.push(PC.el('span', { class: 'badge', text: 'Shared with every member' }));
  const n = f.rules.seats.length;
  if (f.rules.zero_retention) out.push(PC.el('span', { class: 'badge zero', text: `Zero-retention seats only (${n} of ${total})` }));
  else if (f.rules.limited) out.push(PC.el('span', { class: 'badge zero', text: `${n} of ${total} seats` }));
  if (f.rules.confidential) out.push(PC.el('span', { class: 'badge conf', text: 'Confidential' }));
  if (f.archived || f.archived_above) out.push(PC.el('span', { class: 'badge', text: 'Archived' }));
  return out;
};

PC.lib.short = (lib, f) => {
  if (f.rules.zero_retention) return PC.el('span', { class: 'badge zero small', text: 'zero-retention only' });
  if (f.rules.limited) return PC.el('span', { class: 'badge zero small', text: `${f.rules.seats.length} of ${lib.seats.length} seats` });
  return PC.el('span', { class: 'quiet small', text: f.visibility });
};

// A tag box: chips plus a text field; Enter or a comma adds a tag. Returns { el, tags() }.
PC.lib.tagBox = (initial = []) => {
  const tags = [...initial];
  const box = PC.el('div', { class: 'tagbox' });
  const input = PC.el('input', { type: 'text', placeholder: 'add a tag', 'aria-label': 'Add a tag', maxlength: '32' });
  const draw = () => {
    box.replaceChildren(...tags.map((t, i) => PC.el('span', { class: 'chip' }, t,
      PC.el('button', { type: 'button', class: 'x', 'aria-label': 'Remove tag ' + t, text: '×', onclick: () => { tags.splice(i, 1); draw(); input.focus(); } }))), input);
  };
  const add = () => {
    const t = input.value.replace(/,/g, ' ').trim();
    if (t && !tags.some((x) => x.toLowerCase() === t.toLowerCase()) && tags.length < 12) tags.push(t);
    input.value = '';
    draw();
    input.focus();
  };
  input.addEventListener('keydown', (e) => {
    if (e.key === 'Enter' || e.key === ',') { e.preventDefault(); add(); }
    else if (e.key === 'Backspace' && !input.value && tags.length) { tags.pop(); draw(); input.focus(); }
  });
  input.addEventListener('blur', () => { if (input.value.trim()) add(); });
  draw();
  return {
    el: box,
    tags: () => { if (input.value.trim()) add(); return [...tags]; },
    set: (list) => { tags.splice(0, tags.length, ...list.slice(0, 12)); draw(); },
  };
};

// The move-and-tag dialog for one or more records. here: the folder being looked at (new
// folders made from the dialog go inside it). Resolves true when something changed.
PC.lib.move = (lib, ids, here) => new Promise((resolve) => {
  const n = ids.length;
  const noun = n === 1 ? 'record' : 'records';
  let chosen;          // undefined: not moving; null: Unfiled; string: a folder id
  const parent = here && lib.byId.has(here) && lib.byId.get(here).can_file && lib.live(lib.byId.get(here)) ? lib.byId.get(here) : null;
  const find = PC.el('input', { type: 'text', 'aria-label': 'Find a folder', placeholder: 'type part of a name' });
  const list = PC.el('div', { class: 'picker', role: 'listbox', 'aria-label': 'Folders' });
  const tagBox = PC.lib.tagBox();
  const err = PC.el('div', { class: 'err', hidden: true });
  const go = PC.el('button', { type: 'button', class: 'btn blue' });
  const dlg = PC.el('dialog', { class: 'dlg', 'aria-label': `Move ${n} ${noun}` },
    PC.el('h2', { text: `Move ${n} ${noun}` }),
    PC.el('p', { class: 'sub', text: 'Their rules follow the folder they move into. Leave the folder alone to only add tags.' }),
    PC.el('label', { class: 'findbox' }, 'Find a folder', find),
    list,
    PC.el('div', { class: 'label', text: 'add tags' }),
    tagBox.el,
    err,
    PC.el('div', { class: 'dlg-foot' },
      PC.el('button', { type: 'button', class: 'btn plain', text: 'Archive instead', onclick: () => act({ archived: true }) }),
      PC.el('div', { class: 'row' },
        PC.el('button', { type: 'button', class: 'btn', text: 'Cancel', onclick: () => dlg.close() }),
        go)));
  const label = () => { go.textContent = chosen === undefined ? 'Add tags' : `Move ${n} ${noun}`; };
  const options = () => {
    const q = find.value.trim().toLowerCase();
    const opts = [{ id: null, path: 'Unfiled', badge: PC.el('span', { class: 'quiet small', text: 'everyone' }) }]
      .concat(lib.folders.filter((f) => f.can_file && lib.live(f)).map((f) => ({ id: f.id, path: f.rules.path, f, badge: PC.lib.short(lib, f) })))
      .filter((o) => !q || o.path.toLowerCase().includes(q));
    list.replaceChildren(...opts.slice(0, 40).map((o) => {
      const parts = o.path.split(' › ');
      const b = PC.el('button', { type: 'button', role: 'option', 'aria-selected': String(chosen === o.id),
        onclick: () => { chosen = chosen === o.id ? undefined : o.id; options(); label(); } },
      PC.el('span', {}, parts.length > 1 ? parts.slice(0, -1).join(' › ') + ' › ' : '', PC.el('strong', { text: parts[parts.length - 1] })), o.badge);
      return b;
    }));
    const name = find.value.trim();
    if (name && !opts.some((o) => o.path.split(' › ').pop().toLowerCase() === name.toLowerCase())) {
      list.append(PC.el('button', { type: 'button', class: 'make', text: `New folder "${name}" ${parent ? 'inside ' + parent.name : 'at the top level'}`,
        onclick: async () => {
          try {
            const made = await PC.send('POST', '/api/folders', { name, parent_id: parent ? parent.id : null, visibility: parent ? parent.visibility : 'private' });
            Object.assign(lib, await PC.lib.load());
            chosen = made.id; find.value = ''; options(); label();
          } catch (e) { err.hidden = false; err.textContent = 'Could not make the folder: ' + e.message; }
        } }));
    }
  };
  const act = async (extra) => {
    const body = { ids, ...extra };
    if (!('archived' in extra)) {
      if (chosen !== undefined) body.folder_id = chosen;
      const add = tagBox.tags();
      if (add.length) body.add_tags = add;
      if (chosen === undefined && !add.length) { dlg.close(); return; }
    }
    try {
      await PC.send('PATCH', '/api/runs', body);
      changed = true;
      dlg.close();
    } catch (e) { err.hidden = false; err.textContent = e.message; }
  };
  let changed = false;
  go.addEventListener('click', () => act({}));
  find.addEventListener('input', options);
  dlg.addEventListener('close', () => { dlg.remove(); resolve(changed); });
  options(); label();
  document.body.append(dlg);
  dlg.showModal();
  find.focus();
});

// A change sent to the server: JSON in and out, from this page only.
PC.send = (method, path, body) => PC.api(path, {
  method, headers: { 'Content-Type': 'application/json' }, body: body === undefined ? undefined : JSON.stringify(body),
});
