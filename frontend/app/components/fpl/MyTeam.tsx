'use client';

import { useState } from 'react';
import type { Advice, Option, Overview } from '../../lib/fpl';
import { fixtureText, money, signed } from '../../lib/fpl';
import Edits from './Edits';
import Pitch from './Pitch';
import SeasonChart from './SeasonChart';
import type { TeamState } from './useTeam';

const CHIP_NAMES: Record<string, string> = { wildcard: 'Wildcard', freehit: 'Free Hit', bboost: 'Bench Boost', '3xc': 'Triple Captain' };

export default function MyTeam({ team, advice, overview, onPlayer }: { team: TeamState; advice: Advice; overview: Overview; onPlayer: (id: number) => void }) {
  const [after, setAfter] = useState(true);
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
      <p>{play ? play.note : advice.chips.length ? 'None of your chips is at its best this week. The Planner has the full chip plan.' : 'You have no chips left.'}{rebuild ? ' The steps below are for keeping your current squad instead.' : ''}</p>
      {play?.name === 'wildcard' && advice.wildcard && <p className="muted small">Best squad: {advice.wildcard.squad.map((i) => P[i].name).join(', ')}</p>}
    </li>
  );
  const lastCap = advice.team.last_picks.find((p) => p.captain)?.id;
  const t = advice.team;
  const gw = advice.gameweeks[0].gw;
  const next = advice.plan?.weeks.slice(1).find((w) => w.moves.length > 0);

  return (
    <>
      <div className="glass card-pad team-bar">
        <div><h3>{t.name}</h3><p className="muted">{t.manager} · <button type="button" className="link" onClick={team.forget}>Change team</button></p></div>
        <dl>
          <div><dt>Points</dt><dd>{t.points.toLocaleString()}</dd></div><div><dt>Overall rank</dt><dd>{t.rank.toLocaleString()}</dd></div>
          <div><dt>Bank</dt><dd>{money(advice.bank)}</dd></div><div><dt>Free transfers</dt><dd>{advice.free_transfers}</dd></div>
        </dl>
      </div>
      <div className="fpl-cols">
        <div className="fpl-stack">
          <section className="glass card-pad">
            <h3>Your plan for GW{gw}</h3>
            <ol className="plan">
              {rebuild && chipStep}
              <li>
                <h4>{best.transfers === 0 ? (advice.free_transfers ? 'Save your transfer' : 'Make no more transfers') : `${rebuild ? 'If you keep the chip, make' : 'Make'} ${best.transfers === 1 ? 'this transfer' : `these ${best.transfers} transfers`}${best.hit ? ` for a −${best.hit} hit` : ''}`}</h4>
                {best.transfers === 0 ? <p>{next ? `You'll have ${next.free} free transfer${next.free === 1 ? '' : 's'} in GW${next.gw}, when the plan is ${next.moves.map((m) => `${P[m.out].name} → ${P[m.in].name}`).join(' and ')}. That's worth more than any move now.` : advice.free_transfers ? `No move gains enough to beat keeping it. You'll have ${best.free_next} free next week.` : 'You have no free transfers left, and no move is worth a hit.'}</p> : (
                  <>
                    {best.moves.map((m) => (
                      <div key={m.out} className="move">
                        <div><button type="button" className="link" onClick={() => onPlayer(m.out)}>{P[m.out].name}</button> <span aria-label="to">→</span> <button type="button" className="link in" onClick={() => onPlayer(m.in)}>{P[m.in].name}</button> <small>{money(sells[m.out])} → {money(P[m.in].price)}</small></div>
                        <p>{m.reason}</p>
                      </div>
                    ))}
                    <p>Effect on your team, counting who you&apos;d actually start: <b>{signed(best.net)} points</b> over {advice.gameweeks.length} gameweeks{best.hit ? ', after the hit' : ''}. Leaves {money(best.bank)} in the bank.</p>
                    <button type="button" className="ghost" disabled={team.busy} onClick={() => team.addMoves(best.moves.map((m) => ({ out: m.out, in: m.in })), best.bank)}>I&apos;ve made {best.transfers === 1 ? 'this' : 'these'}</button>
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

      <Edits team={team} overview={overview} />

      <section className="glass card-pad">
        <h3>Your season</h3>
        <SeasonChart weeks={t.weeks} />
        {t.chips_used.length > 0 && <p className="muted small">Chips used: {t.chips_used.map((c) => `${CHIP_NAMES[c.name] ?? c.name} in GW${c.gw}`).join(', ')}</p>}
        <h4>GW{t.last_gw} scores</h4>
        <ul className="scores">{t.last_picks.filter((p) => P[p.id]).map((p) => <li key={p.id} className={p.played ? '' : 'off'}><span>{P[p.id].name}{p.captain ? ' (C)' : ''}{p.played ? '' : ' (bench)'}</span><b>{p.points}</b></li>)}</ul>
        {t.seasons.length > 0 && <><h4>Past seasons</h4><ul className="scores">{t.seasons.slice().reverse().map((s) => <li key={s.season}><span>{s.season}<small> rank {s.rank.toLocaleString()}</small></span><b>{s.points.toLocaleString()}</b></li>)}</ul></>}
      </section>
    </>
  );
}
