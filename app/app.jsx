// Client of the Story Engine server (/workspace/story-engine). The server plays the world and everyone in it.
// In ChatGPT or Gemini the chat's own model is the engine (core.py). Mana has no chat model here, so this app uses brain.py on the owner's credits.
// It narrates only what the server says the main character saw.
const WRITER = 'claude-sonnet-5-6';
const num = (id) => parseInt(String(id).replace(/\D/g, ''), 10) || 0;
const rows = (o) => Object.entries(o || {}).filter(([k]) => k !== 'metadata').map(([id, v]) => ({ id, ...v })).sort((a, b) => num(a.id) - num(b.id));
const knows = (f, who) => !!(f.known && f.known[who] && f.known[who].until === undefined);
const holders = (f) => Object.keys(f.known || {}).filter((w) => knows(f, w));
const NARRATE = 'You are the dungeon master of a fantasy adventure. Tell one scene at a time, in the story language, close on the main character, addressed as "you" (informal in Persian). '
  + 'Write 180 to 350 words of vivid, concrete prose. You are given the last lines so far and the new scene. Carry on from those lines without repeating them. '
  + 'Use only what you are given: it is all the main character can perceive or know. Never hint that something is hidden. Add no actions, spoken words or knowledge for anyone beyond it. '
  + 'What is on record about a person is true for good: never contradict it. You may give someone one small lasting detail of looks or habit that fits. Let a shared past be felt without explaining it. '
  + 'If the dice are given, make their result felt in what happens, but never mention dice, numbers, hit points or rules. If the hero goes down, stop on that moment and do not say whether they live. '
  + 'Do not recap, do not explain feelings the scene already shows, and do not state the coming choice or list options. End on the live moment. Prose only: no title, headings or notes.';
async function narrate(url, view, tail, onText, signal) {
  const b = view.beats[view.beats.length - 1];
  const user = 'Language: ' + view.language + '\nStory: ' + view.title + '\nMain character: ' + JSON.stringify(view.main_character) + '\nTime: ' + view.time + '\nPlace: ' + view.place
    + '\nWith them: ' + view.with_them.map((p) => p.name + ' (' + p.who + (p.speaks ? ' Speaks: ' + p.speaks : '') + (p.on_record && p.on_record.length ? ' On record: ' + p.on_record.join(' ') : '') + (p.between_you && p.between_you.length ? ' Between them and the main character: ' + p.between_you.join(' ') : '') + ')').join('\n') + '\nThey know: ' + view.main_character_knows.join(' ')
    + '\n\nLast lines so far:\n' + (tail || 'None. This is the opening.') + '\n\nThe new scene, ' + b.scene + '\n' + (b.main_character_did ? 'What the main character set out to do: ' + b.main_character_did + '\n' : '') + (b.dice ? 'The dice: ' + b.dice + '\n' : '') + 'What happened, in order:\n' + b.perceived.map((x) => '- ' + x).join('\n');
  const r = await fetch(url + '/v1/messages', { method: 'POST', signal, headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ model: WRITER, max_tokens: 6000, stream: true, output_config: { effort: 'low' }, system: NARRATE, messages: [{ role: 'user', content: user }] }) });
  if (!r.ok) throw new Error(r.status === 402 ? 'You are out of Mana credits, so this scene is shown as notes.' : 'The narrator failed (' + r.status + ').');
  const reader = r.body.getReader(); const dec = new TextDecoder(); let buf = '', out = '', stop = '';
  while (true) {
    const { done, value } = await reader.read(); if (done) break;
    buf += dec.decode(value, { stream: true }); const lines = buf.split('\n'); buf = lines.pop();
    for (const l of lines) {
      if (!l.startsWith('data:')) continue; let ev; try { ev = JSON.parse(l.slice(5)); } catch (e) { continue; }
      if (ev.type === 'content_block_delta' && ev.delta.type === 'text_delta') { out += ev.delta.text; onText(out); }
      if (ev.type === 'message_delta' && ev.delta.stop_reason) stop = ev.delta.stop_reason;
    }
  }
  if (stop !== 'end_turn' || !out.trim()) throw new Error('The narrator stopped early.');
  return out.trim();
}

/* ---------- parts ---------- */
const btn = 'inline-flex items-center justify-center rounded-full text-[13px] font-medium px-4 h-9 transition-opacity disabled:opacity-40 focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2';
const Solid = (p) => <button {...p} className={btn + ' ' + (p.className || '')} style={{ background: 'var(--ink)', color: 'var(--bg)' }} />;
const Quiet = (p) => <button {...p} className={'text-[13px] min-h-[36px] underline-offset-4 hover:underline disabled:opacity-40 ' + (p.className || '')} style={{ color: 'var(--mute)' }} />;

const short = (s) => { const t = s.replace(/^(The|A|An) /, ''); const u = t.charAt(0).toUpperCase() + t.slice(1); return u.length > 17 ? u.slice(0, 16) + '…' : u; };
function layoutGraph(ids, links, names, w, h) {
  const n = ids.length; const pos = {}; if (!n) return pos;
  ids.forEach((id, i) => { const a = i * 2.39996; const r = Math.sqrt((i + 0.5) / n); pos[id] = { x: Math.cos(a) * r, y: Math.sin(a) * r }; });
  const k = 0.55; const T = 300;
  for (let t = 0; t < T; t++) {
    const d = {}; ids.forEach((i) => { d[i] = { x: -pos[i].x * 0.35, y: -pos[i].y * 0.35 }; });
    for (let a = 0; a < n; a++) for (let b = a + 1; b < n; b++) {
      const A = pos[ids[a]], B = pos[ids[b]]; const dx = A.x - B.x, dy = A.y - B.y; const m = Math.max(0.02, Math.hypot(dx, dy)); const f = (k * k) / m / m;
      d[ids[a]].x += dx * f; d[ids[a]].y += dy * f; d[ids[b]].x -= dx * f; d[ids[b]].y -= dy * f;
    }
    links.forEach(([a, b]) => { const A = pos[a], B = pos[b]; const dx = A.x - B.x, dy = A.y - B.y; const f = Math.hypot(dx, dy) / k; d[a].x -= dx * f; d[a].y -= dy * f; d[b].x += dx * f; d[b].y += dy * f; });
    const cap = 0.12 * (1 - t / T) + 0.002;
    ids.forEach((i) => { const m = Math.max(1e-6, Math.hypot(d[i].x, d[i].y)); const s = Math.min(m, cap) / m; pos[i].x += d[i].x * s; pos[i].y += d[i].y * s; });
  }
  const X = ids.map((i) => pos[i].x), Y = ids.map((i) => pos[i].y); const x0 = Math.min(...X), x1 = Math.max(...X), y0 = Math.min(...Y), y1 = Math.max(...Y);
  const half = {}; ids.forEach((i, j) => { half[i] = Math.max(10, names[j].length * 3.1 + 4); });
  const keep = (i) => { pos[i].x = Math.min(w - half[i], Math.max(half[i], pos[i].x)); pos[i].y = Math.min(h - 24, Math.max(10, pos[i].y)); };
  ids.forEach((i) => { pos[i].x = 30 + ((pos[i].x - x0) / (x1 - x0 || 1)) * (w - 60); pos[i].y = 12 + ((pos[i].y - y0) / (y1 - y0 || 1)) * (h - 38); keep(i); });
  for (let t = 0; t < 120; t++) {
    let hit = false;
    for (let a = 0; a < n; a++) for (let b = a + 1; b < n; b++) {
      const A = pos[ids[a]], B = pos[ids[b]]; const ox = half[ids[a]] + half[ids[b]] - Math.abs(A.x - B.x); const oy = 33 - Math.abs(A.y - B.y);
      if (ox <= 0 || oy <= 0) continue; hit = true; const sy = A.y <= B.y ? -1 : 1, sx = A.x <= B.x ? -1 : 1;
      if (oy < ox) { A.y += sy * oy * 0.3; B.y -= sy * oy * 0.3; } else { A.x += sx * ox * 0.3; B.x -= sx * ox * 0.3; }
      keep(ids[a]); keep(ids[b]);
    }
    if (!hit) break;
  }
  return pos;
}


// Everything exists, but only what the chosen mind knows is lit and named.
function Lens({ story, lens, setLens }) {
  const box = React.useRef(null); const [w, setW] = React.useState(340); const [pick, setPick] = React.useState(null);
  React.useEffect(() => {
    if (!box.current) return; const ro = new ResizeObserver(([e]) => setW(Math.max(260, Math.round(e.contentRect.width))));
    ro.observe(box.current); return () => ro.disconnect();
  }, []);
  const ents = rows(story.entities); const facts = rows(story.facts); const roles = rows(story.roles);
  const h = Math.round(Math.min(460, Math.max(320, w * 1.05)));
  const key = ents.map((e) => e.id).join() + facts.map((f) => f.s + f.o).join() + w;
  const pos = React.useMemo(() => {
    const has = new Set(ents.map((e) => e.id));
    return layoutGraph(ents.map((e) => e.id), facts.filter((f) => f.o && f.o !== f.s && has.has(f.s) && has.has(f.o)).map((f) => [f.s, f.o]), ents.map((e) => short(e.name)), w, h);
  }, [key]);
  const seen = (f) => (lens === 'all' ? true : knows(f, lens));
  const lit = facts.filter(seen); const names = new Set(); lit.forEach((f) => { names.add(f.s); if (f.o) names.add(f.o); });
  if (story.roles && story.roles[lens]) names.add(lens);
  const nm = (id) => (story.entities[id] ? story.entities[id].name : '');
  const shown = pick && names.has(pick) ? lit.filter((f) => f.s === pick || f.o === pick) : lit;
  const who = lens === 'all' ? 'The world holds' : nm(lens) + ' knows';
  const tabs = [...roles.sort((a, b) => (b.id === story.main) - (a.id === story.main)).map((r) => [r.id, nm(r.id)]), ['all', 'Everything']];
  return (
    <div className="w-full">
      <div className="flex gap-1.5 overflow-x-auto pb-2" style={{ scrollbarWidth: 'none' }} role="tablist" aria-label="Whose knowledge to show">
        {tabs.map(([id, label]) => (
          <button key={id} role="tab" aria-selected={lens === id} onClick={() => { setLens(id); setPick(null); }} className="shrink-0 whitespace-nowrap rounded-full px-3 h-8 text-[13px] border transition-colors"
            style={lens === id ? { background: 'var(--ink)', color: 'var(--bg)', borderColor: 'var(--ink)' } : { borderColor: 'var(--line)', color: 'var(--ink)' }}>{label}</button>
        ))}
      </div>
      <div ref={box} className="w-full">
        <svg width={w} height={h} role="img" aria-label={who + ' ' + lit.length + ' of ' + facts.length + ' facts'} style={{ display: 'block' }}>
          {facts.map((f) => (pos[f.s] && pos[f.o] && f.o !== f.s) ? (
            <line key={f.id} x1={pos[f.s].x} y1={pos[f.s].y} x2={pos[f.o].x} y2={pos[f.o].y} stroke={seen(f) ? 'var(--acc)' : 'var(--faint)'} strokeWidth={seen(f) ? 1.4 : 1}
              strokeDasharray={seen(f) ? 'none' : '1 5'} style={{ opacity: seen(f) ? (pick && f.s !== pick && f.o !== pick ? 0.25 : 0.8) : 0.7, transition: 'opacity .35s, stroke .35s' }} />
          ) : null)}
          {ents.map((e) => {
            const on = names.has(e.id); const p = pos[e.id]; const role = !!(story.roles && story.roles[e.id]);
            return (
              <g key={e.id} onClick={() => on && setPick(pick === e.id ? null : e.id)} style={{ cursor: on ? 'pointer' : 'default' }}>
                <circle cx={p.x} cy={p.y} r="18" fill="transparent" />
                <circle cx={p.x} cy={p.y} r={on ? (role ? 6.5 : 4.5) : 2.5} fill={!on ? 'var(--faint)' : e.id === lens || e.id === pick ? 'var(--acc)' : role ? 'var(--ink)' : 'var(--bg)'} stroke={on ? (e.id === lens || e.id === pick ? 'var(--acc)' : 'var(--ink)') : 'none'} strokeWidth="1.5" style={{ transition: 'r .35s, fill .35s' }} />
                <text x={p.x} y={p.y + 19} textAnchor="middle" fontSize="11" fill="var(--ink)" stroke="var(--bg)" strokeWidth="3" paintOrder="stroke" style={{ opacity: on ? 1 : 0, transition: 'opacity .35s', pointerEvents: 'none' }}>{short(e.name)}</text>
              </g>
            );
          })}
        </svg>
      </div>
      <p className="text-[13px] mt-1 mb-3" style={{ color: 'var(--mute)' }}>{who} {lit.length} of {facts.length} facts{pick && names.has(pick) ? ', ' + shown.length + ' about ' + nm(pick) : ''}.{lens === story.main ? ' The other tabs contain spoilers.' : ''}</p>
      <ul className="m-0 p-0 list-none">
        {shown.slice().reverse().map((f) => (
          <li key={f.id} dir="auto" className="py-2.5 text-[14px] leading-snug border-t" style={{ borderColor: 'var(--line)' }}>
            {f.text}
            <span className="block text-[12px] mt-0.5" style={{ color: 'var(--mute)' }}>
              {lens === 'all' ? (f.holds === false ? (f.ended ? 'No longer true. Still believed by ' : 'Not true. Believed by ') : 'Known by ') + (holders(f).map(nm).join(', ') || 'nobody') : f.known[lens].how}
            </span>
          </li>
        ))}
      </ul>
    </div>
  );
}


function Prose({ text }) {
  return <div dir="auto" style={{ fontFamily: 'ui-serif, "New York", Georgia, "Vazirmatn", serif', fontSize: 17, lineHeight: 1.75 }}>{(text || '').split(/\n\s*\n/).map((p, i) => <p key={i} dir="auto" className="m-0 mb-4" style={{ whiteSpace: 'pre-wrap' }}>{p.replace(/\*\*?|^#+ /g, '')}</p>)}</div>;
}

/* ---------- table: dice, hero, fight ---------- */
const sign = (n) => (n >= 0 ? '+' + n : '−' + Math.abs(n));
const cap = (s) => s.charAt(0).toUpperCase() + s.slice(1);
const calm = () => window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;
const GOOD = ['critical success', 'success', 'it works', 'victory', 'a foe falls', 'stable', 'back up', 'refused death'];
const tone = (o) => (GOOD.includes(o) ? 'var(--acc)' : o === 'near miss' || o === 'the fight goes on' || o === 'the hero wakes' ? 'var(--ink)' : 'var(--bad)');

// The one real object in the app: a d20 that tumbles before it shows what the server rolled.
function D20({ value, live, size = 64, color = 'var(--ink)', faded }) {
  const [face, setFace] = React.useState(live && !calm() ? 1 : value); const [turn, setTurn] = React.useState(0); const [done, setDone] = React.useState(!live || calm());
  React.useEffect(() => {
    if (!live || calm()) { setFace(value); setDone(true); return; }
    setDone(false); let i = 0; let t; const stops = [50, 55, 60, 65, 75, 90, 110, 140, 180, 230];
    const tick = () => { if (i >= stops.length) { setFace(value); setTurn(0); setDone(true); return; } setFace(1 + Math.floor(Math.random() * 20)); setTurn((stops.length - i) * 47); t = setTimeout(tick, stops[i++]); };
    tick(); return () => clearTimeout(t);
  }, [value, live]);
  const p = (r, a) => [50 + r * Math.sin(a * Math.PI / 180), 50 - r * Math.cos(a * Math.PI / 180)].map((x) => x.toFixed(1)).join(',');
  const out = [0, 60, 120, 180, 240, 300].map((a) => p(47, a)); const tri = [0, 120, 240].map((a) => p(29, a));
  return (
    <svg width={size} height={size} viewBox="0 0 100 100" role="img" aria-label={done ? 'd20 shows ' + value : 'd20 rolling'} className="shrink-0" style={{ opacity: faded ? 0.35 : 1 }}>
      <g fill="none" stroke={done ? color : 'var(--mute)'} strokeWidth="2.6" strokeLinejoin="round" style={{ transform: 'rotate(' + turn + 'deg)', transformOrigin: '50px 50px', transition: 'transform .12s linear, stroke .3s' }}>
        <polygon points={out.join(' ')} fill="var(--soft)" /><polygon points={tri.join(' ')} fill="var(--bg)" />
        {[0, 1, 2].map((i) => <g key={i}><path d={'M' + tri[i] + 'L' + out[i * 2]} /><path d={'M' + tri[i] + 'L' + out[(i * 2 + 5) % 6]} strokeWidth="1.6" /><path d={'M' + tri[i] + 'L' + out[(i * 2 + 1) % 6]} strokeWidth="1.6" /></g>)}
      </g>
      <text x="50" y="58" textAnchor="middle" fontSize="23" fontWeight="650" fill={done ? color : 'var(--mute)'} style={{ fontVariantNumeric: 'tabular-nums' }}>{face}</text>
    </svg>
  );
}
function Log({ lines }) {
  const [all, setAll] = React.useState(false); const cut = lines.length > 7 && !all;
  return <div className="mt-3 text-[13.5px] leading-relaxed" style={{ color: 'var(--mute)' }}><ul className="m-0 p-0 list-none">{(cut ? lines.slice(0, 5) : lines).map((l, i) => <li key={i}><bdi>{l}</bdi></li>)}</ul>{cut && <button onClick={() => setAll(true)} className="min-h-[36px] underline underline-offset-4" style={{ color: 'var(--ink)' }}>Show all {lines.length} blows</button>}</div>;
}
function Roll({ roll, live }) {
  const [shown, setShown] = React.useState(!live || calm());
  React.useEffect(() => { if (!live || calm()) { setShown(true); return; } setShown(false); const t = setTimeout(() => setShown(true), 1150); return () => clearTimeout(t); }, [roll.keep, roll.total, live]);
  if (roll.keep === undefined && !roll.power && !(roll.log || []).length) return null;
  const c = tone(roll.outcome); const other = roll.dice && roll.dice.length > 1 ? roll.dice.find((x) => x !== roll.keep) : undefined; const saves = ['strength', 'dexterity', 'constitution', 'intelligence', 'wisdom', 'charisma'];
  const name = roll.check === 'none' ? '' : cap(roll.check) + (saves.includes(roll.check) ? ' save' : '');
  return (
    <div className="mb-6">
      <div className="flex items-center gap-3">
        {roll.keep !== undefined && <D20 value={roll.keep} live={live} color={c} />}
        {other !== undefined && <D20 value={other} live={live} size={40} faded />}
        <div className="min-w-0" style={{ opacity: shown ? 1 : 0, transition: 'opacity .3s' }}>
          <p className="m-0 text-[17px] font-semibold leading-tight" style={{ color: c }}>{cap(roll.outcome)}</p>
          <p className="m-0 mt-1 text-[13px] leading-snug" style={{ color: 'var(--mute)', fontVariantNumeric: 'tabular-nums' }}>{[roll.power, name].filter(Boolean).join(', ')}{roll.keep !== undefined && <React.Fragment>: {roll.keep} {sign(roll.bonus)} = {roll.total} against {roll.dc}</React.Fragment>}</p>
        </div>
      </div>
      {shown && (roll.log || []).length > 0 && <Log lines={roll.log} />}
    </div>
  );
}
function Meter({ value, max, color = 'var(--acc)', h = 6, label }) {
  return <div role="meter" aria-label={label} aria-valuenow={value} aria-valuemin={0} aria-valuemax={max} className="w-full rounded-full overflow-hidden" style={{ height: h, background: 'var(--line)' }}><div style={{ width: Math.max(0, Math.min(100, (100 * value) / max)) + '%', height: '100%', background: color, transition: 'width .6s' }} /></div>;
}
const Pips = ({ n, max }) => <span className="inline-flex gap-1 align-middle" aria-hidden="true">{Array.from({ length: max }, (_, i) => <span key={i} className="w-2 h-2 rounded-full border" style={{ borderColor: 'var(--ink)', background: i < n ? 'var(--ink)' : 'transparent' }} />)}</span>;
// Tokens of Fate are diamonds, so they never read as power points.
const Fates = ({ n, max = 3, size = 9 }) => <span className="inline-flex gap-1 align-middle" aria-hidden="true">{Array.from({ length: max }, (_, i) => <span key={i} className="border" style={{ width: size, height: size, transform: 'rotate(45deg) scale(.86)', borderRadius: 1.5, borderColor: i < n ? 'var(--acc)' : 'var(--faint)', background: i < n ? 'var(--acc)' : 'transparent' }} />)}</span>;
function Strip({ s }) {
  const low = s.hp <= s.max_hp / 2;
  return <div className="flex items-center gap-4 px-5 h-9 border-b text-[12.5px] whitespace-nowrap" style={{ borderColor: 'var(--line)', fontVariantNumeric: 'tabular-nums' }}>
    <span className="flex items-center gap-2 flex-1 min-w-0"><span style={{ color: low ? 'var(--bad)' : 'var(--ink)' }}>{s.hp}/{s.max_hp} HP</span><Meter value={s.hp} max={s.max_hp} color={low ? 'var(--bad)' : 'var(--acc)'} label="Hit points" /></span>
    <span className="flex items-center gap-1.5" aria-label={s.points + ' of ' + s.max_points + ' ' + s.points_name}>{s.points_name} <Pips n={s.points} max={s.max_points} /></span>
    {s.stakes === 'fate' ? <span className="flex items-center gap-1.5" aria-label={s.fate + ' Tokens of Fate'}>Fate <Fates n={s.fate} /></span> : <span style={{ color: 'var(--mute)' }}>{s.stakes === 'mortal' ? 'Real death' : 'No death'}</span>}
  </div>;
}
function Foes({ foes }) {
  return <ul className="m-0 mb-5 p-0 list-none flex flex-col gap-3">{foes.map((f, i) => <li key={i}><div className="flex items-baseline justify-between gap-3 text-[14px] mb-1.5"><bdi className="font-medium">{f.name}</bdi><span className="text-[13px]" style={{ color: 'var(--mute)' }}>{f.shape}</span></div><Meter value={f.left} max={1} color="var(--bad)" label={f.name} /></li>)}</ul>;
}
function Party({ party }) {
  return <ul className="m-0 mb-5 p-0 list-none flex flex-col gap-3">{party.map((a) => { const down = a.hp <= 0; const low = a.hp <= a.max_hp / 2; return <li key={a.id}><div className="flex items-baseline justify-between gap-3 text-[14px] mb-1.5"><span className="min-w-0"><bdi className="font-medium">{a.name}</bdi> <span style={{ color: 'var(--mute)' }}>{a.role}{a.here ? '' : ', elsewhere'}</span></span><span className="text-[13px] shrink-0" style={{ color: down || low ? 'var(--bad)' : 'var(--mute)', fontVariantNumeric: 'tabular-nums' }}>{down ? (a.saves >= 3 ? 'down, stable' : 'dying, ' + a.fails + ' of 3 failures') : a.hp + '/' + a.max_hp + ' HP'}</span></div><Meter value={a.hp} max={a.max_hp} color={low ? 'var(--bad)' : 'var(--acc)'} label={a.name} /></li>; })}</ul>;
}
const Marks = ({ n, color, label }) => <div className="flex items-center justify-between gap-4 text-[14px]" role="img" aria-label={n + ' of 3 ' + label}><span>{cap(label)}</span><span className="flex gap-2">{[0, 1, 2].map((i) => <span key={i} className="w-4 h-4 rounded-full border-2" style={{ borderColor: i < n ? color : 'var(--faint)', background: i < n ? color : 'transparent', transition: 'background .3s' }} />)}</span></div>;
function Dying({ d, name, save, rolling, onChoose, ready }) {
  const [sure, setSure] = React.useState(false); const last = d.last_chance; const die = save && save.die !== undefined ? save : null;
  return <div>
    <h2 className="text-[22px] leading-tight font-semibold m-0" style={{ color: 'var(--bad)' }}>{last ? 'Third failure' : <React.Fragment><bdi>{name}</bdi> is dying</React.Fragment>}</h2>
    <p className="text-[14px] leading-relaxed mt-1.5 mb-5" style={{ color: 'var(--mute)' }}>{last ? 'Only a Token of Fate can stop this now.' : '10 or more is a success. Three successes and you live, three failures and you die.' + (d.companion_beside_you ? ' A companion is beside you, so you roll two dice and keep the better one.' : '')}</p>
    <div className="flex items-center gap-6 mb-6"><D20 key={die ? d.rolls.length : 'idle'} value={die ? die.die : 20} live={!!die} size={92} faded={!die} color={die ? (die.die >= 10 ? 'var(--acc)' : 'var(--bad)') : 'var(--ink)'} />
      <div className="flex-1 flex flex-col gap-3" style={{ opacity: rolling ? 0.35 : 1, transition: 'opacity .3s' }}><Marks n={d.successes} color="var(--acc)" label="successes" /><Marks n={d.failures} color="var(--bad)" label="failures" /></div></div>
    <div className="flex flex-col gap-2">
      {!last && <Solid className="w-full" disabled={rolling || !ready} onClick={() => onChoose('roll')}>Roll a death save</Solid>}
      {d.fate_tokens > 0 && <button disabled={rolling || !ready} onClick={() => onChoose('spend_fate')} className={btn + ' w-full border disabled:opacity-50 flex items-center justify-center gap-2.5'} style={{ borderColor: 'var(--acc)', color: 'var(--acc)' }}>Spend a Token of Fate <Fates n={d.fate_tokens} max={d.fate_tokens} /></button>}
      {last && (sure ? <button disabled={rolling} onClick={() => onChoose('let_go')} className="min-h-[44px] text-[14px] font-medium" style={{ color: 'var(--bad)' }}>Yes, let <bdi>{name}</bdi> die</button> : <button onClick={() => setSure(true)} className="min-h-[44px] text-[14px]" style={{ color: 'var(--mute)' }}>Let go</button>)}
    </div>
  </div>;
}
function Market({ m, gold, busy, onBuy }) {
  return <section className="mb-6 rounded-2xl p-4" style={{ background: 'var(--soft)' }}>
    <div className="flex items-baseline justify-between gap-3"><h2 className="text-[17px] font-semibold m-0"><bdi>{m.name}</bdi></h2><span className="text-[13px] shrink-0" style={{ color: 'var(--mute)' }}>You have {gold} gold</span></div>
    {m.special && <p className="text-[13.5px] m-0 mt-1" style={{ color: 'var(--mute)' }}>A rare market. It will not stay long.</p>}
    <ul className="m-0 mt-3 p-0 list-none">{m.stock.map((q) => <li key={q.name} className="flex items-center gap-3 py-2.5 border-t" style={{ borderColor: 'var(--line)' }}><div className="flex-1 min-w-0"><div className="text-[15px] font-medium">{q.name}{q.name === 'Token of Fate' && <span className="ms-2"><Fates n={1} max={1} /></span>}</div><div className="text-[13px] mt-0.5" style={{ color: 'var(--mute)' }}>{GOODS[q.name]}</div></div>
      <button disabled={busy || !q.left || gold < q.price} onClick={() => onBuy(q.name)} className="shrink-0 rounded-full border h-9 px-4 text-[13.5px] font-medium disabled:opacity-40" style={{ borderColor: 'var(--faint)', fontVariantNumeric: 'tabular-nums' }}>{q.left ? q.price + ' gold' : 'Sold'}</button></li>)}</ul>
  </section>;
}
const GOODS = { 'Potion of Healing': 'Heals 2d4+2.', 'Potion of Greater Healing': 'Heals 4d4+4.', 'Token of Fate': 'Spend it to refuse death.' };
const Odds = ({ o }) => !o ? null : <span className="flex items-baseline justify-between gap-3 mt-1 text-[13px]" style={{ color: 'var(--mute)', fontVariantNumeric: 'tabular-nums' }} dir="ltr">
  <span>{[o.power, o.label === 'no roll' ? 'no roll' : cap(o.label) + ' ' + sign(o.bonus) + ' against ' + o.dc].filter(Boolean).join(', ')}</span>{o.chance !== null && <span className="font-medium" style={{ color: 'var(--ink)' }}>{o.chance}%</span>}</span>;
const H = ({ children }) => <h3 className="text-[13px] font-semibold m-0 mt-7 mb-2">{children}</h3>;
function LevelUp({ up, onPick, busy }) {
  return <section className="mb-6 rounded-2xl p-4" style={{ background: 'var(--soft)' }}>
    <h2 className="text-[19px] font-semibold m-0">Level {up.to_level}</h2><p className="text-[14px] m-0 mt-1 mb-3" style={{ color: 'var(--mute)' }}>{up.ask} You also roll for more hit points.</p>
    <div className="flex flex-col">{up.options.map((o) => <button key={o.name} disabled={busy} onClick={() => onPick(o.name)} className="text-start py-2.5 border-t disabled:opacity-50" style={{ borderColor: 'var(--line)' }}><span className="block text-[15px] font-medium">{cap(o.name)}</span><span className="block text-[13px] mt-0.5" style={{ color: 'var(--mute)' }}>{cap(o.text)}</span></button>)}</div>
  </section>;
}
function Sheet({ s, name, party, busy, onUse, onLevel }) {
  return <div className="w-full">
    {s.level_up && <LevelUp up={s.level_up} busy={busy} onPick={onLevel} />}
    <h2 className="text-[22px] leading-tight font-semibold m-0"><bdi>{name}</bdi></h2>
    <p className="text-[14px] m-0 mt-1 mb-4" style={{ color: 'var(--mute)' }}>Level {s.level} {s.species} {s.class}. Armor class {s.armor_class}, {s.gold} gold.</p>
    {s.next_level_at && <div className="mb-5"><div className="flex justify-between text-[13px] mb-1.5" style={{ fontVariantNumeric: 'tabular-nums' }}><span>Experience</span><span style={{ color: 'var(--mute)' }}>{s.xp} of {s.next_level_at}</span></div><Meter value={s.xp} max={s.next_level_at} color="var(--ink)" h={4} label="Experience" /></div>}
    <div className="grid grid-cols-3 border-t border-s" style={{ borderColor: 'var(--line)' }}>{Object.entries(s.abilities).map(([k, a]) => <div key={k} className="border-b border-e py-3 text-center" style={{ borderColor: 'var(--line)' }}><div className="text-[24px] leading-none font-semibold" style={{ fontVariantNumeric: 'tabular-nums' }}>{sign(a.mod)}</div><div className="text-[12px] mt-1.5" style={{ color: 'var(--mute)' }}>{cap(k)} {a.score}</div></div>)}</div>
    {s.stakes === 'fate' && <div className="mt-6 flex items-start gap-3"><div className="flex-1"><h3 className="text-[13px] font-semibold m-0">Tokens of Fate</h3><p className="text-[13px] m-0 mt-1 leading-snug" style={{ color: 'var(--mute)' }}>Spend one to refuse death. Every second milestone earns one, and rare markets sell them.</p></div><span className="pt-0.5"><Fates n={s.fate} size={13} /></span></div>}
    {party.length > 0 && <React.Fragment><H>Companions</H><Party party={party} /></React.Fragment>}
    <H>Attack</H><p className="m-0 text-[14.5px]">{cap(s.attack.with)}, {sign(s.attack.bonus)} to hit, {s.attack.damage} damage{s.attack.per_round > 1 ? ', ' + s.attack.per_round + ' times a round' : ''}</p>
    <H>{s.points_name}, {s.points} of {s.max_points}</H>
    <ul className="m-0 p-0 list-none">{s.powers.map((p) => <li key={p.name} className="flex items-center gap-3 py-2.5 border-t" style={{ borderColor: 'var(--line)' }}><div className="flex-1 min-w-0"><div className="text-[15px] font-medium">{p.name}</div><div className="text-[13px] mt-0.5 leading-snug" style={{ color: 'var(--mute)' }}>{p.text} {cap(p.effect)}.</div></div><Quiet disabled={busy || s.points < 1} onClick={() => onUse('I use ' + p.name + ' to ')}>Use</Quiet></li>)}</ul>
    <H>Skills</H><p className="m-0 text-[14.5px] leading-relaxed">{Object.entries(s.skills).map(([k, v]) => cap(k) + ' ' + sign(v)).join(', ')}</p>
    <H>Carrying</H><ul className="m-0 p-0 list-none">{s.items.map((it, i) => <li key={i} className="flex items-center justify-between gap-3 py-1 text-[14.5px]"><bdi>{cap(it)}</bdi>{GOODS[it] && <Quiet disabled={busy} onClick={() => onUse('I drink the ' + it, true)}>Drink</Quiet>}</li>)}</ul>
  </div>;
}

/* ---------- session zero: a dungeon master, a deck of heroes, real dice ---------- */
const FELL = '"IM Fell English", "Vazirmatn", ui-serif, Georgia, serif'; const INK = '#17130f'; const BONE = '#fbf5e6';
// The cards are printed on four coloured papers, the same in light and dark.
const PAPER = { barbarian: '#dd7152', bard: '#e6b34d', cleric: '#86abc0', druid: '#9bb27b', fighter: '#dd7152', monk: '#e6b34d', paladin: '#86abc0', ranger: '#9bb27b', rogue: '#e6b34d', sorcerer: '#dd7152', warlock: '#9bb27b', wizard: '#86abc0' };
const ABIL = ['strength', 'dexterity', 'constitution', 'intelligence', 'wisdom', 'charisma'];
const buzz = (s) => { try { nativeHaptics.impact(s || 'light', 0.6); } catch (e) {} };
const Say = ({ children, size = 27, className = '' }) => <p dir="auto" className={'m-0 ' + className} style={{ fontFamily: FELL, fontSize: size, lineHeight: 1.2, textWrap: 'balance' }}>{children}</p>;
const Art = ({ src, className = '', style }) => (src ? <img src={src} alt="" draggable={false} className={'block object-contain select-none pointer-events-none ' + className} style={style} /> : null);

const PIPS = { 1: [[50, 50]], 2: [[27, 27], [73, 73]], 3: [[25, 25], [50, 50], [75, 75]], 4: [[27, 27], [73, 27], [27, 73], [73, 73]], 5: [[26, 26], [74, 26], [50, 50], [26, 74], [74, 74]], 6: [[28, 24], [28, 50], [28, 76], [72, 24], [72, 50], [72, 76]] };
const SIDE = { 1: '', 6: 'rotateY(180deg)', 2: 'rotateX(90deg)', 5: 'rotateX(-90deg)', 3: 'rotateY(90deg)', 4: 'rotateY(-90deg)' };
const FRONT = { 1: '', 6: 'rotateY(180deg)', 2: 'rotateX(-90deg)', 5: 'rotateX(90deg)', 3: 'rotateY(-90deg)', 4: 'rotateY(90deg)' };
const DIE = 54;
const Cube = React.forwardRef(({ off }, ref) => (
  <div ref={ref} style={{ position: 'absolute', left: '50%', top: '50%', width: DIE, height: DIE, marginLeft: -DIE / 2, marginTop: -DIE / 2, transformStyle: 'preserve-3d', willChange: 'transform' }}>
    {[1, 2, 3, 4, 5, 6].map((v) => <svg key={v} viewBox="0 0 100 100" width={DIE} height={DIE} style={{ position: 'absolute', inset: 0, transform: SIDE[v] + ' translateZ(' + (DIE / 2 - 0.5) + 'px)', backfaceVisibility: 'hidden', opacity: off ? 0.32 : 1, transition: 'opacity .35s' }}>
      <rect x="1.5" y="1.5" width="97" height="97" rx="15" fill={v === 2 || v === 5 ? '#e9dfc6' : v === 3 || v === 4 ? '#f1e8d2' : BONE} stroke={INK} strokeWidth="3" />{PIPS[v].map(([x, y], i) => <circle key={i} cx={x} cy={y} r="9.5" fill={INK} />)}</svg>)}
  </div>));
// Four dice thrown across the tray. The server has already rolled; they land on what it rolled.
function Throw({ set, n, onDone, idle }) {
  const cubes = React.useRef([]); const shades = React.useRef([]); const [rest, setRest] = React.useState(false); const done = React.useRef(onDone); done.current = onDone;
  const order = [[2, 0, 3, 1], [0, 3, 1, 2], [3, 1, 0, 2], [1, 2, 0, 3], [0, 1, 3, 2], [2, 3, 1, 0]][n % 6]; const vals = order.map((i) => set[i]); const drop = order.indexOf(3);
  React.useEffect(() => {
    setRest(false); let raf; const t0 = performance.now(); const R = Math.random; let knocks = 0;
    const cfg = vals.map((v, i) => ({ v, x: (i - 1.5) * 70 + (R() - 0.5) * 12, y: (R() - 0.5) * 38, yaw: (R() - 0.5) * 50, ax: R() - 0.5, ay: R() - 0.5, az: (R() - 0.5) * 0.5, spin: 700 + R() * 500, from: (R() - 0.5) * 120, d: 820 + i * 70 + R() * 160 }));
    const put = (k, i, p) => {
      const e = 1 - Math.pow(1 - p, 2.6); const x = k.from + (k.x - k.from) * e; const y = 190 + (k.y - 190) * e; const h = Math.abs(Math.cos(p * Math.PI * 2.5)) * 95 * Math.pow(1 - p, 1.5); const c = cubes.current[i]; const s = shades.current[i]; if (!c || !s) return;
      c.style.transform = 'translate3d(' + x + 'px,' + (y - h * 0.55) + 'px,' + h + 'px) rotateX(-16deg) rotateY(' + (i - 1.5) * 5 + 'deg) rotate3d(' + k.ax + ',' + k.ay + ',' + k.az + ',' + k.spin * (1 - e) + 'deg) rotateZ(' + k.yaw + 'deg) ' + FRONT[k.v];
      s.style.transform = 'translate(' + x + 'px,' + (y + DIE * 0.42) + 'px) scale(' + (1 + h / 160) + ')'; s.style.opacity = 0.34 - h / 420;
    };
    if (idle || calm()) { cfg.forEach((k, i) => put(k, i, 1)); setRest(true); done.current(); return; }
    const tick = (now) => {
      let live = false; cfg.forEach((k, i) => { const p = Math.min(1, (now - t0) / k.d); if (p < 1) live = true; put(k, i, p); });
      const beat = Math.floor((now - t0) / 260); if (beat > knocks && beat < 4) { knocks = beat; buzz(beat === 1 ? 'medium' : 'light'); }
      if (live) raf = requestAnimationFrame(tick); else { setRest(true); done.current(); }
    };
    raf = requestAnimationFrame(tick); return () => cancelAnimationFrame(raf);
  }, [n, set]);
  return <div className="absolute inset-0" style={{ perspective: 900 }} aria-hidden="true">
    {vals.map((v, i) => <div key={'s' + i} ref={(el) => { shades.current[i] = el; }} style={{ position: 'absolute', left: '50%', top: '50%', width: DIE + 8, height: 16, marginLeft: -(DIE + 8) / 2, marginTop: -8, borderRadius: '50%', background: INK, filter: 'blur(5px)', opacity: 0 }} />)}
    {vals.map((v, i) => <Cube key={i} ref={(el) => { cubes.current[i] = el; }} off={rest && !idle && i === drop} />)}
  </div>;
}

function Deck({ book, rules, art, value, onChange }) {
  const box = React.useRef(null); const keys = Object.keys(rules.classes);
  const to = (k, how) => { const el = box.current && box.current.children[keys.indexOf(k)]; if (el) box.current.scrollTo({ left: el.offsetLeft - (box.current.clientWidth - el.offsetWidth) / 2, behavior: how || (calm() ? 'auto' : 'smooth') }); };
  React.useEffect(() => { to(value, 'auto'); }, []);
  const onScroll = () => { const b = box.current; const mid = b.scrollLeft + b.clientWidth / 2; let best = 0, d = 1e9; [...b.children].forEach((c, i) => { const x = Math.abs(c.offsetLeft + c.offsetWidth / 2 - mid); if (x < d) { d = x; best = i; } }); if (keys[best] !== value) { buzz(); onChange(keys[best]); } };
  const step = (n) => to(keys[Math.max(0, Math.min(keys.length - 1, keys.indexOf(value) + n))]);
  const Arrow = ({ n, label }) => <button type="button" aria-label={label} onClick={() => step(n)} disabled={keys.indexOf(value) + n < 0 || keys.indexOf(value) + n >= keys.length} className="w-11 h-11 rounded-full flex items-center justify-center disabled:opacity-25"><svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round"><path d={n < 0 ? 'M15 5l-7 7 7 7' : 'M9 5l7 7-7 7'} /></svg></button>;
  return <div className="flex-1 min-h-0 flex flex-col">
    <div ref={box} onScroll={onScroll} role="listbox" aria-label="Class" tabIndex={0} onKeyDown={(e) => { if (e.key === 'ArrowRight') { e.preventDefault(); step(1); } if (e.key === 'ArrowLeft') { e.preventDefault(); step(-1); } }} className="relative flex-1 min-h-0 flex gap-3 overflow-x-auto snap-x snap-mandatory outline-none" style={{ scrollbarWidth: 'none', paddingInline: 'max(20px, calc(50% - 142px))' }}>
      {keys.map((k) => { const on = k === value; const [pitch, plays] = book.classes[k]; return <div key={k} role="option" aria-selected={on} onClick={() => to(k)} className="snap-center shrink-0 relative overflow-hidden flex flex-col cursor-pointer" style={{ width: 284, maxHeight: 500, borderRadius: 18, background: PAPER[k], color: INK, transform: on ? 'none' : 'scale(.94)', opacity: on ? 1 : 0.72, transition: 'transform .25s, opacity .25s' }}>
        <div className="flex items-baseline justify-between px-5 pt-4"><h2 className="m-0" style={{ fontFamily: FELL, fontSize: 34, lineHeight: 1, fontWeight: 400 }}>{cap(k)}</h2></div>
        <div className="flex-1 min-h-0 mt-2 px-3"><Art src={art && art + k + '-2.webp'} className="w-full h-full" style={{ objectPosition: '50% 0' }} /></div>
        <div className="px-5 pt-3 pb-4" style={{ background: INK, color: BONE }}><Say size={19}>{pitch}</Say><p className="m-0 mt-1.5 text-[13px] leading-snug" style={{ color: '#cfc5b0' }}>{plays}</p></div>
      </div>; })}
    </div>
    <div className="flex items-center justify-between px-4 pt-1"><Arrow n={-1} label="Previous class" /><span className="text-[13px]" style={{ color: 'var(--mute)', fontVariantNumeric: 'tabular-nums' }}>{keys.indexOf(value) + 1} of {keys.length}</span><Arrow n={1} label="Next class" /></div>
  </div>;
}

const FRESH = { step: 0, class: 'rogue', species: '', roll: null, seen: 0, scores: null, pocket: false, iv: null, answers: [], name: '' };
const STEPS = ['class', 'species', 'roll', 'scores', 'q0', 'q1', 'q2', 'name', 'ready'];
function Table({ book, rules, art, api, t, setT, premise, stakes, ask, setAsk, onLeave, onBegin, busy, status, problem, draft, ready }) {
  const [throwing, setThrowing] = React.useState(false); const [held, setHeld] = React.useState(null); const [own, setOwn] = React.useState(''); const [asking, setAsking] = React.useState(false); const [bad, setBad] = React.useState(''); const top = React.useRef(null);
  const at = STEPS[t.step]; const paper = PAPER[t.class]; const pic = art && art + t.class + '-2.webp'; const up = (x) => setT((o) => ({ ...o, ...x })); const next = (x) => { setOwn(''); setT((o) => ({ ...o, ...x, step: o.step + 1 })); };
  React.useEffect(() => { if (top.current) top.current.scrollTop = 0; }, [t.step]);
  const back = () => { setOwn(''); if (!t.step) onLeave(); else up({ step: t.step - 1 }); };
  const get = async () => { setBad(''); try { const d = await api('roll', { class: t.class, species: t.species || 'human' }); up({ roll: d, seen: 0, scores: null, pocket: false, iv: null, answers: [] }); return d; } catch (e) { setBad(e.message); } };
  // The dungeon master thinks up questions for exactly this hero while you look at your scores.
  React.useEffect(() => { if (!t.scores || t.iv || asking) return; setAsking(true); api('interview', { hook: premise, class: t.class, species: t.species, scores: t.scores, trinket: t.roll.trinket.text }).then((iv) => { if (!iv.questions || iv.questions.length < 3) throw 0; up({ iv }); }).catch(() => up({ iv: { greeting: '', questions: book.questions, names: [] } })).finally(() => setAsking(false)); }, [!!t.scores, !!t.iv]);
  const throwNext = async () => { if (throwing || t.seen >= 6) return; const r = t.roll || await get(); if (!r) return; setThrowing(true); up({ seen: (t.roll ? t.seen : 0) + 1 }); };
  const landed = () => { setThrowing(false); };
  const swap = (a) => { buzz(); if (!held) return setHeld(a); const s = { ...t.scores }; const x = s[a]; s[a] = s[held]; s[held] = x; up({ scores: s }); setHeld(null); };
  const comment = () => { const s = t.scores; const o = [...ABIL].sort((a, b) => s[b] - s[a]); return book.strong[o[0]] + ' ' + (s[o[5]] < 11 ? book.weak[o[5]] : 'And no real weakness. Suspicious.'); };
  const Go = ({ children, ...p }) => <button {...p} className="w-full h-12 rounded-full text-[16px] font-medium disabled:opacity-35 transition-opacity" style={{ background: 'var(--ink)', color: 'var(--bg)' }}>{children}</button>;
  const input = (props) => <input dir="auto" {...props} className="w-full rounded-full border px-5 text-[16px] outline-none focus:border-current bg-transparent" style={{ borderColor: 'var(--line)', height: 48 }} />;
  const Slip = ({ children }) => <div className="flex items-end gap-4 rounded-[18px] overflow-hidden ps-5 pe-2 pt-4 mb-6" style={{ background: paper, color: INK, height: 168 }}><div className="flex-1 min-w-0 self-center pb-4">{children}</div><Art src={pic} className="h-full w-[124px] shrink-0" style={{ objectPosition: '50% 0', objectFit: 'cover' }} /></div>;
  const slots = <div className="grid grid-cols-6 gap-1.5 mt-4" aria-label="Your rolls">{[0, 1, 2, 3, 4, 5].map((i) => { const open = i < t.seen - (throwing ? 1 : 0); const v = t.roll && t.roll.scores[i]; return <div key={i} className="h-12 rounded-xl border flex items-center justify-center text-[20px] font-semibold" style={{ borderColor: open ? 'var(--ink)' : 'var(--line)', borderStyle: open ? 'solid' : 'dashed', color: open && v >= 16 ? 'var(--acc)' : open && v <= 8 ? 'var(--bad)' : 'var(--ink)', fontVariantNumeric: 'tabular-nums' }}>{open ? v : ''}</div>; })}</div>;
  const last = t.roll && t.seen && !throwing ? t.roll.scores[t.seen - 1] : 0;
  const quip = !t.seen ? 'Six throws. I count the best three dice of each.' : throwing ? ' ' : last >= 17 ? last + '. Oh, that is unfair.' : last >= 15 ? last + '. The table approves.' : last >= 12 ? last + '. Respectable.' : last >= 9 ? last + '. We have all had days like that.' : last + '. I am so sorry.';
  let body, foot;
  if (at === 'class') { body = <div className="h-full flex flex-col" style={{ minHeight: 420 }}><Say className="px-5 pb-4">The door swings open. Who walks in?</Say><Deck book={book} rules={rules} art={art} value={t.class} onChange={(k) => setT((o) => ({ ...o, class: k, roll: o.class === k ? o.roll : null, seen: o.class === k ? o.seen : 0, scores: o.class === k ? o.scores : null, iv: o.class === k ? o.iv : null, answers: o.class === k ? o.answers : [] }))} /></div>; foot = <Go onClick={() => next()}>I am the {t.class}</Go>; }
  if (at === 'species') { body = <div className="px-5"><Slip><Say size={30}>{t.species ? cap(t.species) + ' ' + t.class : 'A ' + t.class + ', yes. But what kind?'}</Say></Slip>
    <Say className="mb-5" size={24}>{t.species ? book.species[t.species] : 'Step into the light. What are you, exactly?'}</Say>
    <div role="radiogroup" aria-label="Species" className="grid grid-cols-3 gap-2">{Object.keys(rules.species).map((k) => <button type="button" key={k} role="radio" aria-checked={t.species === k} onClick={() => { buzz(); setT((o) => ({ ...o, species: k, ...(o.species !== k ? { roll: null, seen: 0, scores: null, iv: null, answers: [] } : {}) })); }} className="rounded-2xl border min-h-[60px] px-1 py-2 text-center transition-colors" style={t.species === k ? { background: 'var(--ink)', color: 'var(--bg)', borderColor: 'var(--ink)' } : { borderColor: 'var(--line)' }}><span className="block text-[14px] font-medium">{cap(k)}</span><span className="block text-[12px] mt-0.5" style={{ opacity: 0.7 }}>{rules.species[k]}</span></button>)}</div></div>;
    foot = <Go disabled={!t.species} onClick={() => next()}>{t.species ? 'A ' .replace('A ', /^[aeiou]/.test(t.species) ? 'An ' : 'A ') + t.species + ' ' + t.class : 'Choose one'}</Go>; }
  if (at === 'roll') { const all = t.seen >= 6 && !throwing; const pocket = t.roll && t.roll.trinket; body = <div className="px-5"><Say className="mb-4" size={24}>{all ? (t.pocket ? 'In your pocket: ' + pocket.text + '. You have no idea how it got there.' : quip + ' Now, check your pockets.') : quip}</Say>
    <button type="button" onClick={throwNext} disabled={throwing || all} aria-label={'Throw the dice, roll ' + Math.min(6, t.seen + 1) + ' of 6'} className="relative block w-full overflow-hidden touch-manipulation" style={{ height: 230, borderRadius: 18, background: paper, color: INK }}>
      {!t.seen && <Throw idle set={[6, 5, 3, 1]} n={0} onDone={() => {}} />}
      {t.seen > 0 && !(all && t.pocket) && <Throw key="live" set={t.roll.dice[t.seen - 1]} n={t.seen - 1} onDone={landed} />}
      {all && t.pocket && <span className="absolute inset-0 flex items-center justify-center" style={{ '--soft': BONE, '--bg': BONE, '--mute': INK }}><D20 value={pocket.roll} live size={130} color={INK} /></span>}
      {!throwing && !all && <span className="absolute inset-x-0 bottom-0 pb-3 text-center text-[14px] font-medium">{t.seen ? 'Tap to throw again' : 'Tap to throw'}</span>}
    </button>{slots}
    {!all && t.seen > 0 && <Quiet className="mt-2" disabled={throwing} onClick={() => up({ seen: 6 })}>Throw the rest at once</Quiet>}
    {all && <Quiet className="mt-2" onClick={get}>Beg for another set</Quiet>}{bad && <p role="alert" className="text-[13px] mt-2" style={{ color: 'var(--bad)' }}>{bad}</p>}</div>;
    foot = !all ? <Go disabled={throwing} onClick={throwNext}>{t.seen ? 'Throw ' + (t.seen + 1) + ' of 6' : 'Throw the dice'}</Go> : !t.pocket ? <Go onClick={() => { buzz('medium'); up({ pocket: true }); }}>Check my pockets</Go> : <Go onClick={() => next({ scores: t.scores || t.roll.suggested })}>Write it down</Go>; }
  if (at === 'scores') { body = <div className="px-5"><Say className="mb-5" size={24}>{comment()}</Say>
    <div className="grid grid-cols-3 gap-2">{ABIL.map((a) => { const v = t.scores[a]; const on = held === a; return <button type="button" key={a} aria-pressed={on} aria-label={cap(a) + ' ' + v} onClick={() => swap(a)} className="rounded-2xl py-3 text-center transition-transform" style={{ background: on ? 'var(--ink)' : paper, color: on ? 'var(--bg)' : INK, transform: on ? 'translateY(-3px)' : 'none' }}><span className="block leading-none" style={{ fontFamily: FELL, fontSize: 34 }}>{v}</span><span className="block text-[12.5px] mt-1.5 font-medium">{cap(a)}</span><span className="block text-[12px]" style={{ fontVariantNumeric: 'tabular-nums' }}>{sign(Math.floor((v - 10) / 2))}</span></button>; })}</div>
    <p className="text-[14px] leading-relaxed mt-4 mb-0" style={{ color: 'var(--mute)' }}>{held ? 'Swap ' + cap(held) + ' with which one?' : 'I put your best where a ' + t.class + ' needs it. Tap two to swap them.'}</p></div>; foot = <Go onClick={() => next()}>That is me</Go>; }
  if (at[0] === 'q') { const i = Number(at[1]); const q = t.iv && t.iv.questions[i]; const say = (a) => { if (!a.trim()) return; buzz(); const x = [...t.answers]; x[i] = { ask: q.ask, answer: a.trim() }; next({ answers: x }); };
    body = <div className="px-5">{q ? <React.Fragment>{i === 0 && t.iv.greeting && <p dir="auto" className="m-0 mb-5 text-[16px] leading-relaxed" style={{ color: 'var(--mute)', fontFamily: FELL, fontSize: 19 }}>{t.iv.greeting}</p>}<Say className="mb-6">{q.ask}</Say>
      <div className="flex flex-col gap-2.5">{q.answers.map((a) => <button type="button" key={a} dir="auto" onClick={() => say(a)} className="w-full text-start rounded-2xl border px-5 py-3.5 text-[16px] leading-snug transition-colors hover:border-current" style={{ borderColor: t.answers[i] && t.answers[i].answer === a ? 'var(--ink)' : 'var(--line)' }}>{a}</button>)}
        <form className="flex gap-2" onSubmit={(e) => { e.preventDefault(); say(own); }}>{input({ value: own, onChange: (e) => setOwn(e.target.value), placeholder: 'Or tell me yourself', 'aria-label': 'Your own answer' })}{own.trim() && <Solid type="submit" style={{ height: 48 }}>Say it</Solid>}</form></div></React.Fragment> : <div className="pt-10 flex flex-col items-center gap-5"><Art src={art && art + 'dm-2.webp'} className="w-[200px] dm-ink" /><Say size={22}>Hm. Let me look at you.</Say></div>}</div>; foot = null; }
  if (at === 'name') { body = <div className="px-5"><Say className="mb-6">Last thing. What do they call you?</Say><form onSubmit={(e) => { e.preventDefault(); if (t.name.trim()) next(); }}>{input({ value: t.name, onChange: (e) => up({ name: e.target.value }), placeholder: 'Your name', 'aria-label': 'Name', maxLength: 60 })}</form>
    {t.iv && t.iv.names.length > 0 && <div className="flex flex-wrap gap-2 mt-3">{t.iv.names.map((n) => <button type="button" key={n} onClick={() => up({ name: n })} className="rounded-full border h-10 px-4 text-[14.5px]" style={{ borderColor: t.name === n ? 'var(--ink)' : 'var(--line)' }}><bdi>{n}</bdi></button>)}</div>}
    <p className="text-[15px] m-0 mt-9 mb-2.5">How often should I stop and ask you?</p><Ask value={ask} onChange={setAsk} /></div>; foot = <Go disabled={!t.name.trim()} onClick={() => next()}>Shake on it</Go>; }
  if (at === 'ready') { body = <div className="px-5"><div className="overflow-hidden" style={{ borderRadius: 18, background: paper, color: INK }}>
      <div className="flex" style={{ height: 230 }}><div className="flex-1 min-w-0 ps-5 pt-5 pe-1"><Say size={26}><bdi>{t.name}</bdi></Say><p className="m-0 mt-1.5 text-[14px]">{cap(t.species)} {t.class}, level 1</p><p className="m-0 mt-3 text-[13px] leading-snug">Carries {t.roll.trinket.text}.</p></div><Art src={pic} className="h-full w-[136px] shrink-0 pt-3" style={{ objectPosition: '50% 0', objectFit: 'cover' }} /></div>
      <div className="grid grid-cols-6 text-center py-3" style={{ background: INK, color: BONE }}>{ABIL.map((a) => <div key={a}><div style={{ fontFamily: FELL, fontSize: 22, lineHeight: 1 }}>{t.scores[a]}</div><div className="text-[11.5px] mt-1" style={{ color: '#cfc5b0' }}>{cap(a).slice(0, 3)}</div></div>)}</div></div>
    {busy ? <div className="mt-6">{draft ? <Prose text={draft} /> : <Say size={22}>Hush now. I am drawing the map.</Say>}{status}</div> : <React.Fragment><dl className="m-0 mt-5 text-[14.5px] leading-snug">{t.answers.map((x, i) => <div key={i} className="py-2.5 border-t" style={{ borderColor: 'var(--line)' }}><dt dir="auto" style={{ color: 'var(--mute)' }} className="text-[13px]">{x.ask}</dt><dd dir="auto" className="m-0 mt-0.5">{x.answer}</dd></div>)}</dl><p className="text-[13.5px] m-0 py-3 border-t" style={{ color: 'var(--mute)', borderColor: 'var(--line)' }}>{book.stakes[stakes][0]}. {book.stakes[stakes][1]}</p></React.Fragment>}{problem}</div>;
    foot = busy ? null : <Go disabled={!ready} onClick={onBegin}>Begin the adventure</Go>; }
  return <div className="w-full h-full flex flex-col max-w-[640px] mx-auto">
    <div className="shrink-0 flex items-center gap-3 px-3 pt-1 pb-3"><button type="button" onClick={back} disabled={busy} aria-label="Back" className="w-11 h-11 flex items-center justify-center rounded-full disabled:opacity-30"><svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round"><path d="M15 5l-7 7 7 7" /></svg></button><div className="flex-1 pe-4"><Meter value={t.step + 1} max={STEPS.length} h={3} color="var(--ink)" label="Progress" /></div></div>
    <div ref={top} className="flex-1 min-h-0 overflow-y-auto pb-4">{body}</div>
    {foot && <div className="shrink-0 px-5 pt-2" style={{ paddingBottom: 'max(16px, var(--mana-bottom-inset-overflow, 0px))' }}>{foot}</div>}
  </div>;
}

/* ---------- people ---------- */
const HOW = { hostile: 'They cannot stand you.', wary: 'They are wary of you.', undecided: 'They have not made up their mind about you.', warm: 'They like you.', devoted: 'They would walk through fire for you.' };
function Folk({ folk, onTalk, busy }) {
  const [open, setOpen] = React.useState(() => (folk.find((p) => p.here) || {}).id || '');
  if (!folk.length) return <p className="text-[15px] leading-relaxed" style={{ color: 'var(--mute)' }}>You have not met anyone yet. Talk to people: everyone here has a life of their own.</p>;
  return <ul className="m-0 p-0 list-none">{folk.map((p) => { const on = open === p.id; const now = p.known; return <li key={p.id} className="border-b" style={{ borderColor: 'var(--line)', opacity: p.dead ? 0.6 : 1 }}>
    <button aria-expanded={on} onClick={() => setOpen(on ? '' : p.id)} className="w-full text-start py-4"><span className="flex items-baseline justify-between gap-3"><bdi style={{ fontFamily: FELL, fontSize: 23, lineHeight: 1.1 }}>{p.name}</bdi><span className="text-[13px] shrink-0" style={{ color: p.here ? 'var(--acc)' : 'var(--mute)' }}>{p.dead ? 'Dead' : p.companion ? 'Companion' : p.here ? 'Here now' : ''}</span></span><span dir="auto" className="block text-[14px] leading-snug mt-1" style={{ color: 'var(--mute)' }}>{p.who}</span></button>
    {on && <div className="pb-5 text-[14.5px] leading-snug">
      <p className="m-0">You {p.close === 'strangers' ? 'are strangers' : p.close === 'just met' ? 'have just met' : p.close.startsWith('getting') ? 'are ' + p.close : p.close}. {p.seems ? HOW[p.seems] : ''}</p>
      {now.length > 0 && <React.Fragment><H>What you know</H><ul className="m-0 p-0 list-none">{now.map((k, i) => <li key={i} dir="auto" className="py-1">{k.text}</li>)}</ul></React.Fragment>}
      {p.moments.length > 0 && <React.Fragment><H>Between you</H><ol className="m-0 p-0 list-none">{p.moments.map((m, i) => <li key={i} dir="auto" className="py-1">{m.text} <span style={{ color: 'var(--mute)' }}>Scene {m.turn}</span></li>)}</ol></React.Fragment>}
      {p.here && !p.dead && <Quiet className="mt-2" disabled={busy} onClick={() => onTalk('I ask ' + p.name + ' about ')}>Talk to them</Quiet>}
    </div>}</li>; })}</ul>;
}
function Scene({ t, story, draft, last, busy, canEdit, onUndo, onRetell, fresh }) {
  const [open, setOpen] = React.useState(false); const nm = (e) => (story.entities[e] ? story.entities[e].name : e);
  const minds = Object.entries(t.minds || {}); const seen = t.events.filter((e) => e.seen_by.includes(story.main));
  return (
    <article className="pt-7">
      {t.action && !['the hero wakes', 'the hero dies'].includes(t.roll && t.roll.outcome) && <p dir="auto" className="m-0 mb-5 text-[15px] leading-snug ps-3 border-s-2" style={{ borderColor: t.by === 'player' ? 'var(--acc)' : 'var(--line)', color: t.by === 'player' ? 'var(--ink)' : 'var(--mute)' }}>
        <span className="block text-[12px] mb-0.5" style={{ color: t.by === 'player' ? 'var(--acc)' : 'var(--mute)' }}>{t.by === 'player' ? 'You decided' : nm(story.main) + ' decided alone'}</span>{t.action}</p>}
      {t.roll && <Roll roll={t.roll} live={fresh} />}
      {t.prose || draft ? <Prose text={t.prose || draft} /> : <ul dir="auto" className="m-0 mb-4 ps-5 list-disc space-y-1.5 text-[15px] leading-relaxed">{seen.map((e, i) => <li key={i}>{e.text}</li>)}</ul>}
      {(t.notes || []).length > 0 && !draft && <p className="text-[13.5px] m-0 mb-1 leading-relaxed" style={{ color: 'var(--mute)' }}><bdi>{t.notes.join(' ')}</bdi></p>}
      {!draft && <div className="flex flex-wrap items-center gap-x-4">
        {minds.length > 0 && <Quiet aria-expanded={open} onClick={() => setOpen(!open)}>{open ? 'Hide what the others were up to' : 'What were the others up to? (spoilers)'}</Quiet>}
        {last && canEdit && !t.prose && <Quiet disabled={busy} onClick={onRetell}>Tell this scene</Quiet>}
        {last && canEdit && t.by !== 'opening' && !story.dying && !story.after && !story.over && <Quiet disabled={busy} onClick={onUndo}>Take back</Quiet>}
      </div>}
      {open && <dl dir="auto" className="mt-2 mb-1 rounded-lg p-4 text-[14px] leading-snug space-y-3" style={{ background: 'var(--soft)' }}>
        {minds.map(([w, m]) => <div key={w}><dt className="font-semibold">{nm(w)}</dt><dd className="m-0 mt-0.5">{m.does}</dd><dd className="m-0 mt-0.5" style={{ color: 'var(--mute)' }}>{m.because}</dd></div>)}
      </dl>}
    </article>
  );
}
const Omen = ({ k }) => <svg width="30" height="30" viewBox="0 0 32 32" fill="none" stroke="currentColor" strokeWidth="1.9" strokeLinecap="round" strokeLinejoin="round">{k === 'story' ? <path d="M7 27C9 15 15 7 26 5c0 10-6 17-15 17M11 22l8-9M15 13.5l.4 4.6 4.6.3" /> : k === 'fate' ? <path d="M16 4l9 12-9 12-9-12zM7 16h18M16 4l-3.5 12L16 28l3.5-12z" /> : <React.Fragment><path d="M6 15a10 10 0 0120 0c0 3.4-1.4 5.6-3.5 7V26a1.5 1.5 0 01-1.5 1.5H11A1.5 1.5 0 019.5 26v-4C7.4 20.600 6 18.400 6 15zM13.500 27.500V24M18.500 27.500V24" /><circle cx="12" cy="15.500" r="2.300" fill="currentColor" stroke="none" /><circle cx="20" cy="15.500" r="2.300" fill="currentColor" stroke="none" /></React.Fragment>}</svg>;
const ASK = [['rarely', 'Rarely'], ['important', 'When it matters'], ['often', 'Often']];
function Ask({ value, onChange, disabled }) {
  return <div role="radiogroup" aria-label="How often you decide" className="flex rounded-full border p-0.5" style={{ borderColor: 'var(--line)' }}>
    {ASK.map(([k, l]) => <button key={k} role="radio" aria-checked={value === k} disabled={disabled} onClick={() => onChange(k)} className="flex-1 whitespace-nowrap rounded-full h-8 px-3 text-[13px] disabled:opacity-50" style={value === k ? { background: 'var(--ink)', color: 'var(--bg)' } : { color: 'var(--ink)' }}>{l}</button>)}
  </div>;
}

/* ---------- app ---------- */
function UserDiv() {
  const { theme } = useTheme(); const dark = theme === 'dark';
  const vars = dark
    ? { '--bg': '#0f0f11', '--ink': '#f4f4f5', '--mute': '#a1a1aa', '--line': '#3f3f46', '--soft': '#27272a', '--faint': '#52525b', '--acc': '#6fc7ae', '--bad': '#f0958b' }
    : { '--bg': '#ffffff', '--ink': '#18181b', '--mute': '#63636b', '--line': '#e4e4e7', '--soft': '#f4f4f5', '--faint': '#c4c4cc', '--acc': '#14705b', '--bad': '#b3392c' };
  const srv = useIngressUrl('story-engine'); const an = useManaRouter('anthropic'); const canEdit = userId === ownerId;
  const [list, setList] = React.useState(null); const [story, setStory] = React.useState(null);
  const [sid, setSid] = React.useState(() => new URLSearchParams(window.location.search).get('story'));
  const [run, setRun] = React.useState(''); const [draft, setDraft] = React.useState(''); const [error, setError] = React.useState('');
  const kept = React.useRef(null); if (!kept.current) { try { kept.current = JSON.parse(sessionStorage.getItem('se-table')) || {}; } catch (e) { kept.current = {}; } }
  const [premise, setPremise] = React.useState(kept.current.premise || ''); const [mine, setMine] = React.useState(!!kept.current.mine); const [deal, setDeal] = React.useState(0); const [stakes, setStakes] = React.useState(kept.current.stakes || 'fate'); const [seat, setSeat] = React.useState(kept.current.seat || FRESH); const [book, setBook] = React.useState(null);
  const [sitting, setSitting] = React.useState(() => new URLSearchParams(window.location.search).has('new')); const pics = useStorageUrl('art'); const art = pics.url || ''; const [ask, setAsk] = React.useState('important');
  const [move, setMove] = React.useState(''); const [tab, setTab] = React.useState('story'); const [lens, setLens] = React.useState(''); const [kill, setKill] = React.useState(null);
  const [rules, setRules] = React.useState(null); const [roll, setRoll] = React.useState(null); const [side, setSide] = React.useState('hero');
  const [save, setSave] = React.useState(null); const [rolling, setRolling] = React.useState(false);
  const [link, setLink] = React.useState(''); const [copied, setCopied] = React.useState('');
  const root = React.useRef(null); const scroller = React.useRef(null); const alive = React.useRef(true); const abort = React.useRef(null); const [wide, setWide] = React.useState(false);

  async function api(path, body) {
    const token = await FS.auth.currentUser.getIdToken();
    const r = await fetch(srv.url + '/app/' + path, { method: body ? 'POST' : 'GET', headers: { Authorization: 'Bearer ' + token, ...(body ? { 'Content-Type': 'application/json' } : {}) }, body: body ? JSON.stringify(body) : undefined });
    const d = await r.json().catch(() => null);
    if (!r.ok) throw new Error((d && d.error) || 'The story server did not answer (' + r.status + '). Try again in a moment.');
    return d;
  }
  const fail = (e) => { if (alive.current && e.name !== 'AbortError') setError(e.message || String(e)); };
  const refresh = async (id) => { if (id) { const s = await api('story?id=' + encodeURIComponent(id)); if (alive.current) { setStory(s); } return s; } const [d, r, k] = await Promise.all([api('stories'), rules || api('classes'), book || api('table')]); if (alive.current) { setList(d.stories); setRules(r); setBook(k); } };

  React.useEffect(() => { try { sessionStorage.setItem('se-table', JSON.stringify({ premise, mine, stakes, seat })); } catch (e) {} }, [premise, mine, stakes, seat]);
  React.useEffect(() => () => { alive.current = false; if (abort.current) abort.current.abort(); }, []);
  React.useEffect(() => { const f = () => { const q = new URLSearchParams(window.location.search); setSid(q.get('story')); setSitting(q.has('new')); }; window.addEventListener('popstate', f); return () => window.removeEventListener('popstate', f); }, []);
  React.useEffect(() => { if (!root.current) return; const ro = new ResizeObserver(([e]) => setWide(e.contentRect.width >= 880)); ro.observe(root.current); return () => ro.disconnect(); }, []);
  React.useEffect(() => {
    if (!srv.url || !canEdit) return; let off = false; setStory(null); setError('');
    (async () => { try {
      if (!sid) { await refresh(); return; }
      // A move may still be running: started here before a reload, or from ChatGPT.
      while (!off) { const p = await api('progress?id=' + encodeURIComponent(sid)); if (!p.text) break; setRun(p.text); await new Promise((r) => setTimeout(r, 1500)); }
      if (off) return; setRun(''); await refresh(sid);
    } catch (e) { if (!off) { setRun(''); fail(e); if (sid) go(null); } } })();
    return () => { off = true; };
  }, [srv.url, sid]);
  React.useEffect(() => { const f = () => { if (!document.hidden && srv.url && canEdit && !run) refresh(sid).catch(() => {}); }; document.addEventListener('visibilitychange', f); return () => document.removeEventListener('visibilitychange', f); });
  const count = story ? story.turns.length : 0;
  React.useEffect(() => { const m = scroller.current; if (!m || tab !== 'story' || count < 2) return; const a = m.querySelectorAll('article'); const l = a[a.length - 1]; if (l) m.scrollTop = l.offsetTop - m.offsetTop; }, [count, tab, story && story.id]);

  function go(id) {
    const u = new URL(window.location.href); if (id) u.searchParams.set('story', id); else u.searchParams.delete('story'); u.searchParams.delete('new'); setSitting(false);
    window.history.pushState({}, '', u); setSid(id); setSave(null); setLens(''); setTab('story'); setMove('');
  }
  function sit() { const u = new URL(window.location.href); u.searchParams.set('new', '1'); window.history.pushState({}, '', u); setSitting(true); }
  async function tell(view, before) {
    setRun('Telling it'); const b = view.beats[view.beats.length - 1]; const past = (before || []).filter((t) => t.prose && t.n < b.turn); const ctl = new AbortController(); abort.current = ctl;
    const text = await narrate(an.url, view, past.length ? past[past.length - 1].prose.slice(-900) : '', (x) => alive.current && setDraft(x), ctl.signal);
    await api('prose', { id: view.story_id, turn: b.turn, text });
  }
  async function work(key, label, fn) {
    if (run) return; setError(''); setDraft(''); setRoll(null); setSave(null); setRun(label);
    const poll = setInterval(() => { api('progress?id=' + encodeURIComponent(key)).then((p) => { if (!alive.current) return; if (p.text) setRun(p.text); if (p.roll) setRoll(p.roll); }).catch(() => {}); }, 1500);
    const stop = () => clearInterval(poll);
    try { await fn(stop); } catch (e) { fail(e); } finally { stop(); if (alive.current) { try { if (sid) await refresh(sid); } catch (e) {} setRun(''); setDraft(''); setRoll(null); } }
  }
  const begin = () => { const key = 'new-' + Date.now(); work(key, 'Building the world', async (stop) => {
    const { view } = await api('start', { premise, ask_me: ask, key, hero: { class: seat.class, species: seat.species, scores: seat.scores, hero_code: seat.roll.hero_code }, table: { name: seat.name.trim(), answers: seat.answers, trinket: seat.roll.trinket.text, stakes } }); stop(); const s = await api('story?id=' + view.story_id); setStory(s);
    try { await tell(view, []); } catch (e) { fail(e); } setPremise(''); setMine(false); setSeat(FRESH); go(view.story_id); }); };
  const play = (body) => work(sid, 'Making the move', async (stop) => { const { view } = await api('play', { id: sid, ...body }); stop(); setMove(''); if (!view.beats.length) return; const s = await refresh(sid); await tell(view, s.turns); });
  const retell = () => work(sid, 'Telling it', async () => { await tell(await api('view?id=' + encodeURIComponent(sid)), story.turns); });
  const levelUp = (choice) => work(sid, 'Levelling up', () => api('level', { id: sid, choice }));
  // Death saves need no AI: the server rolls, the die lands, then the marks fill in.
  const deathMove = async (choice) => { if (rolling || run) return; setError(''); setRolling(true); try { const r = await api('death', { id: sid, choice }); if (r.die !== undefined) { setSave(r); setStory((s) => ({ ...s, dying: { ...(s.dying || {}), rolls: [...((s.dying && s.dying.rolls) || []), r.die] } })); if (!calm()) await new Promise((x) => setTimeout(x, 1700)); } else setSave(r); await refresh(sid); } catch (e) { fail(e); } finally { if (alive.current) setRolling(false); } };
  const buyItem = async (item) => { try { setError(''); await api('buy', { id: sid, item }); await refresh(sid); } catch (e) { fail(e); } };
  const undo = () => work(sid, 'Taking it back', () => api('undo', { id: sid }));
  const frame = { ...vars, color: 'var(--ink)', height: 'var(--mana-app-height, 82vh)' };
  const field = 'w-full rounded-2xl border px-4 py-2.5 text-[16px] outline-none focus:border-current bg-transparent';
  const err = error || (srv.error && srv.error.message) || (an.error && an.error.message); const ready = !!(srv.url && an.url);
  const status = run && <p role="status" className="text-[13px] m-0 min-h-[36px] flex items-center gap-2" style={{ color: 'var(--mute)' }}><span className="inline-block shrink-0 w-3 h-3 rounded-full border-2 animate-spin motion-reduce:animate-none" style={{ borderColor: 'var(--line)', borderTopColor: 'var(--acc)' }} />{run}</p>;
  const problem = err && <p role="alert" className="text-[13px] m-0 py-2" style={{ color: dark ? '#fca5a5' : '#b42318' }}>{err}</p>;
  if (!canEdit) return <div ref={root} className="w-full p-6 text-[15px]" style={frame}>These stories are private to their owner.</div>;

  const fonts = <React.Fragment><link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=IM+Fell+English&display=swap" />{dark && <style>{'.dm-ink{filter:invert(1)}'}</style>}</React.Fragment>;
  if (!sid && sitting && book && rules && (premise.trim() || seat.step)) return <div ref={root} className="w-full" style={frame}>{fonts}<Table book={book} rules={rules} art={art} api={api} t={seat} setT={setSeat} premise={premise} stakes={stakes} ask={ask} setAsk={setAsk} onLeave={() => window.history.back()} onBegin={begin} busy={!!run} status={status} problem={problem} draft={draft} ready={ready} /></div>;
  const hooks = book ? [0, 1, 2].map((i) => book.hooks[(deal * 3 + i) % book.hooks.length]) : []; const latest = list && list.find((s) => !s.over);
  if (!sid) return (
    <div ref={root} className="w-full overflow-y-auto" style={frame}>{fonts}
      <div className="w-full max-w-[640px] mx-auto px-5 pt-2" style={{ paddingBottom: 110 }}>
        <Art src={art && art + 'dm-2.webp'} className="w-[236px] mx-auto dm-ink" style={{ aspectRatio: '1 / 1' }} />
        <h1 className="m-0 mt-4 text-center" style={{ fontFamily: FELL, fontSize: 36, lineHeight: 1.05, fontWeight: 400 }}>Pull up a chair</h1>
        {latest && <button onClick={() => go(latest.id)} className="w-full mt-6 rounded-2xl px-5 py-4 text-start flex items-center gap-4" style={{ background: 'var(--soft)' }}><span className="flex-1 min-w-0"><span className="block text-[13px]" style={{ color: 'var(--mute)' }}>Last time, <bdi>{latest.main}</bdi></span><bdi className="block text-[17px] font-medium leading-snug mt-0.5">{latest.title}</bdi></span><span className="text-[14px] font-medium shrink-0">Continue</span></button>}
        <Say className="mt-9 mb-3" size={25}>What are we playing tonight?</Say>
        {!mine && <div role="radiogroup" aria-label="Adventure" className="flex flex-col gap-2">{hooks.map((h) => { const on = premise === h; return <button type="button" key={h} role="radio" aria-checked={on} onClick={() => setPremise(on ? '' : h)} className="w-full text-start rounded-2xl border px-5 py-3.5 transition-colors" style={{ fontFamily: FELL, fontSize: 19, lineHeight: 1.28, ...(on ? { background: 'var(--ink)', color: 'var(--bg)', borderColor: 'var(--ink)' } : { borderColor: 'var(--line)' }) }}>{h}</button>; })}</div>}
        {mine && <textarea dir="auto" id="se-premise" autoFocus rows={4} value={premise} onChange={(e) => setPremise(e.target.value)} className={field} style={{ borderColor: 'var(--line)', resize: 'vertical' }} aria-label="Your own idea" placeholder="A place, a danger, something worth winning. Any language." />}
        <div className="flex gap-6 mt-1">{!mine && <Quiet className="min-h-[44px]" onClick={() => { setDeal(deal + 1); setPremise(''); }}>Deal three more</Quiet>}<Quiet className="min-h-[44px]" onClick={() => { setMine(!mine); setPremise(''); }}>{mine ? 'Let the DM pitch' : 'I have an idea'}</Quiet></div>
        <Say className="mt-8 mb-3" size={25}>And if you die?</Say>
        {book && <div role="radiogroup" aria-label="How death works" className="border-t" style={{ borderColor: 'var(--line)' }}>{['story', 'fate', 'mortal'].map((k) => { const on = stakes === k; return <button type="button" key={k} role="radio" aria-checked={on} onClick={() => { buzz(); setStakes(k); }} className="w-full flex items-center gap-4 py-3.5 border-b text-start" style={{ borderColor: 'var(--line)' }}><span aria-hidden="true" className="w-9 h-9 shrink-0 flex items-center justify-center" style={{ color: on ? (k === 'mortal' ? 'var(--bad)' : 'var(--acc)') : 'var(--faint)' }}><Omen k={k} /></span><span className="flex-1 min-w-0"><span className="block text-[16px] font-medium">{book.stakes[k][0]}</span><span className="block text-[13.5px] leading-snug mt-0.5" style={{ color: 'var(--mute)' }}>{book.stakes[k][1]}</span></span><span className="w-5 h-5 rounded-full border-2 shrink-0 flex items-center justify-center" style={{ borderColor: on ? 'var(--ink)' : 'var(--faint)' }}>{on && <span className="w-2.5 h-2.5 rounded-full" style={{ background: 'var(--ink)' }} />}</span></button>; })}</div>}
        <button disabled={!premise.trim() || !ready || !book} onClick={sit} className="w-full h-12 mt-6 rounded-full text-[16px] font-medium disabled:opacity-35" style={{ background: 'var(--ink)', color: 'var(--bg)' }}>{seat.step ? 'Back to your hero' : 'Make your hero'}</button>{problem}
        {list && list.length > 0 && <ul className="list-none m-0 mt-8 p-0">
          {list.map((s) => <li key={s.id} className="border-t flex items-center gap-3" style={{ borderColor: 'var(--line)' }}>
            <button onClick={() => go(s.id)} className="flex-1 min-w-0 text-start py-4"><span className="block text-[17px] font-medium leading-snug"><bdi>{s.title}</bdi></span><span className="block text-[13px] mt-0.5" style={{ color: 'var(--mute)' }}><bdi>{s.main}</bdi>, {s.turns} {s.turns === 1 ? 'scene' : 'scenes'}{s.over ? ', ended in death' : s.waiting ? ', waiting for you' : ''}</span></button>
            {kill === s.id ? <span className="text-[13px] shrink-0"><button className="min-h-[40px] px-2 font-medium" onClick={() => { setKill(null); api('delete', { id: s.id }).then(() => refresh()).catch(fail); }}>Delete</button><button className="min-h-[40px] px-2" style={{ color: 'var(--mute)' }} onClick={() => setKill(null)}>Keep</button></span> : <Quiet aria-label={'Delete ' + s.title} onClick={() => setKill(s.id)}>Delete</Quiet>}
          </li>)}
        </ul>}
        <div className="border-t pt-5 mt-1" style={{ borderColor: 'var(--line)' }}>
          <h2 className="text-[15px] font-semibold m-0">Test it in ChatGPT or Gemini</h2>
          <p className="text-[13.5px] leading-relaxed mt-1 mb-3" style={{ color: 'var(--mute)' }}>Add this address as a custom MCP server with no sign-in. There, the chat's own AI runs the story on the player's account, not on your credits. Stories you play here in Mana use your Mana credits.</p>
          <button className={btn + ' border'} style={{ borderColor: 'var(--line)' }} disabled={!srv.url} onClick={async () => { try { const d = link ? { url: link } : await api('connect'); setLink(d.url); setCopied((await copyText(d.url)) === 'failed' ? 'failed' : 'yes'); } catch (e) { fail(e); } }}>{copied === 'yes' ? 'Copied' : 'Copy test address'}</button>
          {copied === 'failed' && <p className="text-[13px] mt-2 break-all select-all">{link}</p>}
          <p className="text-[12px] leading-relaxed mt-6 mb-0" style={{ color: 'var(--mute)' }}>Compatible with fifth edition, simplified for one player. This work includes material from the System Reference Document 5.2.1 (“SRD 5.2.1”) by Wizards of the Coast LLC, available at <a className="underline" href="https://www.dndbeyond.com/srd" target="_blank" rel="noreferrer">dndbeyond.com/srd</a>. The SRD 5.2.1 is licensed under the Creative Commons Attribution 4.0 International License, available at <a className="underline" href="https://creativecommons.org/licenses/by/4.0/legalcode" target="_blank" rel="noreferrer">creativecommons.org</a>. The material was modified.</p>
        </div>
      </div>
    </div>
  );
  if (!story) return <div ref={root} className="w-full p-6" style={frame}>{status || <p className="text-[14px] m-0" style={{ color: 'var(--mute)' }}>Opening the story</p>}{problem}</div>;

  const d = story.pending; const waiting = d && d.ask; const main = story.entities[story.main].name; const lastTurn = story.turns[story.turns.length - 1]; const sheet = story.sheet; const foes = story.foes || []; const party = story.party || []; const grave = story.dying || story.after || story.over;
  const use = (t, now) => { if (now) { setTab('story'); play({ action: t }); return; } setMove(t); setTab('story'); setTimeout(() => { const i = root.current && root.current.querySelector('form input'); if (i) { i.focus(); i.scrollIntoView({ block: 'center' }); } }, 80); };
  const fresh = run && roll && !(lastTurn.roll && lastTurn.roll.line === roll.line);
  const step = <form className="flex items-center gap-2" onSubmit={(e) => { e.preventDefault(); if (move.trim()) play({ action: move.trim() }); }}>
    <input dir="auto" aria-label={waiting ? 'Do something else' : 'Step in'} value={move} onChange={(e) => setMove(e.target.value)} className={field + ' min-w-0'} style={{ borderColor: 'var(--line)', height: 44 }} placeholder={waiting ? 'Or do something else' : 'Or step in: what do you do?'} />
    {move.trim() && <Solid type="submit" className="shrink-0" disabled={!ready}>Do it</Solid>}</form>;
  const controls = run ? <div className="pt-6">{fresh && <Roll roll={roll} live />}{status}</div> : (
    <section className="mt-6 pt-6 border-t" style={{ borderColor: 'var(--line)' }}>
      {problem}
      {sheet && sheet.level_up && <button onClick={() => { setTab('hero'); setSide('hero'); }} className="w-full text-start rounded-2xl px-4 py-3 mb-5 text-[15px]" style={{ background: 'var(--soft)' }}><span className="font-semibold">Level {sheet.level_up.to_level} is ready.</span> Choose what you learned.</button>}
      {story.market && sheet && <Market m={story.market} gold={sheet.gold} busy={!ready} onBuy={buyItem} />}
      {!grave && party.length > 0 && (foes.length > 0 || party.some((a) => a.hp < a.max_hp)) && <Party party={party} />}
      {!grave && foes.length > 0 && <Foes foes={foes} />}
      {save && !story.dying && <div className="flex items-center gap-4 mb-5">{save.die !== undefined && <D20 value={save.die} size={64} color={tone(save.result)} />}<p className="m-0 text-[17px] font-semibold leading-snug" style={{ color: tone(save.result) }}>{save.text}</p></div>}
      {story.over ? <div><h2 className="text-[22px] leading-tight font-semibold m-0"><bdi>{main}</bdi> is dead</h2><p className="text-[14px] leading-relaxed mt-1.5 mb-4" style={{ color: 'var(--mute)' }}>Level {sheet.level} {sheet.species} {sheet.class}, {story.turns.length} scenes. This adventure is over.</p><Solid onClick={() => go(null)}>Roll a new hero</Solid></div>
      : story.dying ? <Dying d={story.dying} name={main} save={save} rolling={rolling} onChoose={deathMove} ready={ready} />
      : story.after ? <Solid disabled={!ready} onClick={() => play({})}>{story.after === 'stable' ? 'Open your eyes' : 'See how it ends'}</Solid>
      : waiting ? <div>
        <h2 dir="auto" className="text-[19px] leading-snug font-semibold m-0">{d.question}</h2>
        <p dir="auto" className="text-[14px] leading-relaxed mt-1.5 mb-4" style={{ color: 'var(--mute)' }}>{d.stakes}</p>
        <div className="flex flex-col gap-2 mb-3">{d.options.map((o, i) => <button key={i} dir="auto" disabled={!ready} onClick={() => play({ action: o.text || o })} className="w-full text-start rounded-2xl border px-4 py-3 text-[15px] leading-snug transition-colors hover:border-current" style={{ borderColor: 'var(--line)' }}>{o.text || o}<Odds o={o.odds} /></button>)}</div>
        {step}<Quiet className="mt-2" disabled={!ready} onClick={() => play({ let: true })}>Let {main} choose</Quiet>
      </div> : <div>
        <p dir="auto" className="text-[15px] leading-relaxed m-0 mb-4"><span className="block text-[12px] mb-0.5" style={{ color: 'var(--mute)' }}>Left alone, {main} will</span>{d && d.would_do}</p>
        <Solid className="mb-3" disabled={!ready} onClick={() => play({})}>Continue</Solid>{step}
      </div>}
      {!grave && <div className="mt-7"><p className="text-[13px] m-0 mb-2" style={{ color: 'var(--mute)' }}>Ask me to decide</p><Ask value={story.ask_me} onChange={(k) => { setStory({ ...story, ask_me: k }); api('ask', { id: sid, ask_me: k }).catch(fail); }} /></div>}
    </section>);
  const graph = { ...story, roles: story.profiles }; const shownLens = lens || story.main;
  return (
    <div ref={root} className="w-full flex flex-col" style={frame}>{fonts}
      <header className={'shrink-0 px-5 pt-2 pb-1 flex items-center gap-3 ' + (wide ? 'border-b' : '')} style={{ borderColor: 'var(--line)' }}>
        <button onClick={() => go(null)} aria-label="All stories" className="w-9 h-9 -ms-2 shrink-0 flex items-center justify-center rounded-full"><svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round"><path d="M15 5l-7 7 7 7" /></svg></button>
        <h1 dir="auto" className="flex-1 min-w-0 truncate text-[15px] font-semibold m-0">{story.title}</h1>
      </header>
      {!wide && <div className="flex gap-5 px-5 border-b shrink-0" role="tablist" style={{ borderColor: 'var(--line)' }}>{[['story', 'Story'], ...(sheet ? [['hero', 'Hero'], ['folk', 'People']] : []), ['graph', 'Who knows']].map(([k, l]) => <button key={k} role="tab" aria-selected={tab === k} onClick={() => setTab(k)} className="text-[14px] h-9 border-b-2 -mb-px" style={{ borderColor: tab === k ? 'var(--ink)' : 'transparent', color: tab === k ? 'var(--ink)' : 'var(--mute)' }}>{l}{k === 'hero' && sheet.level_up ? <span className="inline-block w-1.5 h-1.5 rounded-full ms-1.5 align-middle" style={{ background: 'var(--acc)' }} aria-label="Level up ready" /> : null}</button>)}</div>}
      {sheet && (wide || tab === 'story') && <div className="shrink-0"><Strip s={sheet} /></div>}
      <div className="flex-1 min-h-0 flex">
        {(wide || tab === 'story') && <main ref={scroller} className="flex-1 min-w-0 overflow-y-auto"><div className="w-full max-w-[640px] mx-auto px-5" style={{ paddingBottom: 110 }}>
          {story.turns.map((t) => <Scene key={t.n + '-' + t.at} t={t} story={story} draft={t === lastTurn && run ? draft : ''} last={t === lastTurn} busy={!!run} canEdit={canEdit} onUndo={undo} onRetell={retell} fresh={false} />)}
          {controls}
        </div></main>}
        {(wide || tab !== 'story') && <aside className={'overflow-y-auto px-5 pt-4 pb-28 ' + (wide ? 'w-[400px] shrink-0 border-s' : 'flex-1 min-w-0')} style={{ borderColor: 'var(--line)' }}>{wide && sheet && <div className="flex gap-5 mb-4" role="tablist">{[['hero', 'Hero'], ['folk', 'People'], ['graph', 'Who knows']].map(([k, l]) => <button key={k} role="tab" aria-selected={side === k} onClick={() => setSide(k)} className="text-[14px] h-9 border-b-2" style={{ borderColor: side === k ? 'var(--ink)' : 'transparent', color: side === k ? 'var(--ink)' : 'var(--mute)' }}>{l}</button>)}</div>}
          {sheet && (wide ? side : tab) === 'hero' ? <Sheet s={sheet} name={main} party={party} busy={!!run || !!grave} onUse={use} onLevel={levelUp} /> : sheet && (wide ? side : tab) === 'folk' ? <Folk key={story.id} folk={story.folk || []} busy={!!run || !!grave} onTalk={use} /> : <Lens story={graph} lens={shownLens} setLens={setLens} />}{!wide && run && tab === 'hero' && status}</aside>}
      </div>
    </div>
  );
}
