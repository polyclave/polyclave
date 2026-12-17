// Folder settings (and a new folder): name, place, who sees it, which seats may read its
// briefs, confidential, archive. Only the folder's owner changes these.
'use strict';

document.addEventListener('DOMContentLoaded', async () => {
  const $ = (id) => document.getElementById(id);
  const fid = location.pathname.split('/')[2];
  const isNew = fid === 'new';
  const err = (m) => { $('error').hidden = !m; $('error').textContent = m || ''; };
  let lib;
  try { lib = await PC.lib.load(); } catch (e) { err('Could not load the folders: ' + e.message); return; }
  const f = isNew ? null : lib.byId.get(fid);
  if (!isNew && !f) { $('h1').textContent = 'Folder not found'; $('form').hidden = true; return; }

  // where it can live: any folder you can file in, but not inside itself
  const inside = (x) => f && (x.id === f.id || x.rules.path.startsWith(f.rules.path + ' › '));
  for (const x of lib.folders.filter((y) => y.can_file && lib.live(y) && !inside(y))) {
    $('parent').append(PC.el('option', { value: x.id, text: x.rules.path }));
  }
  const params = new URLSearchParams(location.search);
  const parentOf = () => $('parent').value || null;
  if (isNew) {
    $('h1').textContent = 'New folder';
    $('submit').textContent = 'Create folder';
    const p = params.get('parent');
    if (p && [...$('parent').options].some((o) => o.value === p)) $('parent').value = p;
    $('cancel').href = p ? '/folders/' + p : '/';
    if (p && lib.byId.has(p)) document.querySelector(`input[name=vis][value=${lib.byId.get(p).visibility}]`).checked = true;
  } else {
    $('crumb').textContent = f.rules.path + ' › settings';
    $('name').value = f.name;
    $('parent').value = f.parent_id || '';
    document.querySelector(`input[name=vis][value=${f.visibility}]`).checked = true;
    $('zero').checked = f.zero_retention;
    $('confidential').checked = f.confidential;
    $('cancel').href = '/folders/' + f.id;
    $('archive-sec').hidden = false;
    if (f.archived) {
      $('archive-title').textContent = 'This folder is archived';
      $('archive-text').textContent = 'Restore it to bring it back to the folder list with everything inside.';
      $('archive').textContent = 'Restore folder';
    }
  }
  const owner = isNew || f.mine;
  if (!owner) {
    $('readonly').hidden = false;
    $('readonly').textContent = `Only the folder's owner, ${f.owner.replace(/^web:/, '')}, changes these settings.`;
    $('form').querySelectorAll('input,select,button').forEach((el) => { el.disabled = true; });
    $('submit').hidden = true; $('cancel').textContent = 'Back';
  }

  // color: one of the set built on the seat colors
  let color = f ? f.color : (params.get('parent') && lib.byId.has(params.get('parent')) ? lib.byId.get(params.get('parent')).color : 'cobalt');
  const drawColors = () => $('colors').replaceChildren(...lib.colors.map((c) => PC.paint(PC.el('button', {
    type: 'button', class: 'colorpick', 'aria-label': c, 'aria-pressed': String(c === color), title: c,
    disabled: !owner, onclick: () => { color = c; drawColors(); } }), c)));
  drawColors();

  // seats: what the folders above allow, then this folder's own choice
  const own = new Set(f && f.seats ? f.seats : lib.seats.map((s) => s.role));
  const boxes = new Map();
  for (const s of lib.seats) {
    const box = PC.el('input', { type: 'checkbox', checked: own.has(s.role) });
    const dot = PC.el('span', { class: 'dot' });
    dot.style.background = s.color || '#8B9BB4';
    const why = PC.el('span', { class: 'why' });
    const label = PC.el('label', { class: 'seat-opt' }, box, dot,
      PC.el('span', { class: 'who-seat' }, PC.el('strong', { text: s.role }), ' ', PC.el('span', { class: 'quiet', text: s.model })),
      PC.el('span', { class: 'keeps-tag ' + PC.keepsClass(s.keeps), text: 'keeps ' + (s.keeps || 'unknown') }), why);
    boxes.set(s.role, { s, box, label, why });
  }
  $('seats').append(...[...boxes.values()].map((b) => b.label));
  const above = () => {
    const p = parentOf();
    return p && lib.byId.has(p) ? lib.byId.get(p).rules : null;
  };
  const sync = () => {
    const up = above();
    const allowedUp = new Set(up ? up.seats : lib.seats.map((s) => s.role));
    const zero = $('zero').checked || (up && up.zero_retention);
    if (up && up.zero_retention) { $('zero').checked = true; $('zero').disabled = true; } else if (owner) $('zero').disabled = false;
    for (const { s, box, label, why } of boxes.values()) {
      const blocked = !allowedUp.has(s.role) ? 'not allowed by ' + up.path : zero && s.keeps !== 'nothing' ? 'keeps data' : '';
      box.disabled = !owner || Boolean(blocked);
      label.classList.toggle('off', Boolean(blocked));
      why.textContent = blocked;
    }
    $('inherit').hidden = !up || !up.limited;
    if (up && up.limited) $('inherit').textContent = `${up.path} allows ${up.seats.length} of ${lib.seats.length} seats; this folder can only narrow that.`;
  };
  $('zero').addEventListener('change', sync);
  $('parent').addEventListener('change', sync);
  sync();

  $('archive').addEventListener('click', async () => {
    err('');
    try {
      await PC.send('PATCH', '/api/folders/' + f.id, { archived: !f.archived });
      location.href = f.archived ? '/folders/' + f.id : '/folders/archive';
    } catch (e) { err(e.message); }
  });

  $('form').addEventListener('submit', async (e) => {
    e.preventDefault();
    err('');
    const chosen = [...boxes.values()].filter((b) => b.box.checked && !b.box.disabled).map((b) => b.s.role);
    const own = [...boxes.values()].filter((b) => b.box.checked).map((b) => b.s.role);
    if (!chosen.length) { err('Allow at least one seat, or no brief can be convened in this folder.'); return; }
    const body = {
      name: $('name').value,
      parent_id: parentOf(),
      visibility: document.querySelector('input[name=vis]:checked').value,
      // the folder's own list; the folders above and zero-retention narrow it further
      seats: own.length === lib.seats.length ? null : own,
      // when a folder above already requires zero-retention, keep this folder's own setting as it was
      zero_retention: above() && above().zero_retention ? Boolean(f && f.zero_retention) : $('zero').checked,
      confidential: $('confidential').checked,
      color,
    };
    $('submit').disabled = true;
    try {
      const r = isNew ? await PC.send('POST', '/api/folders', body) : await PC.send('PATCH', '/api/folders/' + f.id, body);
      location.href = '/folders/' + r.id;
    } catch (x) { err(x.message); $('submit').disabled = false; }
  });
});
