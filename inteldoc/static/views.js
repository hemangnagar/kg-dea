/* The Network page: three views of the same graph, each built around a question an analyst asks.
   Organizations: how do the groups relate, and who connects them?
   People:        who is this person and who is around them?
   Calls:         who talks to whom, and when?
   The selected person or organization and the chosen period carry over from one view to the next.
   Loaded after the main page script and uses its helpers ($, esc, api, persona, report, citations, names). */
(function () {
  const PAL = {
    dark: ['#b9e681', '#8db8ed', '#e6c45c', '#e58fb1', '#7fd1c7', '#c9a3f0', '#f0a36b', '#9fb7c4'],
    light: ['#4f8f1f', '#2f6fbf', '#a8820f', '#c2477a', '#1f8f83', '#7a4fc2', '#c2621f', '#5b7384'],
  };
  const QUESTIONS = {
    orgs: ['Organizations', 'How do the groups relate, and who connects them?'],
    people: ['People', 'Who is this person, and who is around them?'],
    calls: ['Calls', 'Who talks to whom, and when?'],
  };
  const W = 1100, H = 760;
  const NV = { view: 'orgs', sel: null, from: null, to: null, data: null, person: null, seq: 0, loaded: false };
  let byId = {}, orgColor = {};
  const light = () => document.documentElement.dataset.theme === 'light';
  const AMBER = () => (light() ? '#b7791f' : '#e0a94a');
  const GREY = () => (light() ? '#7b8794' : '#8a97a5');
  const colorOf = id => { const e = byId[id]; return !e ? GREY() : e.kind === 'org' ? orgColor[id] : e.domain ? orgColor[e.domain] : GREY(); };
  // The years the selector offers: the synthetic world's fixed span, or for real data the unbroken run of years
  // around the busiest one (a stray year far from the rest is a mis-dated message, not a period worth a bar).
  const yearSpan = () => {
    const ys = real() && NV.data ? NV.data.years.map(([y, n]) => [Number(y), n]) : [];
    if (!ys.length) return [2010, 2026];
    const have = new Set(ys.map(y => y[0])), peak = ys.reduce((a, b) => (b[1] > a[1] ? b : a))[0];
    let lo = peak, hi = peak; while (have.has(lo - 1)) lo--; while (have.has(hi + 1)) hi++;
    return [lo, hi];
  };
  const period = () => (NV.from || NV.to ? (NV.from === NV.to ? String(NV.from) : `${NV.from || yearSpan()[0]} to ${NV.to || yearSpan()[1]}`) : 'all years');
  const win = () => (NV.from ? '&year_from=' + NV.from : '') + (NV.to ? '&year_to=' + NV.to : '');
  // A dataset of real emails has no call records: the same views then speak of emails.
  const real = () => document.body.classList.contains('real-data');
  const cw = s => (real() ? s.replace(/CALL/g, 'EMAIL').replace(/Call/g, 'Email').replace(/call/g, 'email') : s);
  const isComm = p => (window.KG_COMM || ['called']).includes(p);
  const plural = (n, w) => `${n.toLocaleString()} ${n === 1 ? w : w === 'person' ? 'people' : w + 's'}`;
  const span = x => x.from + (x.until ? (x.until >= '2027' ? ' → now' : ' → ' + x.until) : '');
  const short = (s, n = 24) => (s.length > n ? s.slice(0, n - 1) + '…' : s);
  const T = (x, y, cls, text, extra = '') => `<text x="${x.toFixed(1)}" y="${y.toFixed(1)}" class="${cls}" ${extra}>${esc(text)}</text>`;

  function index() {
    byId = {}; orgColor = {};
    const d = NV.data, pal = PAL[light() ? 'light' : 'dark'];
    d.orgs.slice().sort((a, b) => a.name.localeCompare(b.name)).forEach((o, i) => { orgColor[o.id] = pal[i % pal.length]; byId[o.id] = { ...o, kind: 'org' }; });
    d.people.forEach(p => { byId[p.id] = { ...p, kind: 'person' }; });
    d.numbers.forEach(n => { byId[n.id] = { ...n, kind: 'number' }; });
  }
  const isPerson = id => byId[id] && byId[id].kind === 'person';
  const crossOrg = p => isPerson(p.a) && isPerson(p.b) && byId[p.a].domain && byId[p.b].domain && byId[p.a].domain !== byId[p.b].domain;
  const selPerson = () => (NV.sel && byId[NV.sel] && byId[NV.sel].kind !== 'org' ? NV.sel : null);
  const selOrg = () => (NV.sel && byId[NV.sel] && byId[NV.sel].kind === 'org' ? NV.sel : null);
  const touches = (p, id) => p.a === id || p.b === id;
  const inOrg = (id, org) => byId[id] && byId[id].domain === org;

  async function load() {
    const seq = ++NV.seq;
    $('#network').classList.add('loading');
    try {
      const d = await api('/api/network?persona=' + persona() + win());
      if (seq !== NV.seq) return;
      NV.data = d; NV.loaded = true; index();
      if (NV.sel && !byId[NV.sel]) NV.sel = null;
      await draw();
    } catch (e) { report(e); } finally { if (seq === NV.seq) $('#network').classList.remove('loading'); }
  }

  async function draw() {
    if (!NV.data) return;
    document.querySelectorAll('#nv-tabs button').forEach(b => b.classList.toggle('active', b.dataset.nv === NV.view));
    $('#nv-question').textContent = real() && NV.view === 'calls' ? 'Who emails whom, and when?' : QUESTIONS[NV.view][1];
    const f = $('#nv-focus'); f.classList.toggle('hide', !NV.q); if (NV.q) f.innerHTML = `Set from your question: <b>${esc(NV.q)}</b> <button class="preset" data-nvreset="1">Show everything</button>`;
    drawYears();
    if (NV.view === 'orgs') drawOrgs(); else if (NV.view === 'calls') drawCalls(); else await drawPeople();
    const h = $('#nv-canvas').getBoundingClientRect().height; if (h > 200) $('#nv-side').style.maxHeight = Math.round(h) + 'px';
  }

  /* ---------- period selector: calls per year, click or drag ---------- */
  function drawYears() {
    const have = Object.fromEntries(NV.data.years); const years = [];
    const [lo, hi] = yearSpan();
    for (let y = lo; y <= hi; y++) years.push([y, have[y] || 0]);
    const mx = Math.max(1, ...years.map(y => y[1])), bw = W / years.length, bh = 54;
    const on = y => (!NV.from && !NV.to) || (y >= (NV.from || lo) && y <= (NV.to || hi));
    const all = !NV.from && !NV.to;
    $('#nv-years').innerHTML = years.map(([y, n], i) => {
      const h = Math.max(2, n / mx * bh), sel = on(y) && !all;
      return `<g data-year="${y}" class="nv-year"><rect x="${i * bw}" y="0" width="${bw}" height="${bh + 24}" fill="transparent"/><rect x="${i * bw + 5}" y="${bh - h + 4}" width="${bw - 10}" height="${h}" rx="2" class="${sel ? 'on' : all ? 'all' : 'off'}"/><text x="${i * bw + bw / 2}" y="${bh + 20}" text-anchor="middle" class="nv-yl ${sel ? 'on' : ''}">${y}</text><title>${y}: ${n.toLocaleString()} ${cw('calls')}</title></g>`;
    }).join('');
    $('#nv-period').textContent = NV.data.years.length ? `${cw('Calls')} per year. Click a year, or drag across several, to narrow every view. Showing ${period()}.` : `${real() ? 'No emails carry a date.' : 'Call records are not available at this access level.'} Click a year, or drag across several, to narrow every view. Showing ${period()}.`;
    $('#nv-allyears').disabled = all;
  }
  let dragYear = null;
  function yearAt(e) { const g = e.target.closest && e.target.closest('.nv-year'); return g ? Number(g.dataset.year) : null; }
  function setPeriod(a, b) { NV.from = a === null ? null : Math.min(a, b); NV.to = a === null ? null : Math.max(a, b); load(); }

  /* ---------- Organizations ---------- */
  function drawOrgs() {
    const d = NV.data, orgs = d.orgs.slice().sort((a, b) => a.name.localeCompare(b.name));
    const cx = W / 2, cy = H / 2, RX = 365, RY = 240, members = {}, cross = {}, pos = {}, oc = {};
    d.people.forEach(p => { if (p.domain) (members[p.domain] = members[p.domain] || []).push(p); });
    const crossPairs = d.pairs.filter(crossOrg), pairTotals = {};
    crossPairs.forEach(p => {
      cross[p.a] = (cross[p.a] || 0) + p.n; cross[p.b] = (cross[p.b] || 0) + p.n;
      const k = [byId[p.a].domain, byId[p.b].domain].sort().join('|'); pairTotals[k] = (pairTotals[k] || 0) + p.n;
    });
    orgs.forEach((o, i) => {
      const a = -Math.PI / 2 + i * 2 * Math.PI / orgs.length, m = (members[o.id] || []).slice().sort((x, y) => (cross[y.id] || 0) - (cross[x.id] || 0) || y.calls - x.calls);
      const r = Math.max(50, Math.min(98, 28 + 15 * Math.sqrt(m.length)));
      oc[o.id] = { x: cx + RX * Math.cos(a), y: cy + RY * Math.sin(a), r, m };
      // Sunflower packing; the people with the most calls into other organizations sit at the rim, nearest the others.
      m.slice().reverse().forEach((p, j) => { const rr = (r - 13) * Math.sqrt((j + 0.5) / m.length), t = j * 2.39996; pos[p.id] = { x: oc[o.id].x + rr * Math.cos(t), y: oc[o.id].y + rr * Math.sin(t) }; });
    });
    const sp = selPerson(), so = selOrg();
    const lit = p => (sp ? touches(p, sp) : so ? inOrg(p.a, so) || inOrg(p.b, so) : true);
    let s = '';
    orgs.forEach(o => {
      const c = oc[o.id], col = orgColor[o.id], above = c.y < cy, ty = above ? c.y - c.r - 22 : c.y + c.r + 22;
      const now = o.leaders.filter(l => !l.until || l.until >= '2027').pop() || o.leaders[o.leaders.length - 1];
      s += `<circle cx="${c.x}" cy="${c.y}" r="${c.r}" fill="${col}" fill-opacity="${so === o.id ? 0.13 : 0.06}" stroke="${col}" stroke-opacity="${so === o.id ? 1 : 0.6}" stroke-width="${so === o.id ? 2.5 : 1.4}" data-o="${esc(o.id)}" class="nv-org"><title>${esc(o.name)}: ${plural(c.m.length, 'person')}. Click for its leaders, territory and companies.</title></circle>`;
      s += T(c.x, ty, 'nv-orgname', o.name, `text-anchor="middle" fill="${col}"`) + T(c.x, ty + 15, 'nv-sub', `${plural(c.m.length, 'person')}${now ? ' · led by ' + now.name : ''}`, 'text-anchor="middle"');
    });
    d.pairs.forEach(p => {
      if (!pos[p.a] || !pos[p.b] || crossOrg(p)) return;
      const A = pos[p.a], B = pos[p.b];
      s += `<line x1="${A.x.toFixed(1)}" y1="${A.y.toFixed(1)}" x2="${B.x.toFixed(1)}" y2="${B.y.toFixed(1)}" stroke="${colorOf(p.a)}" stroke-opacity="${(lit(p) ? Math.min(0.5, 0.07 + p.n * 0.02) : 0.03).toFixed(2)}" stroke-width="0.9"/>`;
    });
    const mxc = Math.max(1, ...crossPairs.map(p => p.n));
    // Calls between the same two organizations share their control points, so they gather into one cable between the circles.
    const gates = (a, b) => { const A = oc[a], B = oc[b], L = Math.hypot(B.x - A.x, B.y - A.y) || 1, ux = (B.x - A.x) / L, uy = (B.y - A.y) / L, ga = Math.min(L * 0.42, A.r + 34), gb = Math.min(L * 0.42, B.r + 34); return [{ x: A.x + ux * ga, y: A.y + uy * ga }, { x: B.x - ux * gb, y: B.y - uy * gb }]; };
    crossPairs.slice().sort((a, b) => a.n - b.n).forEach(p => {
      const A = pos[p.a], B = pos[p.b], [g1, g2] = gates(byId[p.a].domain, byId[p.b].domain), on = lit(p);
      s += `<path d="M${A.x.toFixed(1)},${A.y.toFixed(1)} C${g1.x.toFixed(1)},${g1.y.toFixed(1)} ${g2.x.toFixed(1)},${g2.y.toFixed(1)} ${B.x.toFixed(1)},${B.y.toFixed(1)}" fill="none" stroke="${AMBER()}" stroke-opacity="${(on ? 0.22 + 0.55 * Math.sqrt(p.n / mxc) : 0.04).toFixed(2)}" stroke-width="${(0.7 + 3.2 * Math.sqrt(p.n / mxc)).toFixed(1)}" stroke-linecap="round"><title>${esc(byId[p.a].name)} and ${esc(byId[p.b].name)}: ${plural(p.n, cw('call'))}, ${p.first} to ${p.last}</title></path>`;
    });
    // People, and the names of each organization's two busiest connectors.
    const named = new Set();
    orgs.forEach(o => oc[o.id].m.filter(p => cross[p.id]).slice(0, 2).forEach(p => named.add(p.id)));
    if (sp) named.add(sp);
    d.people.forEach(p => {
      const P = pos[p.id]; if (!P) return;
      const r = 2.6 + Math.min(4.2, Math.sqrt(p.calls) * 0.22), on = sp ? p.id === sp || d.pairs.some(x => touches(x, sp) && touches(x, p.id)) : true;
      s += `<circle cx="${P.x.toFixed(1)}" cy="${P.y.toFixed(1)}" r="${(p.id === sp ? r + 2 : r).toFixed(1)}" fill="${colorOf(p.id)}" fill-opacity="${on ? 1 : 0.35}" class="nv-dot${p.id === sp ? ' sel' : ''}" data-p="${esc(p.id)}"><title>${esc(p.name)} · ${plural(p.calls, cw('call'))}${cross[p.id] ? ', ' + cross[p.id] + ' with other organizations' : ''}</title></circle>`;
    });
    named.forEach(id => { const P = pos[id]; if (P) s += T(P.x, P.y + 15, 'nv-name', short(byId[id].name), 'text-anchor="middle"'); });
    // One label per pair of organizations: the edges that cross a boundary are the ones that get words.
    Object.entries(pairTotals).sort((a, b) => a[1] - b[1]).forEach(([k, n]) => {
      const [a, b] = k.split('|'), A = oc[a], B = oc[b], [g1, g2] = gates(a, b), t = 0.4, u = 1 - t, bz = (p0, p1, p2, p3) => u * u * u * p0 + 3 * u * u * t * p1 + 3 * u * t * t * p2 + t * t * t * p3;
      const x = bz(A.x, g1.x, g2.x, B.x), y = bz(A.y, g1.y, g2.y, B.y), txt = plural(n, cw('call')), w = txt.length * 7 + 16;
      const on = so ? a === so || b === so : sp ? byId[sp].domain === a || byId[sp].domain === b : true;
      s += `<g opacity="${on ? 1 : 0.25}"><rect x="${(x - w / 2).toFixed(1)}" y="${(y - 10).toFixed(1)}" width="${w.toFixed(1)}" height="19" rx="9.5" class="nv-pill" stroke="${AMBER()}"/><text x="${x.toFixed(1)}" y="${(y + 3.5).toFixed(1)}" text-anchor="middle" class="nv-pilltext" fill="${AMBER()}">${txt}</text><title>${esc(byId[a].name)} and ${esc(byId[b].name)}: ${txt} between their people</title></g>`;
    });
    $('#nv-canvas').innerHTML = s;
    const withNumbers = d.pairs.filter(p => !isPerson(p.a) || !isPerson(p.b)).reduce((t, p) => t + p.n, 0);
    $('#nv-lead').textContent = `Each circle is one organization's graph and each dot is one of its people. ${cw('Calls')} inside an organization are faint. ${cw('Calls')} that cross from one organization to another are amber, and each crossing is labelled with its total. ${period() === 'all years' ? 'All years' : 'In ' + period()}: ${plural(crossPairs.reduce((t, p) => t + p.n, 0), cw('call'))} between organizations${withNumbers ? `; ${plural(withNumbers, cw('more call'))} involve numbers nobody has reported on (see Calls).` : '.'}`;
    sideOrgs(pairTotals, cross, crossPairs);
  }

  function personCard(id, extra = '') {
    const p = byId[id], d = NV.data, mine = d.pairs.filter(x => touches(x, id)).map(x => ({ ...x, other: x.a === id ? x.b : x.a })).sort((a, b) => b.n - a.n);
    const head = p.kind === 'number'
      ? `<div class="eyebrow">NUMBER · NOBODY HAS REPORTED WHO USES IT</div><h2>${esc(p.name)}</h2>`
      : `<div class="eyebrow">PERSON${p.domain ? ' · ' + esc(byId[p.domain].name.toUpperCase()) : ''}</div><h2>${esc(p.name)}</h2><p class="muted">${esc(p.place)}</p>`;
    return `${head}<p>${plural(p.calls, cw('call'))} in ${period()}, with ${plural(mine.length, 'contact')}.</p>${extra}
      <div class="nv-h">${cw('MOST CALLS WITH')}</div>${mine.slice(0, 10).map(x => row(x.other, `${x.n}`, x.first === x.last ? x.first : `${x.first.slice(0, 4)}–${x.last.slice(0, 4)}`)).join('') || `<p class="muted">${cw('No calls in this period.')}</p>`}
      <p class="nv-actions">${p.kind === 'person' ? `<button class="preset" data-nvgo="people">Open in People</button><button class="preset" data-nvgo="calls">${cw('Show in Calls')}</button><button class="preset" data-card="${esc(id)}">Details and aliases</button>` : `<button class="preset" data-nvgo="calls">${cw('Show in Calls')}</button>`}<button class="preset" data-nvclear="1">Clear selection</button></p>`;
  }
  const row = (id, right, sub) => `<div class="nv-row"><button class="entity" data-p="${esc(id)}"><i style="background:${colorOf(id)}"></i>${esc(byId[id] ? byId[id].name : id)}</button><span class="muted">${esc(sub || '')}</span><b>${esc(right)}</b></div>`;
  const key = () => `<div class="nv-h">KEY</div><div class="nv-key">${NV.data.orgs.slice().sort((a, b) => a.name.localeCompare(b.name)).map(o => `<button class="entity" data-o="${esc(o.id)}"><i style="background:${orgColor[o.id]}"></i>${esc(o.name)}</button>`).join('')}<span><i style="background:${AMBER()}"></i>${cw('call')} between two organizations</span>${NV.view === 'calls' && !real() ? `<span><i style="background:${GREY()}"></i>number nobody has reported on</span>` : ''}</div>`;

  function sideOrgs(pairTotals, cross, crossPairs) {
    const sp = selPerson(), so = selOrg();
    if (sp) { $('#nv-side').innerHTML = personCard(sp); return; }
    if (so) {
      const o = byId[so], list = (title, items, f) => (items.length ? `<div class="nv-h">${title}</div>${items.map(f).join('')}` : '');
      const others = Object.entries(pairTotals).filter(([k]) => k.split('|').includes(so)).map(([k, n]) => ({ id: k.split('|').find(x => x !== so), n })).sort((a, b) => b.n - a.n);
      const connectors = NV.data.people.filter(p => p.domain === so && cross[p.id]).sort((a, b) => cross[b.id] - cross[a.id]).slice(0, 6);
      $('#nv-side').innerHTML = `<div class="eyebrow">ORGANIZATION</div><h2 style="color:${orgColor[so]}">${esc(o.name)}</h2><p class="muted">${esc(o.place)} · ${period()}</p>
        ${list('LEADERS', o.leaders, l => `<div class="nv-row"><button class="entity" data-p="${esc(l.id)}">${esc(l.name)}</button><span class="muted">${esc(span(l))}</span></div>`)}
        ${list('TERRITORY', o.corridors, c => `<div class="nv-row"><button class="entity" data-card="${esc(c.id)}">${esc(c.name)}</button><span class="muted">${esc(span(c))}</span></div>`)}
        ${list('COMPANIES', o.companies, c => `<div class="nv-row"><button class="entity" data-card="${esc(c.id)}">${esc(c.name)}</button><span class="muted">${c.predicate === 'owns' ? 'owned by' : 'fronted by'} ${esc(c.person_name)}</span></div>`)}
        ${list('ALLIANCES AND SPLITS', o.allies, a => `<div class="nv-row"><button class="entity" data-o="${esc(a.id)}"><i style="background:${orgColor[a.id]}"></i>${esc(a.name)}</button><span class="muted">${a.predicate === 'allied_with' ? 'allied' : 'split from'} · ${esc(span(a))}</span></div>`)}
        ${list(cw('CALLS WITH OTHER ORGANIZATIONS'), others, x => `<div class="nv-row"><button class="entity" data-o="${esc(x.id)}"><i style="background:${orgColor[x.id]}"></i>${esc(byId[x.id].name)}</button><span></span><b>${x.n}</b></div>`)}
        ${list('ITS CONNECTORS', connectors, p => row(p.id, String(cross[p.id]), cw('calls outside')))}
        <p class="nv-actions"><button class="preset" data-card="${esc(so)}">Details and aliases</button><button class="preset" data-nvclear="1">Clear selection</button></p>`;
      return;
    }
    const ranked = Object.entries(pairTotals).sort((a, b) => b[1] - a[1]);
    $('#nv-side').innerHTML = `<div class="eyebrow">BETWEEN ORGANIZATIONS · ${esc(period().toUpperCase())}</div><h2>${real() ? 'Who emails across' : 'Who talks across'}</h2>
      ${ranked.length ? ranked.map(([k, n]) => { const [a, b] = k.split('|'); return `<div class="nv-row"><span><button class="entity" data-o="${esc(a)}"><i style="background:${orgColor[a]}"></i>${esc(byId[a].name)}</button><br><button class="entity" data-o="${esc(b)}"><i style="background:${orgColor[b]}"></i>${esc(byId[b].name)}</button></span><span></span><b>${n}</b></div>`; }).join('') : `<p class="muted">${real() ? 'No emails between organizations in this period.' : 'No calls between organizations are accessible in this period.'}</p>`}
      ${crossPairs.length ? `<div class="nv-h">BUSIEST CONNECTIONS</div>${crossPairs.slice().sort((a, b) => b.n - a.n).slice(0, 5).map(p => `<div class="nv-row"><span><button class="entity" data-p="${esc(p.a)}"><i style="background:${colorOf(p.a)}"></i>${esc(byId[p.a].name)}</button><br><button class="entity" data-p="${esc(p.b)}"><i style="background:${colorOf(p.b)}"></i>${esc(byId[p.b].name)}</button></span><span></span><b>${p.n}</b></div>`).join('')}` : ''}
      <p class="muted" style="font-size:12px;margin-top:16px">Click a circle for an organization's leaders, territory and companies. Click a dot for a person.</p>`;
  }

  /* ---------- Calls ---------- */
  function drawCalls() {
    const d = NV.data, cx = W / 2, cy = H / 2, R = 232, pos = {};
    const orgOrder = Object.fromEntries(d.orgs.slice().sort((a, b) => a.name.localeCompare(b.name)).map((o, i) => [o.id, i]));
    const ppl = d.people.filter(p => p.calls).sort((a, b) => (orgOrder[a.domain] ?? 99) - (orgOrder[b.domain] ?? 99) || b.calls - a.calls);
    const nums = d.numbers.slice().sort((a, b) => b.calls - a.calls), ring = [...ppl, ...nums];
    if (!ring.length) {
      $('#nv-canvas').innerHTML = T(W / 2, H / 2, 'nv-sub', d.years.length ? cw(`No calls in ${period()}.`) : real() ? 'No emails carry a date.' : 'Call records are not available at this access level.', 'text-anchor="middle" style="font-size:15px"');
      $('#nv-lead').textContent = cw('People sit around the ring, grouped by organization; a thicker line means more calls.'); $('#nv-side').innerHTML = key(); return;
    }
    const wt = n => (byId[n.id].kind === 'person' ? 1 : 0.3), total = ring.reduce((t, n) => t + wt(n), 0); let acc = 0;
    ring.forEach(n => { const a = -Math.PI / 2 + (acc + wt(n) / 2) * 2 * Math.PI / total; acc += wt(n); pos[n.id] = { x: cx + R * Math.cos(a), y: cy + R * Math.sin(a), a }; });
    const sp = selPerson(), so = selOrg(), lit = p => (sp ? touches(p, sp) : so ? inOrg(p.a, so) || inOrg(p.b, so) : true);
    const mx = Math.max(1, ...d.pairs.map(p => p.n)), rank = p => (crossOrg(p) ? 2 : isPerson(p.a) && isPerson(p.b) ? 1 : 0);
    let s = '';
    d.pairs.slice().sort((a, b) => rank(a) - rank(b) || a.n - b.n).forEach(p => {
      const A = pos[p.a], B = pos[p.b]; if (!A || !B) return;
      const k = rank(p), col = k === 2 ? AMBER() : k === 1 ? colorOf(p.a) : GREY(), on = lit(p), base = k === 2 ? 0.8 : k === 1 ? 0.38 : 0.13;
      s += `<path d="M${A.x.toFixed(1)},${A.y.toFixed(1)} Q${cx},${cy} ${B.x.toFixed(1)},${B.y.toFixed(1)}" fill="none" stroke="${col}" stroke-opacity="${(on ? (sp || so ? Math.max(base, 0.7) : base) : 0.04).toFixed(2)}" stroke-width="${((k ? 0.6 : 0.4) + (k ? 4.6 : 2.2) * Math.sqrt(p.n / mx)).toFixed(1)}"><title>${esc(byId[p.a].name)} and ${esc(byId[p.b].name)}: ${plural(p.n, cw('call'))}, ${p.first} to ${p.last}</title></path>`;
    });
    const arc = (items, col) => { if (!items.length) return; const pad = Math.PI / total * wt(items[0]) * 0.8, a0 = pos[items[0].id].a - pad, a1 = pos[items[items.length - 1].id].a + pad, r = R - 13; s += `<path d="M${(cx + r * Math.cos(a0)).toFixed(1)},${(cy + r * Math.sin(a0)).toFixed(1)} A${r},${r} 0 ${a1 - a0 > Math.PI ? 1 : 0} 1 ${(cx + r * Math.cos(a1)).toFixed(1)},${(cy + r * Math.sin(a1)).toFixed(1)}" fill="none" stroke="${col}" stroke-width="4" stroke-opacity="0.85" stroke-linecap="round"/>`; };
    const groups = {}; ppl.forEach(p => (groups[p.domain || ''] = groups[p.domain || ''] || []).push(p));
    Object.entries(groups).forEach(([g, m]) => arc(m, g ? orgColor[g] : GREY())); arc(nums, GREY());
    // Names: the selected person and their contacts first, then the busiest, skipping any that would overlap one already placed.
    const want = []; if (sp) { want.push(sp); d.pairs.filter(p => touches(p, sp)).sort((a, b) => b.n - a.n).forEach(p => want.push(p.a === sp ? p.b : p.a)); }
    ppl.slice().sort((a, b) => b.calls - a.calls).forEach(p => want.push(p.id));
    const named = new Set(), gap = 11.5 / (R + 13);
    want.forEach(id => { if (named.size >= 40 || named.has(id) || !pos[id]) return; const a = pos[id].a; for (const o of named) { let dlt = Math.abs(pos[o].a - a); if (dlt > Math.PI) dlt = 2 * Math.PI - dlt; if (dlt < gap) return; } named.add(id); });
    const mxCalls = Math.max(1, ...ring.map(n => n.calls));
    ring.forEach(n => {
      const P = pos[n.id], isP = byId[n.id].kind === 'person', r = isP ? 3 + 5.5 * Math.sqrt(n.calls / mxCalls) : 3;
      const on = sp ? n.id === sp || d.pairs.some(x => touches(x, sp) && touches(x, n.id)) : so ? byId[n.id].domain === so || d.pairs.some(x => touches(x, n.id) && (inOrg(x.a, so) || inOrg(x.b, so))) : true;
      s += `<circle cx="${P.x.toFixed(1)}" cy="${P.y.toFixed(1)}" r="${(n.id === sp ? r + 2 : r).toFixed(1)}" fill="${colorOf(n.id)}" fill-opacity="${on ? 1 : 0.3}" class="nv-dot${n.id === sp ? ' sel' : ''}" data-p="${esc(n.id)}"><title>${esc(byId[n.id].name)}${isP ? '' : ' (nobody has reported who uses this number)'} · ${plural(n.calls, cw('call'))}</title></circle>`;
      if (named.has(n.id) && on) { const deg = P.a * 180 / Math.PI, flip = Math.cos(P.a) < 0; s += `<text class="nv-name" transform="translate(${(cx + (R + 13) * Math.cos(P.a)).toFixed(1)},${(cy + (R + 13) * Math.sin(P.a)).toFixed(1)}) rotate(${(flip ? deg + 180 : deg).toFixed(1)})" text-anchor="${flip ? 'end' : 'start'}" dominant-baseline="middle">${esc(short(byId[n.id].name, 26))}</text>`; }
    });
    $('#nv-canvas').innerHTML = s;
    $('#nv-lead').textContent = `People sit around the ring, grouped by organization; a thicker line means more ${cw('calls')}. ${cw('Calls')} between two organizations are amber. ${real() ? '' : 'Grey dots are numbers nobody has reported on, so they stay numbers. '}${period() === 'all years' ? 'All years' : 'In ' + period()}: ${plural(d.calls, cw('call'))} among ${plural(ppl.length, 'person')}${real() ? '' : ' and ' + plural(nums.length, 'unattributed number')}.`;
    if (sp) { $('#nv-side').innerHTML = personCard(sp) + key(); return; }
    const pp = d.pairs.filter(p => isPerson(p.a) && isPerson(p.b) && (!so || inOrg(p.a, so) || inOrg(p.b, so))).sort((a, b) => b.n - a.n);
    const two = p => `<div class="nv-row"><span><button class="entity" data-p="${esc(p.a)}"><i style="background:${colorOf(p.a)}"></i>${esc(byId[p.a].name)}</button><br><button class="entity" data-p="${esc(p.b)}"><i style="background:${colorOf(p.b)}"></i>${esc(byId[p.b].name)}</button></span><span></span><b>${p.n}</b></div>`;
    $('#nv-side').innerHTML = `<div class="eyebrow">${so ? esc(byId[so].name.toUpperCase()) + ' · ' : ''}${esc(period().toUpperCase())}</div><h2>Busiest pairs</h2>${pp.slice(0, 6).map(two).join('') || `<p class="muted">${cw('No calls between identified people in this period.')}</p>`}
      <div class="nv-h">BUSIEST ACROSS ORGANIZATIONS</div>${pp.filter(crossOrg).slice(0, 6).map(two).join('') || '<p class="muted">None in this period.</p>'}${key()}
      <p class="nv-actions">${so ? '<button class="preset" data-nvclear="1">Clear selection</button>' : ''}</p><p class="muted" style="font-size:12px">Click a dot to follow one person's ${cw('calls')}.</p>`;
  }

  /* ---------- People ---------- */
  function defaultPerson() {
    const d = NV.data, so = selOrg();
    if (so) { const o = byId[so], l = o.leaders.filter(x => !x.until || x.until >= '2027').pop() || o.leaders[o.leaders.length - 1]; if (l && byId[l.id]) return l.id; }
    const top = d.people.filter(p => !so || p.domain === so).sort((a, b) => b.calls - a.calls)[0] || d.people[0];
    return top ? top.id : null;
  }
  async function drawPeople() {
    let id = selPerson();
    if (id && byId[id].kind !== 'person') id = null;
    // A large dataset's overview holds only its busiest people; the person a question named, or one clicked here,
    // is shown all the same, because this view loads its own data for whoever is in the middle.
    if (!id) id = NV.person || defaultPerson();
    if (!id) { $('#nv-canvas').innerHTML = ''; $('#nv-side').innerHTML = '<p class="muted">No accessible person.</p>'; return; }
    NV.person = id;
    const seq = NV.seq, cx = W / 2, cy = H / 2 - 6;
    let d, e;
    try { [d, e] = await Promise.all([api(`/api/explore?persona=${persona()}&hops=1&limit=1500&center=${encodeURIComponent(id)}${win()}`), api(`/api/entity/${encodeURIComponent(id)}?persona=${persona()}`)]); }
    catch (err) { if (seq !== NV.seq || NV.view !== 'people') return; d = { nodes: [], edges: [] }; const k = byId[id] || { id, name: id }; e = { ...k, aliases: [], domain_name: k.domain && byId[k.domain] ? byId[k.domain].name : '' }; }
    if (seq !== NV.seq || NV.view !== 'people' || NV.person !== id) return;
    const N = Object.fromEntries(d.nodes.map(n => [n.id, n])); d.nodes.forEach(n => { names[n.id] = names[n.id] || n; });
    const g = { org: {}, co: {}, ev: {}, ph: {}, pe: {} }, facts = [];
    d.edges.forEach(f => {
      if (f.subject !== id && f.object !== id) return;
      const o = N[f.subject === id ? f.object : f.subject]; if (!o) return;
      const lab = f.predicate.replace(/_/g, ' '), when = { from: f.date, until: f.until_date };
      if (isComm(f.predicate)) { const x = g.pe[o.id] = g.pe[o.id] || { o, n: 0, first: f.date, last: f.date }; x.n += f.count || 1; if (f.date < x.first) x.first = f.date; if (f.date > x.last) x.last = f.date; return; }
      const bucket = o.kind === 'organization' ? g.org : o.kind === 'company' ? g.co : o.kind === 'identifier' ? g.ph : g.ev;
      const x = bucket[o.id] = bucket[o.id] || { o, labs: [], first: f.date, last: f.date, n: 0, facts: [] };
      if (!x.labs.some(l => l.lab === lab)) x.labs.push({ lab, ...when }); x.n++; x.facts.push(f); if (f.date < x.first) x.first = f.date; if (f.date > x.last) x.last = f.date;
    });
    const orgs = Object.values(g.org), cos = Object.values(g.co), evsAll = Object.values(g.ev).sort((a, b) => (a.first < b.first ? 1 : -1)), evs = evsAll.slice(0, 7).reverse(), phs = Object.values(g.ph).sort((a, b) => (a.first < b.first ? -1 : 1)).slice(-5);
    const called = Object.values(g.pe).sort((a, b) => b.n - a.n), top = called.filter(x => x.o.kind === 'person').slice(0, 8), mxn = Math.max(1, ...top.map(x => x.n));
    const nodeColor = o => (o.kind === 'organization' ? orgColor[o.id] || GREY() : o.kind === 'person' ? (o.domain && orgColor[o.domain]) || GREY() : o.kind === 'company' ? (light() ? '#b8741f' : '#e6a85c') : o.kind === 'identifier' ? (light() ? '#7a4fc2' : '#c9a3f0') : GREY());
    let lines = '', nodes = '';
    const at = (deg, rad) => { const a = deg * Math.PI / 180; return [cx + rad * Math.cos(a), cy + rad * Math.sin(a) * 0.9]; };
    const fan = (items, a0, a1, rad, f) => items.forEach((it, i) => { const deg = items.length === 1 ? (a0 + a1) / 2 : a0 + (a1 - a0) * i / (items.length - 1), [x, y] = at(deg, typeof rad === 'function' ? rad(i) : rad); f(it, x, y, i); });
    const edge = (x, y, col, w, lab, t = 0.56, op = 0.75) => { lines += `<line x1="${cx}" y1="${cy}" x2="${x.toFixed(1)}" y2="${y.toFixed(1)}" stroke="${col}" stroke-opacity="${op}" stroke-width="${w}" stroke-linecap="round"/>`; if (lab) nodes += T(cx + (x - cx) * t, cy + (y - cy) * t - 4, 'nv-elabel', lab, 'text-anchor="middle"'); };
    const node = (o, x, y, r, sub, attr) => { nodes += `<circle cx="${x.toFixed(1)}" cy="${y.toFixed(1)}" r="${r}" fill="${nodeColor(o)}" class="nv-dot" ${attr}><title>${esc(o.name)}</title></circle>` + T(x, y + r + 13, 'nv-name', short(o.name, 30), 'text-anchor="middle"') + (sub ? T(x, y + r + 25, 'nv-elabel', sub, 'text-anchor="middle"') : ''); };
    const evName = () => (real() ? 'DEALS AND MEETINGS' : 'EVENTS');
    const sect = (deg, rad, txt) => { const [x, y] = at(deg, rad); nodes += T(x, y, 'nv-sect', txt, 'text-anchor="middle"'); };
    fan(orgs, -105, -75, 300, (it, x, y) => { edge(x, y, orgColor[it.o.id] || GREY(), 2.5, null); it.labs.forEach((l, i) => { nodes += T(cx + 12, cy - 150 + i * 14, 'nv-elabel', `${l.lab} ${span(l)}`); }); node(it.o, x, y, 14, '', `data-o="${esc(it.o.id)}"`); });
    if (orgs.length) sect(-90, 368, 'ORGANIZATION');
    fan(cos, -38, -8, 340, (it, x, y) => { edge(x, y, nodeColor(it.o), 2, it.labs.map(l => l.lab + ' · ' + l.from).join(', ')); node(it.o, x, y, 9, it.o.place, `data-card="${esc(it.o.id)}"`); });
    if (cos.length) sect(-23, 455, 'COMPANIES');
    fan(evs, 8, 74, i => (i % 2 ? 340 : 240), (it, x, y) => { edge(x, y, GREY(), 1.2, null, 0.5, 0.5); node(it.o, x, y, 6, `${it.labs.map(l => l.lab.replace(/ in$/, '')).join(', ')} · ${it.first}`, `data-card="${esc(it.o.id)}"`); });
    if (evsAll.length) nodes += T(W - 18, H - 14, 'nv-sect', evsAll.length > evs.length ? `${evName()} · LATEST ${evs.length} OF ${evsAll.length}` : evName(), 'text-anchor="end"');
    fan(phs, 102, 136, 325, (it, x, y) => { edge(x, y, nodeColor(it.o), 1.2, null, 0.5, 0.55); node(it.o, x, y, 5.5, it.n > 1 ? `reported ${it.n}× · ${it.first.slice(0, 4)}–${it.last.slice(0, 4)}` : 'reported ' + it.first, `data-card="${esc(it.o.id)}"`); });
    if (phs.length) nodes += T(cx - 150, H - 40, 'nv-sect', 'NUMBERS AND ACCOUNTS REPORTED AS THEIRS', 'text-anchor="middle"');
    fan(top, 158, 244, 345, (it, x, y) => { edge(x, y, AMBER(), (1.2 + 7 * Math.sqrt(it.n / mxn)).toFixed(1), '×' + it.n, 0.6, 0.7); node(it.o, x, y, 7.5, it.o.domain_name || '', `data-p="${esc(it.o.id)}"`); });
    if (top.length) nodes += T(18, 26, 'nv-sect', cw('MOST CALLS WITH'));
    const col = colorOf(id), aka = (e.aliases || []).slice(0, 3).join(', ');
    nodes += `<circle cx="${cx}" cy="${cy}" r="24" fill="${col}" class="nv-dot sel center"/>` + T(cx, cy + 43, 'nv-centername', e.name, 'text-anchor="middle"') + T(cx, cy + 58, 'nv-elabel', `${e.place || ''}${aka ? ' · also known as ' + aka : ''}`, 'text-anchor="middle"');
    const rest = called.length - top.length, restNums = called.filter(x => x.o.kind !== 'person').length;
    if (rest > 0) nodes += T(18, H - 14, 'nv-elabel', `+ ${rest} more ${cw('call')} contact${rest === 1 ? '' : 's'}${restNums ? ` (${restNums} of them numbers nobody has reported on)` : ''}; the ${cw('Calls')} view shows them all.`);
    if (!d.edges.length) nodes += T(cx, cy + 90, 'nv-sub', `Nothing is reported about this person in ${period()}.`, 'text-anchor="middle"');
    $('#nv-canvas').innerHTML = lines + nodes;
    $('#nv-lead').textContent = real() ? `One person in the middle, with what the emails say about them grouped around: organization, deals and meetings, and the people they email most. Click anyone to move to them. Showing ${period()}.` : `One person in the middle, with what the reporting says about them grouped around: organization, companies, events, the numbers reported as theirs, and the people they talk to most. Click anyone to move to them. Showing ${period()}.`;
    const sec = (title, items, f) => (items.length ? `<div class="nv-h">${title}</div>${items.map(f).join('')}` : '');
    const cites = it => `<div class="nv-cites">${citations({ citations: it.facts[0].citations.slice(0, 2) })}</div>`;
    $('#nv-side').innerHTML = `<div class="eyebrow">PERSON${e.domain_name ? ' · ' + esc(e.domain_name.toUpperCase()) : ''}</div><h2>${esc(e.name)}</h2><p class="muted">${esc(e.place || '')}${(e.aliases || []).length ? ' · also known as ' + esc(e.aliases.join(', ')) : ''}</p>
      <form id="nv-find" class="nv-find"><input id="nv-person" list="nv-people" placeholder="Go to another person" autocomplete="off" aria-label="Go to another person"><datalist id="nv-people">${NV.data.people.slice().sort((a, b) => a.name.localeCompare(b.name)).map(p => `<option value="${esc(p.name)}">`).join('')}</datalist><button class="preset">Go</button></form>
      ${sec('ORGANIZATION', orgs, it => `<div class="nv-fact"><button class="entity" data-o="${esc(it.o.id)}">${esc(it.o.name)}</button><span class="muted">${it.labs.map(l => esc(l.lab + ' ' + span(l))).join('<br>')}</span>${cites(it)}</div>`)}
      ${sec('COMPANIES', cos, it => `<div class="nv-fact"><button class="entity" data-card="${esc(it.o.id)}">${esc(it.o.name)}</button><span class="muted">${it.labs.map(l => esc(l.lab + ' · ' + l.from)).join('<br>')}</span>${cites(it)}</div>`)}
      ${sec(`${evName()} (${evsAll.length})`, evsAll, it => `<div class="nv-fact"><button class="entity" data-card="${esc(it.o.id)}">${esc(it.o.name)}</button><span class="muted">${esc(it.labs.map(l => l.lab).join(', '))} · ${it.first}</span>${cites(it)}</div>`)}
      ${sec('NUMBERS AND ACCOUNTS', Object.values(g.ph), it => `<div class="nv-fact"><button class="entity" data-card="${esc(it.o.id)}">${esc(it.o.name)}</button><span class="muted">reported ${it.n}× · ${it.first} to ${it.last}</span>${cites(it)}</div>`)}
      ${sec(cw(`CALLS (${called.length} contacts)`), called.slice(0, 12), x => `<div class="nv-row"><button class="entity" data-p="${esc(x.o.id)}"><i style="background:${nodeColor(x.o)}"></i>${esc(x.o.name)}</button><span class="muted">${x.first.slice(0, 4)}–${x.last.slice(0, 4)}</span><b>${x.n}</b></div>`)}
      <p class="nv-actions"><button class="preset" data-nvgo="calls">${cw('Show in Calls')}</button><button class="preset" data-nvgo="orgs">Show in Organizations</button><button class="preset" data-card="${esc(id)}">Details and aliases</button></p>`;
  }

  /* ---------- wiring ---------- */
  function select(id) { NV.sel = NV.sel === id && NV.view !== 'people' ? null : id; if (id && byId[id] && byId[id].kind === 'person') NV.person = id; draw(); }
  function go(view) { NV.view = view; draw(); }
  const net = $('#network');
  net.addEventListener('click', e => {
    const t = e.target.closest('[data-nv],[data-nvgo],[data-nvclear],[data-nvreset],[data-p],[data-o],#nv-allyears');
    if (!t) { if (e.target.closest('#nv-canvas') && NV.view !== 'people' && NV.sel) { NV.sel = null; draw(); } return; }
    if (t.dataset.nvreset) { NV.q = null; NV.sel = null; NV.person = null; NV.view = 'orgs'; setPeriod(null); return; }
    if (t.id === 'nv-allyears') { setPeriod(null); return; }
    if (t.dataset.nv) { go(t.dataset.nv); return; }
    if (t.dataset.nvgo) { go(t.dataset.nvgo); return; }
    if (t.dataset.nvclear) { NV.sel = null; draw(); return; }
    if (t.dataset.p && !byId[t.dataset.p]) { if (NV.view === 'people') { NV.sel = null; NV.person = t.dataset.p; draw(); } return; }
    if (t.dataset.p) { if (NV.view === 'people' && byId[t.dataset.p].kind !== 'person') return; select(t.dataset.p); return; }
    if (t.dataset.o) { if (!byId[t.dataset.o]) return; NV.sel = t.dataset.o; if (NV.view === 'people') NV.view = 'orgs'; draw(); }
  });
  net.addEventListener('submit', e => {
    if (e.target.id !== 'nv-find') return; e.preventDefault();
    const v = $('#nv-person').value.trim().toLowerCase(), p = NV.data.people.find(x => x.name.toLowerCase() === v) || NV.data.people.find(x => x.name.toLowerCase().includes(v));
    if (p && v) select(p.id);
  });
  const yrs = $('#nv-years');
  yrs.addEventListener('pointerdown', e => { const y = yearAt(e); if (y) { dragYear = { a: y, b: y }; e.preventDefault(); } });
  yrs.addEventListener('pointermove', e => { if (!dragYear) return; const y = yearAt(e); if (y && y !== dragYear.b) { dragYear.b = y; const lo = Math.min(dragYear.a, y), hi = Math.max(dragYear.a, y); yrs.querySelectorAll('.nv-year').forEach(g => g.classList.toggle('drag', Number(g.dataset.year) >= lo && Number(g.dataset.year) <= hi)); } });
  window.addEventListener('pointerup', () => { if (!dragYear) return; const { a, b } = dragYear; dragYear = null; if (a === b && NV.from === a && NV.to === a) setPeriod(null); else setPeriod(a, b); });
  $('#theme').addEventListener('click', () => { if (NV.data) { index(); if (!net.classList.contains('hide')) draw(); } });

  window.NV = {
    open() { if (!NV.loaded) load(); else draw(); },
    reset() { NV.loaded = false; NV.data = null; NV.sel = null; NV.person = null; NV.q = null; if (!net.classList.contains('hide')) load(); },
    // Called after every Workspace answer: point all three views at what the question was about, and load it in the background.
    focus(question, entities) {
      const years = (question.match(/\b(?:199\d|20[01]\d|202[0-7])\b/g) || []).map(Number), ents = entities || [];
      const person = ents.find(e => e.kind === 'person'), org = ents.find(e => e.kind === 'organization');
      if (!person && !org && !years.length) return;
      NV.q = question; NV.sel = person ? person.id : org ? org.id : null; NV.person = person ? person.id : null;
      NV.from = years.length ? Math.min(...years) : null; NV.to = years.length ? Math.max(...years) : null;
      NV.view = /\b(call|calls|called|phone|phones|email|emails|emailed|wrote|talk|talks|talked|contact|contacts|contacted|spoke|speak)\b/i.test(question) ? 'calls' : person ? 'people' : 'orgs';
      load();
    },
    state: NV,
  };
  if (!net.classList.contains('hide')) window.NV.open(); // Network was clicked before this file finished loading
})();
