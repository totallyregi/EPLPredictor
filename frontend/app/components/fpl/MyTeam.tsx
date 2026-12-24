'use client';

import { ReactNode, useState } from 'react';
import type { Advice, Line, Option, Overview } from '../../lib/fpl';
import { fixtureText, money, signed } from '../../lib/fpl';
import { canSwap, fit, lineDiff, linePoints, setCaptain, setVice, swap } from '../../lib/lineup';
import Chips, { CHIP_NAMES } from './Chips';
import Pitch from './Pitch';
import SeasonChart from './SeasonChart';
import TransferEditor from './TransferEditor';
import type { TeamState } from './useTeam';

const and = (names: string[]) => (names.length < 2 ? names.join('') : `${names.slice(0, -1).join(', ')} and ${names[names.length - 1]}`);

function Step({ done, title, children }: { done?: boolean; title: string; children?: ReactNode }) {
  return <li className={done ? 'ok' : ''}><h4>{title}{done && <span className="tick">Done</span>}</h4>{children}</li>;
}

export default function MyTeam({ team, advice, overview, onPlayer }: { team: TeamState; advice: Advice; overview: Overview; onPlayer: (id: number) => void }) {
  const [view, setView] = useState<'mine' | 'best'>('mine');
  const [editor, setEditor] = useState<{ first: number | null } | null>(null);
  const [selected, setSelected] = useState<number | null>(null);
  const [swapping, setSwapping] = useState(false);
  const P = advice.players;
  const t = advice.team;
  const gw = advice.gameweeks[0].gw;
  const name = (id: number) => P[id].name;
  const ids = advice.squad.map((s) => s.id);
  const sells = Object.fromEntries(advice.squad.map((s) => [s.id, s.sell])) as Record<number, number>;
  const best = advice.options.find((o) => o.recommended) as Option;
  const play = advice.chips.find((c) => c.advice === 'play');
  const planned = advice.chips.filter((c) => c.advice === 'plan').sort((a, b) => (a.play_gw ?? 0) - (b.play_gw ?? 0));
  const next = advice.plan?.weeks.slice(1).find((w) => w.moves.length > 0);
  const close = advice.options.find((o) => o.transfers === 1 && !o.recommended && !o.hit && o.net > 0);
  const chipSquad = advice.plan?.weeks[0].chip_squad;
  const rebuild = Boolean(chipSquad);                          // Wildcard or Free Hit this week

  const mine = fit(team.line ?? advice.base.lineup, ids, P, advice.lineup_now);
  const moving = rebuild || best.moves.length > 0;             // the suggested team includes players you don't have yet
  const mineView = view === 'mine';
  // My team: the best use of the squad shown, with no transfers. Suggested: the best team after the recommended moves.
  const target = mineView || !moving ? advice.lineup_now : advice.lineup;
  const gap = linePoints(advice.lineup_now, P) - linePoints(mine, P);
  const extra = linePoints(advice.lineup, P) - linePoints(advice.lineup_now, P);
  const diff = lineDiff(mine, target);
  const armband = P[target.captain].xp[0] - (P[mine.captain]?.xp[0] ?? 0);
  const captainDone = mine.captain === target.captain;
  const teamDone = !diff.start.length && !diff.order;
  const line = mineView ? mine : target;
  const fresh = new Set(mineView ? advice.pending.map((m) => m.in) : [...target.starters, ...target.bench].filter((id) => !(id in sells)));

  const bare = (l: Line): Line => ({ starters: l.starters, bench: l.bench, captain: l.captain, vice: l.vice });
  const show = (v: 'mine' | 'best') => { setView(v); setSelected(null); setSwapping(false); };
  const change = (l: typeof mine) => { team.setLine(l); setSelected(null); setSwapping(false); };
  const tap = (id: number) => {
    if (!mineView) { onPlayer(id); return; }
    if (swapping && selected !== null && id !== selected) { change(swap(mine, selected, id)); return; }
    setSwapping(false);
    setSelected(id === selected ? null : id);
  };
  const targets = swapping && selected !== null ? new Set(ids.filter((id) => canSwap(mine, selected, id, P))) : null;
  const starts = selected !== null && mine.starters.includes(selected);

  const transferStep = (
    <Step title={best.transfers === 0 ? (advice.free_transfers ? 'Save your free transfer' : 'Make no more transfers') : `Make ${best.transfers === 1 ? 'this transfer' : `these ${best.transfers} transfers`}${best.hit ? ` for a −${best.hit} hit` : ''}`}>
      {best.transfers === 0 ? <><p>{next ? `You'll have ${next.free} in GW${next.gw} for ${and(next.moves.map((m) => `${name(m.out)} → ${name(m.in)}`))}, which gains more than any move now.` : advice.free_transfers ? `No move gains enough to be worth using it. You'll have ${best.free_next} next week.` : 'You have no free transfers left, and no move is worth a hit.'}</p>
        {close && <div className="move"><p>Closest call: <b>{name(close.moves[0].out)} → {name(close.moves[0].in)}</b>, about {signed(close.net)} points over {advice.gameweeks.length} gameweeks. That&apos;s within normal luck, so a saved transfer is worth more.</p><ul className="why">{(close.moves[0].reasons ?? []).map((x) => <li key={x}>{x}</li>)}</ul></div>}</> : (
        <>
          {best.moves.map((m) => (
            <div key={m.out} className="move">
              <div><button type="button" className="link" onClick={() => onPlayer(m.out)}>{name(m.out)}</button> <span aria-label="to">→</span> <button type="button" className="link in" onClick={() => onPlayer(m.in)}>{name(m.in)}</button> <small>{money(sells[m.out])} → {money(P[m.in].price)}</small></div>
              <ul className="why">{(m.reasons ?? []).map((x) => <li key={x}>{x}</li>)}{(m.cautions ?? []).map((x) => <li key={x} className="risk">Watch out: {x}</li>)}</ul>
            </div>
          ))}
          <p>Worth about <b>{signed(best.net)} points</b> to your team over {advice.gameweeks.length} gameweeks{best.hit ? ', after the hit' : ''}. {best.confidence ? `Past moves like this paid off about ${Math.round(best.confidence * 100)}% of the time.` : ''} Leaves {money(best.bank)} in the bank.</p>
          <button type="button" className="ghost" disabled={team.busy} onClick={() => team.addMoves(best.moves.map((m) => ({ out: m.out, in: m.in, sold: sells[m.out], paid: P[m.in].price })), best.bank)}>I&apos;ve made {best.transfers === 1 ? 'this' : 'these'} on FPL</button>
        </>
      )}
    </Step>
  );
  const chipStep = (
    <Step title={play ? `Play your ${play.label}` : planned.length ? `Keep your ${and(planned.map((c) => `${c.label} for GW${c.play_gw}`))}` : 'Don’t play a chip'}>
      <p>{play ? play.note : planned.length ? `No chip this week.${advice.chips_until ? ` Unused chips are lost after GW${advice.chips_until}.` : ''}` : 'No chip is worth playing this week.'}</p>
      {rebuild && <p>Pick the squad shown.{play?.name === 'freehit' ? ' Your own squad returns next week.' : ''}</p>}
    </Step>
  );
  const captainStep = mineView ? (
    <Step done={captainDone} title={captainDone ? `${name(target.captain)} is captain` : `Captain ${name(target.captain)}`}>
      {captainDone ? <p>{(P[target.captain].xp[0] * 2).toFixed(1)} projected points against {fixtureText(P[target.captain].fixtures[0])}.</p> : (
        <>
          <p>Projects {(P[target.captain].xp[0] * 2).toFixed(1)} points against {fixtureText(P[target.captain].fixtures[0])}{armband >= 0.05 ? `, ${armband.toFixed(1)} more than ${name(mine.captain)}` : ''}.</p>
          <button type="button" className="ghost" onClick={() => change(mine.starters.includes(target.captain) ? setCaptain(mine, target.captain) : bare(target))}>Set as my captain</button>
        </>
      )}
    </Step>
  ) : (
    <Step title={`Captain ${name(target.captain)}`}><p>Projects {(P[target.captain].xp[0] * 2).toFixed(1)} points against {fixtureText(P[target.captain].fixtures[0])}. Vice-captain: {name(target.vice)}.</p></Step>
  );
  const teamStep = mineView ? (
    <Step done={teamDone} title={diff.start.length ? `Start ${and(diff.start.map(name))}` : diff.order ? 'Reorder your bench' : 'Your starting team is right'}>
      {diff.sit.length > 0 && <p>Bench {and(diff.sit.map(name))}.</p>}
      {!teamDone && <p>Bench order: {target.bench.slice(1).map(name).join(', ')}.</p>}
      {!teamDone && <button type="button" className="ghost" onClick={() => change(bare(target))}>Use the best line-up</button>}
    </Step>
  ) : (
    <Step title="Start the team shown"><p>Bench order: {target.bench.slice(1).map(name).join(', ')}, with {name(target.bench[0])} as reserve keeper.</p></Step>
  );

  return (
    <>
      <div className="glass card-pad team-bar">
        <div><h3>{t.name}</h3><p className="muted">{t.manager} · <button type="button" className="link" onClick={team.forget}>Change team</button></p></div>
        <dl>
          <div><dt>Points</dt><dd>{t.points.toLocaleString()}</dd></div><div><dt>Overall rank</dt><dd>{t.rank.toLocaleString()}</dd></div>
          <div><dt>Bank</dt><dd>{money(advice.bank)}</dd></div><div><dt>Free transfers</dt><dd>{advice.free_transfers}</dd></div>
        </dl>
      </div>
      {editor && <TransferEditor team={team} advice={advice} overview={overview} first={editor.first} onClose={() => setEditor(null)} />}

      <div className="fpl-cols team-cols">
        <section className="glass card-pad">
          <div className="sub-head pitch-head">
            <div><h3>{linePoints(line, P).toFixed(1)} projected points</h3><p className="muted small">{mineView ? (gap >= 0.05 ? `Your best line-up projects ${gap.toFixed(1)} more` : 'This is the best line-up for your squad') : rebuild ? `With your ${play?.label}` : moving ? `After the suggested transfers (${signed(extra)} this week)` : 'No transfers suggested, so this is your best line-up'}</p></div>
            <div className="seg small-seg" role="group" aria-label="Team shown">{([['mine', 'My team'], ['best', 'Suggested']] as const).map(([v, l]) => <button key={v} type="button" aria-pressed={view === v} className={view === v ? 'on' : ''} onClick={() => show(v)}>{view === v && <span className="seg-pill" />}<span>{l}</span></button>)}</div>
          </div>
          {mineView && (
            <div className="pitch-tools">
              <p className="small">Tap a player to bench, captain or transfer them.</p>
              <div>{team.line && <button type="button" className="ghost" onClick={() => change(fit(advice.base.lineup, ids, P, advice.lineup_now))}>Reset line-up</button>}
                <button type="button" className="ghost" disabled={team.busy} onClick={() => setEditor({ first: null })}>{advice.pending.length ? `Transfers (${advice.pending.length})` : 'Enter transfers'}</button></div>
            </div>
          )}
          <Pitch line={line} players={P} sells={sells} fresh={fresh} selected={mineView ? selected : null} targets={targets} onPlayer={tap} />
          {mineView && selected !== null && (
            <div className="actions" role="toolbar" aria-label={`Actions for ${name(selected)}`}>
              <b aria-live="polite">{swapping ? `Tap who to swap ${name(selected)} with` : name(selected)}</b>
              <div>
                {swapping ? <button type="button" className="ghost" onClick={() => setSwapping(false)}>Cancel swap</button> : (
                  <>
                    <button type="button" className="ghost" onClick={() => setSwapping(true)}>{starts ? 'Bench' : 'Swap in'}</button>
                    {starts && mine.captain !== selected && <button type="button" className="ghost" onClick={() => change(setCaptain(mine, selected))}>Captain</button>}
                    {starts && mine.vice !== selected && <button type="button" className="ghost" onClick={() => change(setVice(mine, selected))}>Vice</button>}
                    <button type="button" className="ghost" disabled={team.busy} onClick={() => { setEditor({ first: selected }); setSelected(null); }}>Transfer out</button>
                    <button type="button" className="ghost" onClick={() => onPlayer(selected)}>Stats</button>
                  </>
                )}
              </div>
            </div>
          )}
        </section>

        <div className="fpl-stack">
          <section className="glass card-pad">
            <h3>{mineView ? 'Best use of your current team' : `Suggested moves for GW${gw}`}</h3>
            <p className="done">{mineView ? 'Based on the squad shown, with no transfers.' : rebuild ? `Your ${play?.label} squad, and how to line it up.` : best.moves.length ? 'Transfers worth making, and the team to pick after them.' : 'No transfer this week, and the team to pick.'}</p>
            <ol className="plan">
              {!mineView && !rebuild && transferStep}
              {!mineView && rebuild && chipStep}
              {captainStep}
              {teamStep}
              {!rebuild && chipStep}
            </ol>
            {mineView && <p className="more-moves">{rebuild ? <>This is a good week to play your <b>{play?.label}</b> instead.</> : best.moves.length > 0 ? <>Open to transfers? {best.moves.length === 1 ? 'One move gains' : `${best.moves.length} moves gain`} <b>{signed(best.net)}</b> points over {advice.gameweeks.length} gameweeks.</> : 'No transfer is worth making this week.'} <button type="button" className="link" onClick={() => show('best')}>{rebuild ? 'See the squad' : best.moves.length > 0 ? 'See suggested transfers' : 'See why'}</button></p>}
            <p className="footnote">Changes here are for planning only. Make them on the FPL website or app too.</p>
          </section>
          {advice.alerts.length > 0 && <section className="glass card-pad"><h3>Watch these players</h3><ul className="alerts">{advice.alerts.map((a, i) => <li key={i}><button type="button" className="link" onClick={() => onPlayer(a.id)}>{name(a.id)}</button> {a.text}</li>)}</ul></section>}
        </div>
      </div>

      <Chips team={team} advice={advice} />

      <details className="glass card-pad season-box">
        <summary>Your season so far</summary>
        <SeasonChart weeks={t.weeks} />
        {t.chips_used.length > 0 && <p className="muted small">Chips used: {t.chips_used.map((c) => `${CHIP_NAMES[c.name as keyof typeof CHIP_NAMES] ?? c.name} in GW${c.gw}`).join(', ')}</p>}
        <h4>GW{t.last_gw} scores</h4>
        <ul className="scores">{t.last_picks.filter((p) => P[p.id]).map((p) => <li key={p.id} className={p.played ? '' : 'off'}><span>{name(p.id)}{p.captain ? ' (C)' : ''}{p.played ? '' : ' (bench)'}</span><b>{p.points}</b></li>)}</ul>
        {t.seasons.length > 0 && <><h4>Past seasons</h4><ul className="scores">{t.seasons.slice().reverse().map((s) => <li key={s.season}><span>{s.season}<small> rank {s.rank.toLocaleString()}</small></span><b>{s.points.toLocaleString()}</b></li>)}</ul></>}
      </details>
    </>
  );
}
