'use client';

import { FormEvent, useCallback, useEffect, useMemo, useRef, useState } from 'react';
import type { Advice, FplPlayer, Lineup, Option, Overview, Week } from '../../lib/fpl';
import { fixtureText, fplFetch, money, signed } from '../../lib/fpl';
import Shirt, { Flag } from './Shirt';

const KEY = 'fpl-team';
const CHIP_NAMES: Record<string, string> = { wildcard: 'Wildcard', freehit: 'Free Hit', bboost: 'Bench Boost', '3xc': 'Triple Captain' };
interface Saved { id: number; gw: number; made: { out: number; in: number }[]; bank: string; free: string; league: number | null; stance: 'auto' | 'chase' | 'protect' }

const parseId = (text: string) => {
  const m = text.match(/entry\/(\d+)/) ?? text.trim().match(/^(\d+)$/);
  return m ? Number(m[1]) : null;
};

/* ---------- Connect ---------- */
function Connect({ onSave }: { onSave: (id: number) => void }) {
  const [text, setText] = useState('');
  const [error, setError] = useState('');
  const submit = (e: FormEvent) => {
    e.preventDefault();
    const id = parseId(text);
    if (id) onSave(id);
    else setError('Enter the number from your FPL points page, or paste the whole link.');
  };
  return (
    <form className="glass card-pad connect" onSubmit={submit}>
      <h3>Load your team</h3>
      <p className="muted">On the FPL website, open Points. The address looks like fantasy.premierleague.com/entry/<b>1234567</b>/event/16. That number is your team ID.</p>
      <div className="row"><label>Team ID or link<input value={text} onChange={(e) => setText(e.target.value)} inputMode="url" autoComplete="off" aria-describedby="id-help" /></label><button type="submit" className="cta">Load team</button></div>
      {error && <p className="err" role="alert">{error}</p>}
      <p id="id-help" className="footnote">No password needed. The ID is remembered in this browser only.</p>
    </form>
  );
}

/* ---------- Pitch ---------- */
function Pitch({ line, players, sells, fresh, onPlayer }: { line: Lineup; players: Record<string, FplPlayer>; sells: Record<number, number>; fresh: Set<number>; onPlayer: (id: number) => void }) {
  const card = (id: number) => {
    const p = players[id];
    const role = id === line.captain ? 'C' : id === line.vice ? 'V' : null;
    return (
      <button key={id} type="button" className={`pl ${fresh.has(id) ? 'new' : ''}`} onClick={() => onPlayer(id)}>
        <span className="pl-shirt"><Shirt p={p} />{role && <i className="arm" title={role === 'C' ? 'Captain' : 'Vice-captain'}>{role}</i>}<Flag p={p} /></span>
        <b>{p.name}</b><span className="pl-x">{(p.xp[0] * (role === 'C' ? 2 : 1)).toFixed(1)}</span><small>{fixtureText(p.fixtures[0])}</small>
        <small className="muted">{fresh.has(id) ? 'New' : `Sells ${money(sells[id] ?? p.price)}`}</small>
      </button>
    );
  };
  return (
    <div className="pitch">
      {(['GKP', 'DEF', 'MID', 'FWD'] as const).map((pos) => <div key={pos} className="line">{line.starters.filter((id) => players[id].pos === pos).map(card)}</div>)}
      <div className="bench"><span>Bench, in order</span><div className="line">{line.bench.map(card)}</div></div>
    </div>
  );
}

/* ---------- Season chart ---------- */
function SeasonChart({ weeks }: { weeks: Week[] }) {
  const [hover, setHover] = useState<number | null>(null);
  const W = 720, H = 190, L = 30, B = 24, T = 10;
  const top = Math.ceil(Math.max(...weeks.flatMap((w) => [w.points, w.average]), 40) / 20) * 20;
  const step = (W - L) / weeks.length;
  const y = (v: number) => T + (1 - Math.max(0, v) / top) * (H - T - B);
  const bar = Math.min(24, step - 6);
  const w = weeks[hover ?? weeks.length - 1];
  return (
    <div>
      <p className="chart-read" aria-live="polite"><b>GW{w.gw}: {w.points} points</b> · average {w.average} · overall rank {w.rank.toLocaleString()} · {w.bench} left on bench{w.hit ? ` · −${w.hit} hit` : ''}</p>
      <svg viewBox={`0 0 ${W} ${H}`} role="img" aria-label="Your points each gameweek compared with the FPL average" className="season" onMouseLeave={() => setHover(null)}>
        {[0, top / 2, top].map((v) => <g key={v}><line x1={L} x2={W} y1={y(v)} y2={y(v)} stroke="rgba(255,255,255,0.08)" /><text x={L - 6} y={y(v) + 4} textAnchor="end">{v}</text></g>)}
        {weeks.map((k, i) => {
          const cx = L + step * i + step / 2;
          return (
            <g key={k.gw} onMouseEnter={() => setHover(i)} onClick={() => setHover(i)}>
              <rect x={L + step * i} y={T} width={step} height={H - T} fill="transparent" />
              <path d={`M${cx - bar / 2},${y(0)}V${Math.min(y(0), y(k.points) + 4)}q0,-4 4,-4h${bar - 8}q4,0 4,4V${y(0)}z`} fill="#5b8cff" opacity={hover === null || hover === i ? 1 : 0.5} />
              <line x1={cx - bar / 2 - 2} x2={cx + bar / 2 + 2} y1={y(k.average)} y2={y(k.average)} stroke="#eef1f8" strokeWidth="2" />
              <text x={cx} y={H - 7} textAnchor="middle">{k.gw}</text>
            </g>
          );
        })}
      </svg>
      <p className="legend"><span><i className="you" />Your points, after hits</span><span><i className="avg" />FPL average</span></p>
    </div>
  );
}

/* ---------- Transfers already made ---------- */
function Edits({ saved, advice, overview, busy, onChange }: { saved: Saved; advice: Advice | null; overview: Overview; busy: boolean; onChange: (s: Partial<Saved>) => void }) {
  const [out, setOut] = useState('');
  const [query, setQuery] = useState('');
  const [bank, setBank] = useState(saved.bank);
  const [free, setFree] = useState(saved.free);
  useEffect(() => { setBank(saved.bank); setFree(saved.free); }, [saved.bank, saved.free]);
  const all = useMemo(() => ({ ...Object.fromEntries(overview.players.map((p) => [p.id, p])), ...(advice?.players ?? {}) }) as Record<string, FplPlayer>, [overview, advice]);
  const owned = new Set(advice?.squad.map((s) => s.id));
  const leaving = out ? all[out] : null;
  const matches = leaving && query.trim().length > 1 ? overview.players.filter((p) => p.pos === leaving.pos && !owned.has(p.id) && p.buyable && `${p.name} ${p.full_name}`.toLowerCase().includes(query.trim().toLowerCase())).slice(0, 6) : [];
  const badBank = bank !== '' && !(Number(bank) >= 0 && Number(bank) <= 100);
  return (
    <details className="glass card-pad edits" open={saved.made.length > 0}>
      <summary>Already made transfers this week, or are the numbers wrong?</summary>
      <p className="muted">FPL keeps new transfers private until the deadline, so add them here.</p>
      {saved.made.length > 0 && (
        <ul className="made">{saved.made.map((m, i) => <li key={`${m.out}-${m.in}`}><span>{all[m.out]?.name ?? `Player ${m.out}`} → <b>{all[m.in]?.name ?? `Player ${m.in}`}</b></span>{i === saved.made.length - 1 && <button type="button" className="ghost" disabled={busy} onClick={() => onChange({ made: saved.made.slice(0, -1) })}>Undo</button>}</li>)}</ul>
      )}
      {advice && (
        <div className="row">
          <label>Player out<select value={out} onChange={(e) => { setOut(e.target.value); setQuery(''); }}><option value="">Choose…</option>{advice.squad.map((s) => <option key={s.id} value={s.id}>{all[s.id].name} ({money(s.sell)})</option>)}</select></label>
          <label>Player in<input type="search" value={query} disabled={!out} onChange={(e) => setQuery(e.target.value)} placeholder={out ? 'Type a name' : 'Choose who left first'} /></label>
        </div>
      )}
      {matches.length > 0 && <div className="found">{matches.map((p) => <button key={p.id} type="button" className="ghost" disabled={busy} onClick={() => { onChange({ made: [...saved.made, { out: Number(out), in: p.id }] }); setOut(''); setQuery(''); }}>{p.name} · {p.team} · {money(p.price)}</button>)}</div>}
      <form className="row" onSubmit={(e) => { e.preventDefault(); if (!badBank) onChange({ bank, free }); }}>
        <label>Money in bank (£m)<input inputMode="decimal" value={bank} onChange={(e) => setBank(e.target.value)} placeholder={advice ? advice.bank.toFixed(1) : ''} aria-invalid={badBank} /></label>
        <label>Free transfers left<select value={free} onChange={(e) => setFree(e.target.value)}><option value="">Automatic{advice && !saved.free ? ` (${advice.free_transfers})` : ''}</option>{[0, 1, 2, 3, 4, 5].map((n) => <option key={n}>{n}</option>)}</select></label>
        <button type="submit" className="ghost" disabled={busy || badBank}>Update</button>
      </form>
      {badBank && <p className="err" role="alert">Enter the bank as a number, such as 1.5.</p>}
    </details>
  );
}

/* ---------- Main ---------- */
export default function MyTeam({ overview, onPlayer }: { overview: Overview; onPlayer: (id: number) => void }) {
  const gw = overview.gameweeks[0].gw;
  const [saved, setSaved] = useState<Saved | null>(null);
  const [ready, setReady] = useState(false);
  const [advice, setAdvice] = useState<Advice | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [after, setAfter] = useState(true);
  const request = useRef(0);

  useEffect(() => {
    try {
      const s = JSON.parse(localStorage.getItem(KEY) ?? 'null') as Saved | null;
      // Edits belong to one gameweek; once the deadline passes FPL has the real squad.
      if (s?.id) setSaved(s.gw === gw ? s : { ...s, gw, made: [], bank: '', free: '' });
    } catch { /* storage blocked or damaged: start fresh */ }
    setReady(true);
  }, [gw]);

  const run = useCallback((s: Saved) => {
    const n = ++request.current;
    setBusy(true);
    setError('');
    fplFetch<Advice>('advice', { entry_id: s.id, made: s.made, bank: s.bank === '' ? null : Number(s.bank), free_transfers: s.free === '' ? null : Number(s.free), league_id: s.league, stance: s.stance })
      .then((a) => { if (n === request.current) setAdvice(a); })
      .catch((e) => { if (n === request.current) setError(e.message); })
      .finally(() => { if (n === request.current) setBusy(false); });
  }, []);

  useEffect(() => {
    if (!saved) return;
    try { localStorage.setItem(KEY, JSON.stringify(saved)); } catch { /* still works for this visit */ }
    run(saved);
  }, [saved, run]);

  const change = (s: Partial<Saved>) => setSaved((cur) => (cur ? { ...cur, ...s } : cur));
  const forget = () => {
    request.current++;
    try { localStorage.removeItem(KEY); } catch { /* nothing stored */ }
    setSaved(null); setAdvice(null); setError(''); setBusy(false);
  };

  if (!ready) return null;
  if (!saved) return <Connect onSave={(id) => setSaved({ id, gw, made: [], bank: '', free: '', league: null, stance: 'auto' })} />;
  const edits = <Edits saved={saved} advice={advice} overview={overview} busy={busy} onChange={change} />;
  if (!advice) {
    return (
      <div className="fpl-stack">
        {error ? <div className="glass card-pad" role="alert"><p>{error}</p><div className="row"><button type="button" className="cta" onClick={() => run(saved)}>Try again</button><button type="button" className="ghost" onClick={forget}>Use a different team</button></div></div>
          : <div className="glass card-pad tr-loading"><span className="spinner" /> Loading your team and testing transfers. This can take up to a minute.</div>}
        {error && saved.made.length > 0 && edits}
      </div>
    );
  }

  const P = advice.players;
  const best = advice.options.find((o) => o.recommended) as Option;
  const line = after ? advice.lineup : advice.lineup_now;
  const fresh = new Set(after ? best.moves.map((m) => m.in) : []);
  const sells = Object.fromEntries(advice.squad.map((s) => [s.id, s.sell]));
  const play = advice.chips.find((c) => c.advice === 'play');
  // A Wildcard or Free Hit replaces ordinary transfers, so it has to come first.
  const rebuild = play?.name === 'wildcard' || play?.name === 'freehit';
  const chipStep = (
    <li>
      <h4>{play ? `Play your ${play.label}` : 'Don’t play a chip'}</h4>
      <p>{play ? play.note : advice.chips.length ? 'None of your chips is at its best this week. See the chip plan below.' : 'You have no chips left.'}{rebuild ? ' The steps below are for keeping your current squad instead.' : ''}</p>
      {play?.name === 'wildcard' && advice.wildcard && <p className="muted small">Best squad: {advice.wildcard.squad.map((i) => P[i].name).join(', ')}</p>}
    </li>
  );
  const lastCap = advice.team.last_picks.find((p) => p.captain)?.id;
  const lg = advice.league;
  const later = advice.chips.filter((c) => c.advice === 'later');
  const t = advice.team;

  return (
    <div className={`fpl-stack ${busy ? 'busy' : ''}`} aria-busy={busy}>
      <div className="glass card-pad team-bar">
        <div><h3>{t.name}</h3><p className="muted">{t.manager} · <button type="button" className="link" onClick={forget}>Change team</button></p></div>
        <dl>
          <div><dt>Points</dt><dd>{t.points.toLocaleString()}</dd></div><div><dt>Overall rank</dt><dd>{t.rank.toLocaleString()}</dd></div>
          <div><dt>Bank</dt><dd>{money(advice.bank)}</dd></div><div><dt>Free transfers</dt><dd>{advice.free_transfers}</dd></div>
        </dl>
      </div>
      {error && <div className="glass card-pad err" role="alert">{error} The advice below is from before that change.</div>}
      {busy && <p className="tr-loading" role="status"><span className="spinner" /> Updating your advice…</p>}

      <div className="fpl-cols">
        <div className="fpl-stack">
          <section className="glass card-pad">
            <h3>Your plan for GW{gw}</h3>
            <ol className="plan">
              {rebuild && chipStep}
              <li>
                <h4>{best.transfers === 0 ? (advice.free_transfers ? 'Save your transfer' : 'Make no more transfers') : `${rebuild ? 'If you keep the chip, make' : 'Make'} ${best.transfers === 1 ? 'this transfer' : `these ${best.transfers} transfers`}${best.hit ? ` for a −${best.hit} hit` : ''}`}</h4>
                {best.transfers === 0 ? <p>{advice.free_transfers ? `No move gains enough to beat keeping it. You'll have ${best.free_next} free next week.` : 'You have no free transfers left, and no move is worth a hit.'}</p> : (
                  <>
                    {best.moves.map((m) => (
                      <div key={m.out} className="move">
                        <div><button type="button" className="link" onClick={() => onPlayer(m.out)}>{P[m.out].name}</button> <span aria-label="to">→</span> <button type="button" className="link in" onClick={() => onPlayer(m.in)}>{P[m.in].name}</button> <small>{money(sells[m.out])} → {money(P[m.in].price)}</small></div>
                        <p>{m.reason}</p>
                      </div>
                    ))}
                    <p>Effect on your team, counting who you&apos;d actually start: <b>{signed(best.net)} points</b> over {advice.gameweeks.length} gameweeks{best.hit ? ', after the hit' : ''}. Leaves {money(best.bank)} in the bank.</p>
                    <button type="button" className="ghost" disabled={busy} onClick={() => change({ made: [...saved.made, ...best.moves.map((m) => ({ out: m.out, in: m.in }))], bank: '', free: '' })}>I&apos;ve made {best.transfers === 1 ? 'this' : 'these'}</button>
                  </>
                )}
              </li>
              <li>
                <h4>Captain {P[advice.lineup.captain].name}</h4>
                <p>{(P[advice.lineup.captain].xp[0] * 2).toFixed(1)} projected points as captain against {fixtureText(P[advice.lineup.captain].fixtures[0])}{lastCap && lastCap !== advice.lineup.captain ? ', a change from last week' : ''}. Vice-captain: {P[advice.lineup.vice].name}.</p>
                <p className="muted small">Next best: {advice.lineup.captain_options.filter((i) => i !== advice.lineup.captain).map((i) => `${P[i].name} ${(P[i].xp[0] * 2).toFixed(1)}`).join(', ')}</p>
              </li>
              <li><h4>Bench {advice.lineup.bench.slice(1).map((i) => P[i].name).join(', ')}</h4><p>In that order, with {P[advice.lineup.bench[0]].name} as reserve keeper. The starting XI projects {advice.lineup.points.toFixed(1)} points.</p></li>
              {!rebuild && chipStep}
            </ol>
          </section>
          {advice.alerts.length > 0 && <section className="glass card-pad"><h3>Watch these players</h3><ul className="alerts">{advice.alerts.map((a, i) => <li key={i}><button type="button" className="link" onClick={() => onPlayer(a.id)}>{P[a.id].name}</button> {a.text}</li>)}</ul></section>}
        </div>

        <section className="glass card-pad">
          <div className="sub-head"><h3>{line.points.toFixed(1)} projected points</h3><div className="seg small-seg" role="group" aria-label="Line-up shown">{([[true, 'After plan'], [false, 'Current squad']] as const).map(([v, l]) => <button key={l} type="button" aria-pressed={after === v} className={after === v ? 'on' : ''} onClick={() => setAfter(v)}>{after === v && <span className="seg-pill" />}<span>{l}</span></button>)}</div></div>
          <Pitch line={line} players={P} sells={sells} fresh={fresh} onPlayer={onPlayer} />
        </section>
      </div>

      {edits}

      <section className="glass card-pad">
        <h3>Transfer options compared</h3>
        <div className="fpl-scroll"><table className="fpl-table"><thead><tr><th>Moves</th><th className="n">Hit</th><th className="n">GW{gw} gain</th><th className="n">{advice.gameweeks.length}-week gain</th><th className="n">After hit</th><th className="n">Free next week</th></tr></thead>
          <tbody>
            {[...advice.options, ...advice.alternatives].map((o, i) => (
              <tr key={i} className={o.recommended ? 'hl' : ''}><td>{o.moves.length ? o.moves.map((m) => <div key={m.out}>{P[m.out].name} → {P[m.in].name}</div>) : 'No transfer'}{o.recommended && <small className="rec">Recommended</small>}</td>
                <td className="n">{o.hit ? `−${o.hit}` : '0'}</td><td className="n">{signed(o.gain_next)}</td><td className="n">{signed(o.gain)}</td><td className="n total">{signed(o.net)}</td><td className="n">{o.free_next}</td></tr>
            ))}
          </tbody></table></div>
        <p className="footnote">A saved free transfer is valued at {advice.rules.free_value} points. A hit must beat its 4-point cost by at least {advice.rules.hit_margin} more. Later gameweeks count slightly less.</p>
      </section>

      <section className="glass card-pad">
        <div className="sub-head league-head"><h3>Mini-league mode</h3>
          <div className="row">
            <label>League<select value={saved.league ?? ''} disabled={busy} onChange={(e) => change({ league: e.target.value ? Number(e.target.value) : null })}><option value="">Off: best overall rank</option>{t.leagues.map((l) => <option key={l.id} value={l.id}>{l.name}</option>)}</select></label>
            {saved.league && <label>Approach<select value={saved.stance} disabled={busy} onChange={(e) => change({ stance: e.target.value as Saved['stance'] })}><option value="auto">Automatic</option><option value="chase">Chase: be different</option><option value="protect">Protect: match rivals</option></select></label>}
          </div>
        </div>
        {!lg && <p className="muted">{t.leagues.length ? 'Pick a league to compare squads with the managers around you and tilt the advice above.' : 'You aren’t in any private leagues yet.'}</p>}
        {lg && (
          <>
            <p>You&apos;re {lg.rank === 1 ? 'leading' : `ranked ${lg.rank.toLocaleString()} in`} {lg.name}. The advice above is <b>{lg.stance === 'chase' ? 'favouring players your rivals don’t own' : 'favouring players your rivals own'}</b>, by up to 10%.</p>
            <div className="fpl-scroll"><table className="fpl-table"><thead><tr><th>Rival</th><th className="n">Gap to you</th><th className="n">Players shared</th><th>Last captain</th><th>Best players you don&apos;t own</th></tr></thead>
              <tbody>{lg.rivals.map((r) => <tr key={r.entry}><td><b>{r.rank}. {r.team}</b><small>{r.manager}</small></td><td className="n">{r.gap > 0 ? '+' : r.gap < 0 ? '−' : ''}{Math.abs(r.gap)}</td><td className="n">{r.shared} of 15</td><td>{r.captain}</td><td>{r.threats.join(', ')}</td></tr>)}</tbody></table></div>
            <p className="footnote">Rival squads are from the last deadline.</p>
          </>
        )}
      </section>

      <section className="glass card-pad">
        <h3>Chip plan</h3>
        {!advice.chips.length && <p className="muted">You&apos;ve used every chip.</p>}
        <div className="chips">{advice.chips.filter((c) => c.advice !== 'later').map((c) => (
          <div key={`${c.name}${c.from}`} className={`chip-card ${c.advice}`}><h4>{c.label}<span>{c.advice === 'play' ? 'Play now' : c.advice === 'plan' ? `Plan for GW${c.play_gw}` : 'Hold'}</span></h4><p>{c.note}</p>
            {c.weeks.length > 0 && <p className="muted small">{c.weeks.map((w) => `GW${w.gw} +${w.gain.toFixed(0)}`).join(' · ')}</p>}</div>
        ))}</div>
        {later.length > 0 && <p className="footnote">Second set, from GW{later[0].from}: {later.map((c) => c.label).join(', ')}.</p>}
        {advice.wildcard && <details className="wild"><summary>See the best Wildcard squad for {money(advice.budget)}</summary><p>{advice.wildcard.squad.map((i) => `${P[i].name} (${P[i].pos}, ${money(P[i].price)})`).join(' · ')}</p></details>}
      </section>

      <section className="glass card-pad">
        <h3>Your season</h3>
        <SeasonChart weeks={t.weeks} />
        {t.chips_used.length > 0 && <p className="muted small">Chips used: {t.chips_used.map((c) => `${CHIP_NAMES[c.name] ?? c.name} in GW${c.gw}`).join(', ')}</p>}
        <h4>GW{t.last_gw} scores</h4>
        <ul className="scores">{t.last_picks.filter((p) => P[p.id]).map((p) => <li key={p.id} className={p.played ? '' : 'off'}><span>{P[p.id].name}{p.captain ? ' (C)' : ''}{p.played ? '' : ' (bench)'}</span><b>{p.points}</b></li>)}</ul>
        {t.seasons.length > 0 && <><h4>Past seasons</h4><ul className="scores">{t.seasons.slice().reverse().map((s) => <li key={s.season}><span>{s.season}<small> rank {s.rank.toLocaleString()}</small></span><b>{s.points.toLocaleString()}</b></li>)}</ul></>}
      </section>
    </div>
  );
}
