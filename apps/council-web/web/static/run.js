// A council in session: the seats sit in an arc and light up as they answer; pick one to read
// its answer; the clerk's summary and verdict follow. The run streams from /api/runs.
// Scenarios (Phase 7.1): in Draft and check the check waits for the draft; in a full council
// round 2 follows, where each seat challenges one claim (shown under its answer).
'use strict';

document.addEventListener('DOMContentLoaded', () => {
  const saved = JSON.parse(sessionStorage.getItem('pc-brief') || 'null');
  if (!saved || !saved.brief) { location.replace('/'); return; }
  sessionStorage.removeItem('pc-brief');

  const $ = (id) => document.getElementById(id);
  $('brief-title').textContent = saved.brief;
  document.title = 'Council in session · Polyclave';

  const seats = new Map();       // role -> { info, el, result, challenge }
  let round = 1;
  let selected = null;
  let cost = 0;
  let recordId = null;
  const started = Date.now();
  const tick = setInterval(() => {
    $('clock').textContent = `IN SESSION · ${Math.round((Date.now() - started) / 1000)} s · ${PC.money(cost)} so far`;
  }, 1000);

  const tally = () => {
    const all = [...seats.values()];
    const answered = all.filter((s) => s.result).length;
    $('tally').textContent = `${answered} of ${all.length} seats answered`;
    $('clerk-sub').textContent = answered < all.length ? `waiting for ${all.length - answered} more seat${all.length - answered === 1 ? '' : 's'}` : 'summing up';
  };

  const show = (role) => {
    const s = seats.get(role);
    if (!s) return;
    selected = role;
    for (const [r, x] of seats) x.el.setAttribute('aria-pressed', String(r === role));
    $('answer').hidden = false;
    $('answer-role').textContent = role;
    $('answer-dot').style.background = s.info.color;
    if (!s.result) {
      $('answer-meta').textContent = `${s.info.model} · thinking`;
      $('answer-text').innerHTML = '<p>This seat is still thinking. Its answer appears here when it arrives.</p>';
    } else {
      const r = s.result;
      $('answer-meta').textContent = `${s.info.model} · ${r.seconds} s · ${PC.money(r.cost_usd)}`;
      $('answer-text').innerHTML = (r.ok ? PC.md(r.text) : `<p>No answer: ${PC.esc(r.error)}</p>`)
        + (s.challenge ? `<h3>Round 2: the challenge</h3>${s.challenge.ok ? PC.md(s.challenge.text) : '<p>No challenge: the seat did not answer.</p>'}`
          : round === 2 && r.ok ? '<p class="r2wait">Round 2: writing its challenge…</p>' : '');
    }
  };

  const layout = (list) => {
    const chamber = $('chamber');
    const n = list.length;
    $('seat-count').textContent = String(n);
    list.forEach((info, i) => {
      const a = n > 1 ? Math.PI * (i / (n - 1)) : Math.PI / 2;
      const el = PC.el('button', { type: 'button', class: 'seat thinking', 'aria-pressed': 'false', onclick: () => show(info.role) },
        PC.el('span', { class: 'name' }, PC.el('span', { class: 'dot' }), info.role),
        PC.el('span', { class: 'model', text: info.model }),
        PC.el('span', { class: 'status', text: info.after ? `waits for ${info.after}` : 'thinking' }));
      el.querySelector('.dot').style.background = info.color;
      el.style.left = (50 - 37 * Math.cos(a)) + '%';
      el.style.top = (262 - 222 * Math.sin(a)) + 'px';
      chamber.append(el);
      seats.set(info.role, { info, el, result: null });
      $('strip').append(PC.el('span', { 'data-role': info.role }));
    });
    tally();
  };

  const onRound = (x) => {
    round = x.round;
    $('tally').textContent = `Round ${x.round}: ${x.title.toLowerCase()}, ${x.detail}`;
    $('clerk-sub').textContent = `waiting for round ${x.round}`;
    for (const s of seats.values()) {
      if (s.result && s.result.ok) { s.el.classList.add('thinking'); s.el.querySelector('.status').textContent = 'round 2 · challenging'; }
    }
    if (selected) show(selected);
  };

  const onSeat = (r) => {
    const s = seats.get(r.role);
    if (!s) return;
    if (r.round === 2) {
      s.challenge = r;
      cost += Number(r.cost_usd || 0);
      s.el.classList.remove('thinking');
      s.el.querySelector('.status').textContent = r.ok ? `challenged · ${r.seconds} s` : 'no challenge';
      const left = [...seats.values()].filter((x) => x.result && x.result.ok && !x.challenge).length;
      $('clerk-sub').textContent = left ? `waiting for ${left} more challenge${left === 1 ? '' : 's'}` : 'summing up';
      if (selected === r.role || !selected) show(r.role);
      return;
    }
    s.result = r;
    for (const x of seats.values()) {
      if (x.info.after === r.role && !x.result) x.el.querySelector('.status').textContent = 'thinking';
    }
    cost += Number(r.cost_usd || 0);
    s.el.classList.remove('thinking');
    s.el.classList.add(r.ok ? 'done' : 'failed');
    s.el.querySelector('.status').textContent = r.ok ? `answered · ${r.seconds} s` : 'no answer';
    s.el.style.borderColor = r.ok ? '' : '#ff8163';
    const bar = $('strip').querySelector(`[data-role="${CSS.escape(r.role)}"]`);
    if (bar) bar.style.background = r.ok ? s.info.color : '#ff8163';
    if (!selected && r.ok) show(r.role); else if (selected === r.role) show(r.role);
    tally();
  };

  const onClerk = (c) => {
    cost += Number(c.cost_usd || 0);
    $('skeleton').hidden = true;
    $('summary').hidden = false;
    $('summary').innerHTML = c.ok ? PC.md(c.text) : `<p>The clerk could not sum up: ${PC.esc(c.error)}</p>`;
    $('clerk-state').textContent = "CLERK'S SUMMARY";
    $('clerk').classList.add('done');
    $('clerk-sub').textContent = c.ok ? 'summed up' : 'could not sum up';
    $('hint').hidden = true;
  };

  const onStructure = (st) => {
    if (!st) return;
    $('verdict').hidden = false;
    $('verdict').textContent = st.verdict;
    const leanColor = { agree: '#178A4A', disagree: '#ff8163', caution: '#F5B700' };
    for (const x of st.seats) {
      const bar = $('strip').querySelector(`[data-role="${CSS.escape(x.role)}"]`);
      if (bar) bar.style.background = leanColor[x.lean] || '#2a3350';
      const s = seats.get(x.role);
      if (s && s.result && s.result.ok) s.el.querySelector('.status').textContent = `${x.stance.toLowerCase()} · ${s.result.seconds} s`;
    }
    const counts = st.seats.reduce((a, x) => ({ ...a, [x.lean]: (a[x.lean] || 0) + 1 }), {});
    $('tally').textContent = `${counts.agree || 0} agree · ${counts.disagree || 0} disagree · ${counts.caution || 0} caution`;
  };

  const onDone = (d) => {
    clearInterval(tick);
    recordId = d.id;
    cost = Number(d.cost_usd || cost);
    $('clock').textContent = `DONE · ${PC.secs(d.duration_ms)} · ${PC.money(cost)}`;
    $('cost').textContent = PC.money(cost);
    $('stop').hidden = true;
    if (d.stored) {
      $('record-link').hidden = false;
      $('record-link').href = '/records/' + d.id;
      $('record-wait').hidden = true;
    } else {
      $('record-wait').textContent = 'not stored (see the logs)';
    }
    $('followup').hidden = false;
  };

  const fail = (msg) => {
    clearInterval(tick);
    $('error').hidden = false;
    $('error').textContent = msg;
    $('stop').hidden = true;
    $('clock').textContent = 'STOPPED';
  };

  const ctrl = new AbortController();
  $('stop').addEventListener('click', () => { ctrl.abort(); fail('Stopped. Nothing from this run was kept.'); });

  $('followup').addEventListener('submit', (e) => {
    e.preventDefault();
    const brief = $('followup-text').value.trim();
    if (!brief || !recordId) return;
    sessionStorage.setItem('pc-brief', JSON.stringify({ brief, followUpOf: recordId }));
    location.href = '/run';
  });

  (async () => {
    let r;
    try {
      r = await fetch('/api/runs', {
        method: 'POST', credentials: 'same-origin', signal: ctrl.signal,
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ brief: saved.brief, followUpOf: saved.followUpOf || null, folder_id: saved.folder_id || null, tags: saved.tags || [],
          seats: saved.seats || undefined, clerk: saved.clerk || undefined, scenario: saved.scenario || undefined }),
      });
    } catch (e) { if (!ctrl.signal.aborted) fail('Could not reach the council: ' + e.message); return; }
    if (r.status === 401) { location.href = '/login?next=/'; return; }
    if (!r.ok) {
      let d = r.statusText; try { d = (await r.json()).detail || d; } catch (e) { /* keep */ }
      fail('The council could not start: ' + d); return;
    }
    const reader = r.body.getReader();
    const dec = new TextDecoder();
    let buf = '';
    try {
      for (;;) {
        const { value, done } = await reader.read();
        if (done) break;
        buf += dec.decode(value, { stream: true });
        let cut;
        while ((cut = buf.indexOf('\n\n')) >= 0) {
          const block = buf.slice(0, cut); buf = buf.slice(cut + 2);
          let ev = 'message'; const data = [];
          for (const line of block.split('\n')) {
            if (line.startsWith('event: ')) ev = line.slice(7);
            else if (line.startsWith('data: ')) data.push(line.slice(6));
          }
          if (!data.length) continue;
          const val = JSON.parse(data.join('\n'));
          if (ev === 'start') {
            layout(val.seats);
            const scen = { one: 'One model', draft: 'Draft and check', focused: 'Focused council', full: 'Full council' }[val.scenario];
            const where = val.rules && val.rules.folder_id ? val.rules.path : '';
            $('council-where').textContent = [scen, where].filter(Boolean).join(' · ') || 'General council';
          }
          else if (ev === 'seat') onSeat(val);
          else if (ev === 'round') onRound(val);
          else if (ev === 'clerk') onClerk(val);
          else if (ev === 'structure') onStructure(val);
          else if (ev === 'done') onDone(val);
          else if (ev === 'error') fail(val.status === 429 ? 'The council is busy with other runs. Try again in a minute.'
            : val.status === 402 ? 'Not enough budget left this month: ' + val.detail.replace(/^not enough budget left this month: /, '')
              : 'The council stopped: ' + val.detail);
          $('cost').textContent = PC.money(cost);
        }
      }
    } catch (e) { if (!ctrl.signal.aborted) fail('The connection to the council was lost: ' + e.message); }
    if (!recordId && !ctrl.signal.aborted && $('error').hidden) fail('The council run ended without a record.');
  })();
});
