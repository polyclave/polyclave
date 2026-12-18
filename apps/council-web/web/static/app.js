// Shared by every page of the council front end: the signed-in person, safe Markdown for
// answers, and small helpers. No outside scripts; text from the models is escaped, never
// inserted as HTML.
'use strict';

const PC = {};

PC.esc = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));

PC.el = (tag, attrs = {}, ...kids) => {
  const e = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (v === null || v === undefined || v === false) continue;
    if (k === 'class') e.className = v;
    else if (k === 'text') e.textContent = v;
    else if (k.startsWith('on')) e.addEventListener(k.slice(2), v);
    else e.setAttribute(k, v === true ? '' : v);
  }
  for (const k of kids.flat()) if (k !== null && k !== undefined) e.append(k.nodeType ? k : document.createTextNode(k));
  return e;
};

// Markdown for model answers: paragraphs, headings, lists, tables, bold, italic, inline code.
// Everything is escaped first; links and HTML are shown as text.
PC.md = (src) => {
  const inline = (t) => PC.esc(t)
    .replace(/`([^`]+)`/g, '<code>$1</code>')
    .replace(/\*\*([^*]+)\*\*/g, '<strong>$1</strong>')
    .replace(/(^|[\s(])\*([^*\s][^*]*)\*/g, '$1<em>$2</em>')
    .replace(/(^|[\s(])_([^_\s][^_]*)_/g, '$1<em>$2</em>');
  const lines = String(src ?? '').replace(/\r/g, '').split('\n');
  const out = [];
  let i = 0;
  while (i < lines.length) {
    const line = lines[i];
    if (!line.trim()) { i++; continue; }
    let m;
    if ((m = line.match(/^(#{1,6})\s+(.*)$/))) { out.push(`<h${m[1].length > 2 ? 4 : 3}>${inline(m[2])}</h${m[1].length > 2 ? 4 : 3}>`); i++; continue; }
    if (/^\s*\|.*\|\s*$/.test(line) && i + 1 < lines.length && /^\s*\|?\s*:?-{2,}/.test(lines[i + 1])) {
      const row = (l) => l.trim().replace(/^\||\|$/g, '').split('|').map((c) => c.trim());
      const head = row(line); i += 2;
      const body = [];
      while (i < lines.length && /^\s*\|.*\|\s*$/.test(lines[i])) body.push(row(lines[i++]));
      out.push('<table><thead><tr>' + head.map((c) => `<th>${inline(c)}</th>`).join('') + '</tr></thead><tbody>' +
        body.map((r) => '<tr>' + r.map((c) => `<td>${inline(c)}</td>`).join('') + '</tr>').join('') + '</tbody></table>');
      continue;
    }
    if (/^\s*([-*•]|\d+[.)])\s+/.test(line)) {
      const ordered = /^\s*\d+[.)]\s+/.test(line);
      const items = [];
      while (i < lines.length && /^\s*([-*•]|\d+[.)])\s+/.test(lines[i])) items.push(lines[i++].replace(/^\s*([-*•]|\d+[.)])\s+/, ''));
      out.push(`<${ordered ? 'ol' : 'ul'}>` + items.map((t) => `<li>${inline(t)}</li>`).join('') + `</${ordered ? 'ol' : 'ul'}>`);
      continue;
    }
    if (/^\s*(---+|\*\*\*+)\s*$/.test(line)) { i++; continue; }
    const para = [];
    while (i < lines.length && lines[i].trim() && !/^(#{1,6}\s|\s*([-*•]|\d+[.)])\s|\s*\|)/.test(lines[i])) para.push(lines[i++]);
    if (!para.length) para.push(lines[i++]);
    out.push(`<p>${inline(para.join(' '))}</p>`);
  }
  return out.join('');
};

PC.money = (n) => '$' + Number(n || 0).toFixed(4);
PC.secs = (ms) => Math.round((ms || 0) / 1000) + ' s';
PC.when = (iso) => {
  const d = new Date(iso);
  return d.toLocaleDateString('en-US', { month: 'short', day: 'numeric' }) + ' · ' +
    d.toLocaleTimeString('en-US', { hour: '2-digit', minute: '2-digit', hour12: false });
};

PC.api = async (path, opts = {}) => {
  const r = await fetch(path, { credentials: 'same-origin', ...opts });
  if (r.status === 401) { location.href = '/login?next=' + encodeURIComponent(location.pathname + location.search); throw new Error('signed out'); }
  if (!r.ok) {
    let detail = r.statusText;
    try { detail = (await r.json()).detail || detail; } catch (e) { /* keep the status text */ }
    throw new Error(detail);
  }
  return r.json();
};

PC.keepsClass = (k) => (k === 'nothing' ? 'ok' : k === 'unconfirmed' ? 'warn' : 'bad');

// Folder colors: the service keeps a name, the page draws it (Phase 7.0 look).
PC.colors = {
  cobalt: ['#2F5BEA', '#fff'], graphite: ['#151925', '#fff'], violet: ['#6E56CF', '#fff'], teal: ['#0E6F78', '#fff'],
  forest: ['#17663F', '#fff'], rose: ['#C23B52', '#fff'], amber: ['#9A6412', '#fff'], sand: ['#B9A98A', '#1b1a16'],
  unfiled: ['#ffffff', '#10131c'], archive: ['#d9dde6', '#3b4254'], all: ['#10131c', '#fff'],
};
// Paint an element in a folder's color: sets --fc (fill) and --fi (ink), no inline style attribute.
PC.paint = (el, name) => {
  const [fc, fi] = PC.colors[name] || PC.colors.cobalt;
  el.style.setProperty('--fc', fc);
  el.style.setProperty('--fi', fi);
  return el;
};

// Back: to the page the person came from on this site, else to the given parent page.
PC.back = (fallback) => {
  let same = false;
  try { same = document.referrer && new URL(document.referrer).origin === location.origin; } catch (e) { /* no referrer */ }
  if (same && history.length > 1) history.back();
  else location.href = fallback;
};

// The seat ring: one dot per seat around a circle; seats not allowed are drawn as dashed rings.
PC.ring = (seats, allowed, size = 24, center = null) => {
  const NS = 'http://www.w3.org/2000/svg';
  const svg = document.createElementNS(NS, 'svg');
  const big = size > 60;
  svg.setAttribute('width', size); svg.setAttribute('height', size);
  svg.setAttribute('viewBox', '0 0 100 100');
  svg.setAttribute('role', 'img');
  const on = seats.filter((s) => allowed.has(s.role));
  svg.setAttribute('aria-label', `${on.length} of ${seats.length} seats` + (on.length < seats.length ? '; not: ' + seats.filter((s) => !allowed.has(s.role)).map((s) => s.role).join(', ') : ''));
  const r = big ? 36 : 38;
  seats.forEach((s, k) => {
    const a = (-90 + (k * 360) / seats.length) * Math.PI / 180;
    const x = 50 + r * Math.cos(a), y = 50 + r * Math.sin(a);
    if (big && allowed.has(s.role)) {
      const l = document.createElementNS(NS, 'line');
      for (const [k2, v] of [['x1', 50], ['y1', 50], ['x2', x], ['y2', y], ['stroke', s.color || '#8B9BB4'], ['stroke-opacity', '.35'], ['stroke-width', '0.8']]) l.setAttribute(k2, v);
      svg.append(l);
    }
    const c = document.createElementNS(NS, 'circle');
    const tip = document.createElementNS(NS, 'title');
    tip.textContent = `${s.role} · ${s.model || ''}${allowed.has(s.role) ? '' : ' · not allowed here'}`;
    c.append(tip);
    c.setAttribute('cx', x.toFixed(1)); c.setAttribute('cy', y.toFixed(1)); c.setAttribute('r', big ? 7 : 10);
    if (allowed.has(s.role)) c.setAttribute('fill', s.color || '#8B9BB4');
    else { c.setAttribute('fill', 'none'); c.setAttribute('stroke', 'currentColor'); c.setAttribute('stroke-opacity', '.45'); c.setAttribute('stroke-width', '1.4'); c.setAttribute('stroke-dasharray', '3 3'); }
    svg.append(c);
  });
  if (center) {
    const c = document.createElementNS(NS, 'circle');
    c.setAttribute('cx', 50); c.setAttribute('cy', 50); c.setAttribute('r', 18); c.setAttribute('fill', '#178A4A');
    const t = document.createElementNS(NS, 'text');
    for (const [k2, v] of [['x', 50], ['y', 52], ['text-anchor', 'middle'], ['dominant-baseline', 'middle'], ['fill', '#fff'], ['font-size', 9.5], ['font-weight', 600]]) t.setAttribute(k2, v);
    t.textContent = center;
    svg.append(c, t);
  }
  return svg;
};

// A month heading for a date: "December 2026".
// Compact (Phase 7.2): the person chose it and the screen is wider than a phone.
PC.compact = () => Boolean(window.PCLook && window.PCLook.compact());
// "Dec 17 21:04", for lists
PC.stamp = (iso) => {
  const d = new Date(iso);
  return d.toLocaleDateString('en-US', { month: 'short', day: 'numeric' }) + ' '
    + d.toLocaleTimeString('en-US', { hour: '2-digit', minute: '2-digit', hour12: false });
};
// An SVG element (PC.el makes HTML ones).
PC.svg = (tag, attrs = {}, ...kids) => {
  const e = document.createElementNS('http://www.w3.org/2000/svg', tag);
  for (const [k, v] of Object.entries(attrs)) e.setAttribute(k, v);
  for (const k of kids) e.append(k);
  return e;
};
// The council as a small device: the seats around the clerk, each in its color, wired to the middle.
PC.councilMark = (seats, size = 96) => {
  const n = Math.max(1, seats.length);
  const svg = PC.svg('svg', { width: String(size), height: String(size), viewBox: '0 0 100 100', 'aria-hidden': 'true', class: 'cmark' });
  const wires = PC.svg('g', { class: 'wires' });
  const dots = [];
  seats.forEach((s, i) => {
    const a = -Math.PI / 2 + (2 * Math.PI * i) / n;
    const x = (50 + 38 * Math.cos(a)).toFixed(1), y = (50 + 38 * Math.sin(a)).toFixed(1);
    wires.append(PC.svg('path', { d: `M50 50L${x} ${y}` }));
    dots.push(PC.svg('circle', { cx: x, cy: y, r: '6.5', fill: s.color || '#8B9BB4', class: s.ok === false ? 'off' : '' }));
  });
  svg.append(PC.svg('circle', { cx: '50', cy: '50', r: '30', class: 'ring' }), wires, ...dots,
    PC.svg('rect', { x: '40', y: '40', width: '20', height: '20', rx: '4', class: 'core' }), PC.svg('circle', { cx: '50', cy: '50', r: '3', fill: '#178A4A' }));
  return svg;
};

PC.month = (iso) => new Date(iso).toLocaleDateString('en-US', { month: 'long', year: 'numeric' });
PC.dayBlock = (iso) => {
  const d = new Date(iso);
  return PC.el('span', { class: 'dayblock', 'aria-hidden': 'true' }, d.toLocaleDateString('en-US', { weekday: 'short' }),
    PC.el('b', { text: String(d.getDate()) }));
};

// Keyboard: / search, N new brief, G go to a folder, F follow-up, Esc back or clear, arrows next record.
// Never while typing in a field, and never with Ctrl, Alt or Cmd held.
PC.keys = {};
document.addEventListener('keydown', (e) => {
  if (e.defaultPrevented || e.ctrlKey || e.metaKey || e.altKey) return;
  const t = e.target;
  // a key meant for a dialog (Esc closes it) or the open account menu is not a page shortcut
  if (t && t.closest && t.closest('dialog')) return;
  const openMenu = document.querySelector('.who .menu:not([hidden])');
  if (openMenu && e.key === 'Escape') {
    openMenu.hidden = true;
    const b = document.getElementById('who');
    if (b) { b.setAttribute('aria-expanded', 'false'); b.focus(); }
    e.preventDefault();
    return;
  }
  const typing = t && (t.isContentEditable || /^(TEXTAREA|SELECT)$/.test(t.tagName)
    || (t.tagName === 'INPUT' && !/^(checkbox|radio|button|submit)$/.test(t.type)));
  if (typing) {
    if (e.key === 'Escape') t.blur();
    return;
  }
  if (document.querySelector('dialog[open]')) return;
  const k = e.key.length === 1 ? e.key.toLowerCase() : e.key;
  const run = PC.keys[k] || ({
    '/': () => { const s = document.querySelector('[data-search]') || document.getElementById('gsearch'); if (s) s.focus(); },
    n: () => { location.href = PC.newHref || '/new'; },
    g: () => { if (PC.lib && PC.lib.jump) PC.lib.jump(); },
    '?': () => PC.shortcuts(),
  })[k];
  if (run) { e.preventDefault(); run(e); }
});

// The keyboard shortcuts, in a dialog (the ? key, and the account menu).
PC.shortcuts = () => {
  const keys = [['/', 'Search records, folders and tags'], ['N', 'New brief'], ['G', 'Go to a folder'],
    ['F', 'Follow-up, on a record'], ['← →', 'Previous and next record'], ['J K', 'Move through a compact list of records'], ['Enter', 'Open the record picked in a compact list'], ['⌘↵', 'Convene the council, on a brief'],
    ['Esc', 'Back, or close'], ['?', 'These shortcuts']];
  const dlg = PC.el('dialog', { class: 'dlg keysdlg', 'aria-label': 'Keyboard shortcuts' },
    PC.el('h2', { text: 'Keyboard shortcuts' }),
    PC.el('p', { class: 'sub', text: 'Not while you type in a field.' }),
    PC.el('dl', {}, ...keys.flatMap(([k, t]) => [PC.el('dt', {}, PC.el('kbd', { text: k })), PC.el('dd', { text: t })])),
    PC.el('div', { class: 'dlg-foot' }, PC.el('span'), PC.el('button', { type: 'button', class: 'btn', text: 'Close', onclick: () => dlg.close() })));
  dlg.addEventListener('close', () => dlg.remove());
  document.body.append(dlg);
  dlg.showModal();
};

// Your saved councils (Phase 7.1): make one the default, rename or delete them. They are kept by
// the library, private to you; the brief page saves and applies them.
PC.councilsDialog = async () => {
  const SC = { one: 'One model', draft: 'Draft and check', focused: 'Focused council', full: 'Full council' };
  const list = PC.el('div', { class: 'clist' });
  const e = PC.el('p', { class: 'err', hidden: true });
  const fail = (x) => { e.hidden = false; e.textContent = x.message; };
  const draw = async () => {
    let cs = [];
    try { cs = (await PC.api('/api/councils')).councils; } catch (x) { fail(x); return; }
    list.replaceChildren(...(cs.length ? cs.map((c) => {
      const name = PC.el('input', { type: 'text', maxlength: '60', value: c.name, 'aria-label': 'Name of ' + c.name });
      return PC.el('div', { class: 'crow' },
        PC.el('span', { class: 'cinfo' }, name, PC.el('span', { class: 'mute', text: `${SC[c.scenario]} · ${c.seats.map((x) => x.model).join(', ')}` })),
        PC.el('span', { class: 'row' },
          PC.el('button', { type: 'button', class: 'btn2' + (c.default ? ' solid' : ''), text: c.default ? 'Default' : 'Make default',
            onclick: async () => { try { await PC.send('PATCH', '/api/councils/' + c.id, { default: !c.default }); draw(); } catch (x) { fail(x); } } }),
          PC.el('button', { type: 'button', class: 'btn2', text: 'Rename',
            onclick: async () => { try { await PC.send('PATCH', '/api/councils/' + c.id, { name: name.value }); draw(); } catch (x) { fail(x); } } }),
          PC.el('button', { type: 'button', class: 'btn2', text: 'Delete', 'aria-label': 'Delete ' + c.name,
            onclick: async () => { try { await PC.send('DELETE', '/api/councils/' + c.id); draw(); } catch (x) { fail(x); } } })));
    }) : [PC.el('p', { class: 'mute', text: 'None yet. On a new brief, pick how the council works and its models, then "+ Save this council".' })]));
  };
  const dlg = PC.el('dialog', { class: 'dlg councilsdlg', 'aria-label': 'Your saved councils' },
    PC.el('h2', { text: 'Your saved councils' }),
    PC.el('p', { class: 'sub', text: 'Only you see them. Your default council is where every new brief starts.' }),
    list, e,
    PC.el('div', { class: 'dlg-foot' }, PC.el('span'), PC.el('button', { type: 'button', class: 'btn', text: 'Close', onclick: () => dlg.close() })));
  // the brief page shows the councils too: tell it they may have changed
  dlg.addEventListener('close', () => { dlg.remove(); document.dispatchEvent(new CustomEvent('pc:councils')); });
  document.body.append(dlg);
  await draw();
  dlg.showModal();
};

// The person's look (Phase 7.2): density and theme. The page changes at once; the library keeps the
// choice so it follows the person to any computer. If saving fails, the page goes back.
PC.lookControls = () => {
  const html = document.documentElement;
  const why = PC.el('span', { class: 'why' });
  const say = () => {
    why.textContent = html.dataset.density === 'comfortable'
      ? 'Larger type and cards, as before. Phones always use this.'
      : 'Smaller headings and rows: more on one screen.';
  };
  const group = (key, label, options) => {
    const box = PC.el('div', { class: 'seg', role: 'radiogroup', 'aria-label': label });
    const mark = () => box.querySelectorAll('button').forEach((b) => b.setAttribute('aria-checked', String(b.dataset.v === html.dataset[key])));
    for (const [v, text] of options) {
      box.append(PC.el('button', { type: 'button', role: 'radio', 'data-v': v, onclick: async () => {
        const before = html.dataset[key];
        if (before === v) return;
        window.PCLook.set({ [key]: v }); mark(); say();
        try { await PC.api('/api/preferences', { method: 'PUT', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ [key]: v }) }); }
        catch (e) { window.PCLook.set({ [key]: before }); mark(); why.textContent = 'Not saved: ' + e.message; }
      } }, text));
    }
    mark();
    return PC.el('div', {}, PC.el('span', { class: 'k', text: label }), box);
  };
  say();
  return PC.el('div', { class: 'look' },
    group('density', 'Density', [['compact', 'Compact'], ['comfortable', 'Comfortable']]),
    group('theme', 'Theme', [['light', 'Light'], ['dark', 'Dark'], ['system', 'Match system']]),
    PC.el('div', {}, why));
};

// The account menu under the initials (Phase 7.1): who is signed in and how, their decisions,
// this month's cost and folders, when the session ends, their account page, shortcuts, sign-out.
PC.accountMenu = async (menu, me) => {
  const initials = (me.name || me.username).split(/\s+/).filter(Boolean).slice(0, 2).map((w) => w[0].toUpperCase()).join('') || '·';
  const nums = PC.el('div', { class: 'nums' },
    PC.el('div', {}, 'Decisions', PC.el('b', { id: 'acct-records', text: '…' })),
    PC.el('div', {}, 'This month', PC.el('b', { id: 'acct-month', text: '…' })),
    PC.el('div', {}, 'Folders', PC.el('b', { id: 'acct-folders', text: '…' })));
  const ends = new Date(me.session_ends);
  menu.className = 'menu acct';
  menu.setAttribute('aria-label', 'Account');
  menu.replaceChildren(
    PC.el('div', { class: 'me' }, PC.el('span', { class: 'av', 'aria-hidden': 'true', text: initials }),
      PC.el('span', { class: 'txt' }, PC.el('b', { text: me.name || me.username }), PC.el('span', { text: me.username + (me.email ? ' · ' + me.email : '') }))),
    PC.el('div', { class: 'chips' }, PC.el('span', { class: 'mem', text: 'Workspace member' }),
      me.admin ? PC.el('span', { class: 'adm', text: 'Platform administrator' }) : null,
      me.passkey ? PC.el('span', { text: 'Signed in with a passkey' }) : null),
    nums,
    window.PCLook && document.documentElement.dataset.theme ? PC.lookControls() : null,
    PC.el('div', { class: 'line' }, PC.el('span', { text: 'Your default council' }), PC.el('b', { id: 'acct-default', text: '…' })),
    PC.el('div', { class: 'line' }, PC.el('span', { text: 'Session ends' }),
      PC.el('b', { text: `${ends.toLocaleTimeString('en-US', { hour: '2-digit', minute: '2-digit', hour12: false })} (${me.session_hours} hours from sign-in)` })),
    PC.el('a', { href: me.account_url, target: '_blank', rel: 'noopener' }, 'Account and passkeys', PC.el('span', { 'aria-hidden': 'true', text: '↗' })),
    PC.el('button', { type: 'button', class: 'lnk', onclick: () => { menu.hidden = true; PC.councilsDialog(); } }, 'Your saved councils', PC.el('kbd', { id: 'acct-councils', text: '…' })),
    PC.el('button', { type: 'button', class: 'lnk', onclick: () => { menu.hidden = true; PC.shortcuts(); } }, 'Keyboard shortcuts', PC.el('kbd', { text: '?' })),
    PC.el('a', { class: 'out', href: '/logout', text: 'Sign out' }));
  return async () => {
    const [lib, budget, cs] = await Promise.all([PC.api('/api/library').catch(() => null), PC.api('/api/budget').catch(() => null),
      PC.api('/api/councils').catch(() => null)]);
    const put = (id, v) => { const e = document.getElementById(id); if (e) e.textContent = v; };
    put('acct-records', lib && lib.yours ? String(lib.yours.records) : '—');
    put('acct-folders', lib && lib.yours ? String(lib.yours.folders) : '—');
    put('acct-month', budget && budget.you_usd !== undefined ? '$' + Number(budget.you_usd).toFixed(2) : '—');
    const d = cs && cs.councils.find((c) => c.default);
    put('acct-default', d ? d.name : 'none');
    put('acct-councils', cs ? String(cs.councils.length) : '—');
  };
};

// Header: the person's initials and the account menu; highlight the current page.
document.addEventListener('DOMContentLoaded', async () => {
  const btn = document.getElementById('who');
  const menu = document.getElementById('who-menu');
  if (btn && menu) {
    let onOpen = null;
    const close = () => { menu.hidden = true; btn.setAttribute('aria-expanded', 'false'); };
    btn.addEventListener('click', () => {
      const open = menu.hidden;
      menu.hidden = !open;
      btn.setAttribute('aria-expanded', String(open));
      if (open && onOpen) onOpen();
    });
    document.addEventListener('click', (e) => { if (!e.target.closest('.who')) close(); });
    try {
      const me = await PC.api('/api/me');
      PC.me = me;
      const name = me.name || me.username;
      btn.textContent = name.split(/\s+/).filter(Boolean).slice(0, 2).map((w) => w[0].toUpperCase()).join('') || '·';
      btn.setAttribute('aria-label', 'Account, ' + name);
      onOpen = await PC.accountMenu(menu, me);
      document.dispatchEvent(new CustomEvent('pc:me', { detail: me }));
    } catch (e) { /* redirected to sign-in */ }
  }
  const p = location.pathname;
  const here = p === '/' || p.startsWith('/folders') || p.startsWith('/records') ? 'folders' : p === '/new' ? 'new' : '';
  document.querySelectorAll('[data-nav]').forEach((a) => { if (a.dataset.nav === here || (here === 'folders' && a.dataset.nav === 'records')) a.setAttribute('aria-current', 'page'); });
});
