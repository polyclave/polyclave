// New brief (dark): write the brief, choose where it is filed, choose how the council works (one
// model, draft and check, a focused council, the full council with round 2), pick who answers
// (each seat on or off, and the model in each seat and the clerk's), see the estimate and what is
// left of the month's budget, then convene the council or save the brief as a draft.
// This page shows; it decides nothing: the folder's rules come from the library, the models,
// prices and the budget from the catalog, and the council checks the whole choice again before it
// convenes (Phase 7.1, ADR 0022).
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
  const usd = (n) => (n === null || n === undefined ? '…' : n < 0.01 ? '$' + Number(n).toFixed(3) : '$' + Number(n).toFixed(2));
  const secs = (n) => (n === null || n === undefined ? '…' : n < 60 ? Math.round(n) + ' s' : `${Math.floor(n / 60)} min ${Math.round(n % 60)} s`);

  let lib;
  let models = new Map();
  try {
    const [l, m] = await Promise.all([PC.lib.load(), PC.api('/api/models').catch(() => ({ models: [] }))]);
    lib = l;
    models = new Map(m.models.map((x) => [x.name, x]));
  } catch (e) { err('Could not load the folders: ' + e.message); return; }
  const total = lib.seats.length;
  const filable = lib.folders.filter((f) => f.can_file && lib.live(f));
  if (folder && !filable.some((f) => f.id === folder)) folder = '';

  // who answers: every seat, on or off, each with a model; and the clerk's model
  const rows = lib.seats.map((s) => ({ role: s.role, job: s.job || '', color: s.color, model: s.model, on: true, def: s.model, defKeeps: s.keeps }));
  // the scenarios (Phase 7.1): One model and Draft and check have their own seats, not council roles
  const first = lib.seats[0];
  const red = lib.seats.find((s) => s.role === 'Red team') || lib.seats[Math.min(1, lib.seats.length - 1)];
  const solo = (role, job, s) => ({ role, job, color: s.color, model: s.model, on: true, def: s.model, defKeeps: s.keeps, solo: true });
  const sets = {
    one: [solo('Answers', 'one model, one answer', first)],
    draft: [solo('Drafts', 'writes the answer', first), solo('Checks', 'reads the draft, lists what is wrong', red)],
  };
  const SCEN = [
    { id: 'one', name: 'One model', seats: '1 seat', desc: 'One seat answers on its own. The fastest and cheapest.' },
    { id: 'draft', name: 'Draft and check', seats: '2 seats', desc: 'One model drafts the answer, a second checks it and lists what is wrong.' },
    { id: 'focused', name: 'Focused council', seats: 'you choose', desc: 'The seats you choose answer at once, then the clerk sums up.' },
    { id: 'full', name: 'Full council', seats: 'all + round 2', desc: 'Every seat, then a cross-examination round, rubric scores, and your call on each point.' },
  ];
  let scenario = 'focused';
  const typical = {};
  let clerk = lib.clerk.model;
  let est = null;
  const cons = () => (folder && lib.byId.has(folder) ? lib.byId.get(folder).constraints : { roles: null, zero_retention: false, path: 'Unfiled' });
  const roleAllowed = (role) => { const c = cons(); return !c.roles || c.roles.includes(role); };
  const keepsOf = (name, fallback) => (models.get(name) ? models.get(name).keeps : fallback || 'unconfirmed');
  const keepsNothing = (name, fallback) => (models.get(name) ? models.get(name).keeps_nothing : fallback === 'nothing');
  const blocked = (name, fallback) => cons().zero_retention && !keepsNothing(name, fallback);
  const listed = () => sets[scenario] || rows;
  const answering = () => (sets[scenario] ? sets[scenario]
    : scenario === 'full' ? rows.filter((r) => roleAllowed(r.role)) : rows.filter((r) => r.on && roleAllowed(r.role)));

  // when the folder changes: seats it leaves out are off; a zero-retention folder turns off seats
  // whose default model keeps data (the person can turn them on again with a model that keeps nothing)
  const applyFolder = () => {
    for (const r of rows) {
      r.on = roleAllowed(r.role) && !blocked(r.model, r.model === r.def ? r.defKeeps : null);
    }
    const c = cons();
    $('zero-note').hidden = !c.zero_retention;
    $('zero-note').textContent = 'This folder takes zero-retention seats only: any model that keeps data is greyed out in the lists, for every seat and the clerk.';
  };

  const chip = (k) => PC.el('span', { class: 'kchip ' + PC.keepsClass(k), text: 'keeps ' + k });
  const dot = (color) => { const d = PC.el('span', { class: 'sdot', 'aria-hidden': 'true' }); d.style.setProperty('--dot', color || '#8B9BB4'); return d; };
  const priceOf = (role) => (est && est.seats ? est.seats.find((x) => x.role === role) : null);

  const scenCards = () => {
    $('scenarios').replaceChildren(...SCEN.map((x) => {
      const t = typical[x.id];
      return PC.el('button', { type: 'button', role: 'radio', class: 'scard', 'aria-checked': String(x.id === scenario),
        onclick: () => { scenario = x.id; changed(); } },
      PC.el('span', { class: 'top' }, PC.el('b', { text: x.name }), PC.el('span', { class: 'chip', text: x.seats })),
      PC.el('span', { class: 'desc', text: x.desc }),
      PC.el('span', { class: 'typ mono', text: t ? `≈ ${usd(t.about_usd)} · ${secs(t.seconds)}` : '…' }));
    }));
  };

  const render = () => {
    const c = cons();
    const n = answering().length;
    scenCards();
    $('roster-title').textContent = {
      one: 'Who answers', draft: 'Who drafts and who checks',
      focused: `The council: switch seats on or off, change any model (${n} of ${total})`,
      full: `The full council: every allowed seat, then round 2 (${n} of ${total})`,
    }[scenario];
    $('roster-sub').textContent = c.roles && !sets[scenario] ? `${c.path} allows ${c.roles.length} of ${total} seats` : '';
    const forced = scenario === 'full';
    $('roster').replaceChildren(...listed().map((r) => {
      const allowed = r.solo || roleAllowed(r.role);
      const on = (forced || r.solo || r.on) && allowed;
      const fb = r.model === r.def ? r.defKeeps : null;
      const k = keepsOf(r.model, fb);
      const bad = on && blocked(r.model, fb);
      const p = on ? priceOf(r.role) : null;
      return PC.el('div', { class: 'rrow2' + (on ? '' : ' off'), role: 'listitem' },
        r.solo ? PC.el('span') : PC.el('button', { type: 'button', class: 'tgl', 'aria-pressed': String(on), disabled: !allowed || forced,
          'aria-label': `${r.role}: ${on ? 'answers' : 'off'}`,
          onclick: () => { r.on = !r.on; changed(); } }, PC.el('span')),
        dot(r.color),
        PC.el('span', { class: 'who2' }, PC.el('b', { text: r.role }), PC.el('span', { text: allowed ? r.job : 'left out by this folder\'s rules' })),
        PC.el('span', { class: 'mcell' },
          PC.el('button', { type: 'button', class: 'msel' + (bad ? ' bad' : ''), disabled: !allowed, 'aria-label': `Model for ${r.role}: ${r.model}. Change`,
            onclick: () => picker(r.role, r.color, r.model, (m) => { r.model = m; r.on = true; changed(); }) },
          PC.el('span', { class: 'mname', text: r.model }), chip(k), PC.el('span', { class: 'chev', 'aria-hidden': 'true', text: '⌄' })),
          bad ? PC.el('span', { class: 'mwarn', text: `Keeps data: not allowed in ${c.path}` }) : null),
        PC.el('span', { class: 'pcell mono' }, p ? `≈ ${usd(p.about_usd)}` : on ? '…' : 'off', PC.el('br'),
          PC.el('span', { text: p ? `≈ ${secs(p.seconds + (p.seconds_round2 || 0))}` : '' })));
    }));
    const ck = keepsOf(clerk, 'nothing');
    const cbad = blocked(clerk, clerk === lib.clerk.model ? 'nothing' : null);
    const cp = est && est.clerk ? est.clerk : null;
    $('clerk-row').replaceChildren(PC.el('span'), dot('#178A4A'),
      PC.el('span', { class: 'who2' }, PC.el('b', { text: 'Clerk' }), PC.el('span', { text: 'sums up, writes the record' })),
      PC.el('span', { class: 'mcell' },
        PC.el('button', { type: 'button', class: 'msel' + (cbad ? ' bad' : ''), 'aria-label': `Model for the clerk: ${clerk}. Change`,
          onclick: () => picker('the clerk', '#178A4A', clerk, (m) => { clerk = m; changed(); }, true) },
        PC.el('span', { class: 'mname', text: clerk }), chip(ck), PC.el('span', { class: 'chev', 'aria-hidden': 'true', text: '⌄' })),
        cbad ? PC.el('span', { class: 'mwarn', text: `Keeps data: not allowed in ${cons().path}` }) : null),
      PC.el('span', { class: 'pcell mono' }, cp ? `≈ ${usd(cp.about_usd)}` : '…', PC.el('br'), PC.el('span', { text: cp ? `≈ ${secs(cp.seconds)}` : '' })));
    drawDevice();
    renderEst();
  };

  // compact (Phase 7.2): the council as a device in the middle of the page. The clerk sits in the
  // center, wired to each seat; a seat that sits out this scenario is greyed. Click a seat (or the
  // clerk) to pick its model; the list under it still turns seats on and off.
  const FLOW = { one: 'one seat answers', draft: 'a draft, then a check', focused: 'the seats answer at once, then the clerk sums up',
    full: 'answers, a cross-examination, then scores' };
  const drawDevice = () => {
    const box = $('device');
    if (!PC.compact()) { box.replaceChildren(); return; }
    const list = listed();
    const n = list.length;
    const on = new Set(answering().map((r) => r.role));
    const wires = PC.svg('svg', { class: 'dwires', viewBox: '0 0 100 100', preserveAspectRatio: 'none', 'aria-hidden': 'true' });
    const stage = PC.el('div', { class: 'dstage' }, wires);
    list.forEach((r, i) => {
      // around the clerk: an ellipse, starting at the top
      const a = -Math.PI / 2 + (2 * Math.PI * i) / n;
      const x = 50 + 38 * Math.cos(a), y = 50 + 40 * Math.sin(a);
      const live = on.has(r.role);
      wires.append(PC.svg('line', { x1: '50', y1: '50', x2: x.toFixed(1), y2: y.toFixed(1), class: live ? 'on' : 'off' }));
      const allowed = r.solo || roleAllowed(r.role);
      const card = PC.el('button', { type: 'button', class: 'dseat' + (live ? '' : ' off'), disabled: !allowed,
        'aria-label': `${r.role}, ${r.model}${live ? '' : ', sits out'}. Change the model`,
        onclick: () => picker(r.role, r.color, r.model, (m) => { r.model = m; r.on = true; changed(); }) },
      PC.el('span', { class: 'nm' }, dot(r.color), r.role), PC.el('span', { class: 'md', text: r.model }),
      PC.el('span', { class: 'jb', text: !allowed ? 'left out by the folder' : live ? (r.job || 'answers') : 'sits out' }));
      card.style.setProperty('--x', x.toFixed(1) + '%');
      card.style.setProperty('--y', y.toFixed(1) + '%');
      stage.append(card);
    });
    stage.append(PC.el('button', { type: 'button', class: 'dcore', 'aria-label': `Clerk, ${clerk}. Change the model`,
      onclick: () => picker('the clerk', '#178A4A', clerk, (m) => { clerk = m; changed(); }, true) },
    PC.el('span', { class: 'nm' }, dot('#178A4A'), 'Clerk'), PC.el('span', { class: 'md', text: clerk }),
    PC.el('span', { class: 'jb', text: scenario === 'full' ? 'scores the points' : 'sums up' })));
    box.replaceChildren(PC.el('div', { class: 'dhead' }, PC.el('span', { text: 'council' }), PC.el('span', { text: FLOW[scenario] })), stage,
      PC.el('p', { class: 'dnote', text: 'Click a seat or the clerk to pick its model. Greyed seats sit out this scenario.' }));
  };
  document.addEventListener('pc:look', () => drawDevice());

  // the estimate panel and whether convening is possible
  const problem = () => {
    if (!answering().length) return 'Turn on at least one seat.';
    if (answering().some((r) => blocked(r.model, r.model === r.def ? r.defKeeps : null)) || blocked(clerk, clerk === lib.clerk.model ? 'nothing' : null)) {
      return `Pick models that keep nothing: ${cons().path} takes zero-retention seats only.`;
    }
    return '';
  };
  const renderEst = () => {
    const b = est && est.budget;
    const over = Boolean(est && est.fits === false);
    $('est').classList.toggle('over', over);
    $('est-about').textContent = est ? usd(est.about_usd) : '…';
    $('est-max').textContent = est ? `at most ${usd(est.max_usd)}` : '';
    $('est-time').textContent = est ? secs(est.seconds) : '…';
    $('est-seats').textContent = sets[scenario] ? `${answering().length} model${answering().length === 1 ? '' : 's'}`
      : scenario === 'full' ? `${answering().length} + round 2` : `${answering().length} of ${total}`;
    if (b) {
      $('est-left').textContent = `${usd(b.left_usd)} of ${b.limit_usd >= 10 ? '$' + Math.round(b.limit_usd) : usd(b.limit_usd)}`;
      const pct = b.limit_usd ? Math.max(0, Math.min(100, (100 * b.left_usd) / b.limit_usd)) : 0;
      $('est-bar').style.setProperty('--w', pct.toFixed(1) + '%');
      $('est-bar').classList.toggle('low', over || pct < 10);
    }
    const why = problem();
    $('est-over').hidden = !over && !why && !(est && est.warn);
    $('est-over').textContent = why || (over ? 'This run could cost more than is left this month. Turn off a seat or pick cheaper models.'
      : est && est.warn ? 'At its longest this run could cost more than is left this month.' : '');
    const conv = $('convene');
    conv.disabled = Boolean(why) || over;
    conv.replaceChildren(...(over ? ['Not enough budget left this month'] : ['Convene the council ', PC.el('kbd', { text: '⌘↵' })]));
  };

  // the estimate comes from the council (the folder's rules) and the catalog (prices, budget); the
  // scenario cards show each scenario's typical price and time for this brief, with its own seats
  let estTimer = null; let estSeq = 0;
  const pickFor = (id) => {
    const keep = scenario; scenario = id;
    const seats = answering().map((r) => ({ role: r.role, model: r.model }));
    scenario = keep;
    return seats;
  };
  const estimate = () => {
    clearTimeout(estTimer);
    estTimer = setTimeout(async () => {
      const seq = ++estSeq;
      const body = (id) => ({ brief_chars: text.value.length, folder_id: folder || null, scenario: id,
        seats: pickFor(id), clerk: { model: clerk } });
      const ids = SCEN.map((x) => x.id).filter((id) => pickFor(id).length);
      const got = await Promise.all(ids.map((id) => PC.send('POST', '/api/estimate', body(id)).catch(() => null)));
      if (seq !== estSeq) return;
      SCEN.forEach((x) => { delete typical[x.id]; });
      ids.forEach((id, i) => { if (got[i]) typical[id] = got[i]; });
      est = typical[scenario] || null;
      render();
      if (!est && answering().length) { $('est-about').textContent = '—'; $('est-max').textContent = 'no estimate right now'; }
    }, 400);
  };
  const changed = () => { applied = applied && same(applied) ? applied : null; render(); drawCouncils(); estimate(); };

  // saved councils (the library's, private to you): apply one, save the current one
  let saved = [];
  let applied = null;
  const current = () => ({ scenario, seats: answering().map((r) => ({ role: r.role, model: r.model })), clerk_model: clerk });
  const same = (c) => {
    const x = current();
    return c.scenario === x.scenario && (c.clerk_model || lib.clerk.model) === x.clerk_model
      && JSON.stringify(c.seats) === JSON.stringify(x.seats);
  };
  const apply = (c) => {
    scenario = c.scenario;
    const m = Object.fromEntries(c.seats.map((x) => [x.role, x.model]));
    if (sets[scenario]) for (const r of sets[scenario]) { if (m[r.role]) r.model = m[r.role]; }
    else for (const r of rows) { r.on = r.role in m; if (m[r.role]) r.model = m[r.role]; }
    clerk = c.clerk_model || lib.clerk.model;
    applied = c;
    const left = c.seats.filter((x) => !sets[scenario] && !roleAllowed(x.role)).map((x) => x.role);
    $('saved').hidden = !left.length;
    $('saved').textContent = left.length ? `${c.name}: ${left.join(' and ')} ${left.length === 1 ? 'is' : 'are'} left out by this folder's rules.` : '';
    render(); drawCouncils(); estimate();
  };
  const drawCouncils = () => {
    $('mycouncils').replaceChildren(
      PC.el('span', { class: 'lbl', text: saved.length ? 'Your councils' : 'Save the seats and models you use often:' }),
      ...saved.map((c) => PC.el('button', { type: 'button', class: 'cchip', 'aria-pressed': String(applied === c || (!applied && same(c))),
        title: `${({ one: 'One model', draft: 'Draft and check', focused: 'Focused council', full: 'Full council' })[c.scenario]} · ${c.seats.length} seat${c.seats.length === 1 ? '' : 's'}`,
        onclick: () => apply(c) }, c.name, c.default ? PC.el('span', { class: 'def', text: 'default' }) : null)),
      PC.el('button', { type: 'button', class: 'cchip add', text: '+ Save this council', onclick: saveDialog }));
  };
  const saveDialog = () => {
    const name = PC.el('input', { type: 'text', maxlength: '60', 'aria-label': 'Name', placeholder: 'For example: Stablecoin review' });
    const def = PC.el('input', { type: 'checkbox', id: 'cdef' });
    const e = PC.el('p', { class: 'err', hidden: true });
    const dlg = PC.el('dialog', { class: 'dlg savedlg', 'aria-label': 'Save this council' },
      PC.el('h2', { text: 'Save this council' }),
      PC.el('p', { class: 'sub', text: 'The scenario, the seats and their models and the clerk\'s model, under a name only you see. Folder rules still apply when you use it.' }),
      PC.el('label', { class: 'label', text: 'Name' }), name,
      PC.el('label', { class: 'chk' }, def, ' Make it my default: new briefs start with it'),
      e,
      PC.el('div', { class: 'dlg-foot' }, PC.el('span'), PC.el('span', { class: 'row' },
        PC.el('button', { type: 'button', class: 'btn2', text: 'Cancel', onclick: () => dlg.close() }),
        PC.el('button', { type: 'button', class: 'btn2 solid', text: 'Save', onclick: async () => {
          try {
            const c = await PC.send('POST', '/api/councils', { ...current(), name: name.value, default: def.checked });
            saved = (await PC.api('/api/councils')).councils;
            applied = saved.find((x) => x.id === c.id) || null;
            dlg.close(); drawCouncils();
          } catch (x) { e.hidden = false; e.textContent = x.message; }
        } }))));
    dlg.addEventListener('close', () => dlg.remove());
    document.body.append(dlg);
    dlg.showModal();
    name.focus();
  };

  // the model picker: every model the catalog lists, with its price for this brief
  const picker = async (who, color, current, use, forClerk = false) => {
    let list;
    try { list = (await PC.api('/api/models?brief_chars=' + text.value.length)).models; } catch (e) { err('Could not load the models: ' + e.message); return; }
    if (!forClerk) list = list.filter((m) => m.seat !== 'clerk');
    let pick = current; let only = false; let sort = '';
    const c = cons();
    const title = forClerk ? 'Choose a model for the clerk' : `Choose a model for ${who}`;
    const tbody = PC.el('tbody');
    const useBtn = PC.el('button', { type: 'button', class: 'btn2 solid' });
    const draw = () => {
      let ms = list.filter((m) => !only || m.keeps_nothing);
      if (sort === 'cheap') ms = [...ms].sort((a, b) => a.this_brief_usd - b.this_brief_usd);
      if (sort === 'fast') ms = [...ms].sort((a, b) => a.typical.seconds - b.typical.seconds);
      tbody.replaceChildren(...ms.map((m) => {
        const no = c.zero_retention && !m.keeps_nothing;
        const tr = PC.el('tr', { class: (no ? 'no' : '') + (m.name === pick ? ' on' : '') },
          PC.el('td', {}, PC.el('button', { type: 'button', class: 'mrow', disabled: no, 'aria-pressed': String(m.name === pick),
            onclick: () => { pick = m.name; draw(); } }, PC.el('b', { class: 'mono', text: m.name })),
          no ? PC.el('span', { class: 'mwarn', text: `Keeps data: not allowed in ${c.path}` }) : null),
          PC.el('td', { class: 'mute', text: m.maker || '' }),
          PC.el('td', {}, chip(m.keeps)),
          PC.el('td', { class: 'mono', text: `$${m.usd_in.toFixed(2)} / $${m.usd_out.toFixed(2)}` }),
          PC.el('td', { class: 'mono', text: secs(m.typical.seconds) + (m.typical.answers ? '' : '*') }),
          PC.el('td', { class: 'mono strong', text: usd(m.this_brief_usd) }),
          PC.el('td', { class: 'tick', text: m.name === pick ? '✓' : '' }));
        return tr;
      }));
      useBtn.textContent = forClerk ? `Use ${pick} for the clerk` : `Use ${pick} for ${who}`;
      useBtn.disabled = c.zero_retention && list.some((m) => m.name === pick && !m.keeps_nothing);
      for (const [b, on] of filt) b.setAttribute('aria-pressed', String(on()));
    };
    const fb = (label, on, act) => { const b = PC.el('button', { type: 'button', class: 'fbtn', text: label, onclick: () => { act(); draw(); } }); filt.push([b, on]); return b; };
    const filt = [];
    const head = PC.el('div', { class: 'mp-head' }, dot(color), PC.el('h2', { text: title }));
    const dlg = PC.el('dialog', { class: 'dlg mpick', 'aria-label': title },
      PC.el('div', { class: 'mp-top' }, head, PC.el('button', { type: 'button', class: 'xbtn', 'aria-label': 'Close', text: '×', onclick: () => dlg.close() })),
      PC.el('p', { class: 'sub', text: forClerk ? 'The clerk reads every answer, sums up and writes the record. The price is for this brief, from the model\'s price and its typical answer length.'
        : 'The seat keeps its role; only the model changes. The price is for this brief, from the model\'s price and its typical answer length.' }),
      PC.el('div', { class: 'fbtns' },
        fb('All models', () => !only, () => { only = false; }), fb('Keeps nothing', () => only, () => { only = true; }),
        fb('Cheapest first', () => sort === 'cheap', () => { sort = sort === 'cheap' ? '' : 'cheap'; }),
        fb('Fastest first', () => sort === 'fast', () => { sort = sort === 'fast' ? '' : 'fast'; })),
      PC.el('div', { class: 'mtable' }, PC.el('table', {},
        PC.el('thead', {}, PC.el('tr', {}, ...['Model', 'Provider', 'Keeps your brief', 'Price per 1M tokens, in / out', 'Typical time', 'This brief', ''].map((h) => PC.el('th', { text: h })))),
        tbody)),
      PC.el('div', { class: 'dlg-foot' },
        PC.el('span', { class: 'mute small', text: 'Models are added to this list by the platform administrator. * no answers yet: a typical time is assumed.' }),
        PC.el('span', { class: 'row' }, PC.el('button', { type: 'button', class: 'btn2', text: 'Cancel', onclick: () => dlg.close() }), useBtn)));
    useBtn.addEventListener('click', () => { use(pick); dlg.close(); });
    dlg.addEventListener('close', () => dlg.remove());
    document.body.append(dlg);
    draw();
    dlg.showModal();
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
      onclick: () => { folder = o.id; pick(); applyFolder(); crumb(); changed(); } },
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
      // the same seats and models as the earlier record, where it says
      const m = (rec.rules && rec.rules.models) || null;
      if (rec.rules && rec.rules.scenario) scenario = rec.rules.scenario;
      if (m && sets[scenario]) for (const r of sets[scenario]) { if (m[r.role]) r.model = m[r.role]; }
      else if (m) for (const r of rows) { r.on = r.role in m; if (m[r.role]) r.model = m[r.role]; }
      if (rec.rules && rec.rules.clerk_model) clerk = rec.rules.clerk_model;
    } catch (e) { err('Could not load the earlier record: ' + e.message); }
    $('fpick').hidden = true;
  } else pick();
  if (!(followUpOf)) applyFolder(); else { const c = cons(); $('zero-note').hidden = !c.zero_retention; }
  crumb();
  try { saved = (await PC.api('/api/councils')).councils; } catch (e) { saved = []; }
  document.addEventListener('pc:councils', async () => {
    try { saved = (await PC.api('/api/councils')).councils; } catch (e) { return; }
    if (applied) applied = saved.find((c) => c.id === applied.id) || null;
    drawCouncils();
  });
  const dflt = saved.find((c) => c.default);
  if (dflt && !followUpOf && !draftId) apply(dflt); else changed();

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
        if (d.folder_id && filable.some((f) => f.id === d.folder_id)) { folder = d.folder_id; pick(); applyFolder(); crumb(); }
        changed();
        $('saved').hidden = false; $('saved').textContent = 'Editing a saved brief. Convening the council uses it up.';
      } else if (!d) draftId = null;
    }
  };
  await drafts();
  text.focus();
  text.addEventListener('input', estimate);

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
    if ($('convene').disabled) return;
    if (draftId) { try { await PC.send('DELETE', '/api/drafts/' + draftId); } catch (x) { /* the run matters more */ } }
    sessionStorage.setItem('pc-brief', JSON.stringify({ brief, followUpOf, folder_id: folder || null, tags: tagBox.tags(),
      scenario, seats: answering().map((r) => ({ role: r.role, model: r.model })), clerk: { model: clerk } }));
    location.href = '/run';
  };
  $('convene').addEventListener('click', convene);
  $('brief-form').addEventListener('submit', (e) => { e.preventDefault(); convene(); });
  text.addEventListener('keydown', (e) => { if (e.key === 'Enter' && (e.metaKey || e.ctrlKey)) { e.preventDefault(); convene(); } });
  PC.keys.Escape = () => PC.back(folder ? '/folders/' + folder : '/');
});
