'use client';

import type { Advice } from '../../lib/fpl';
import { fixtureText, money, signed } from '../../lib/fpl';

const CHIP_CLASH = new Set(['wildcard', 'freehit']);

export default function Planner({ advice, onPlayer }: { advice: Advice; onPlayer: (id: number) => void }) {
  const P = advice.players;
  const gw = advice.gameweeks[0].gw;
  const later = advice.chips.filter((c) => c.advice === 'later');
  return (
    <>
      {advice.plan && (
        <section className="glass card-pad">
          <h3>Your next {advice.plan.weeks.length} gameweeks: {signed(advice.plan.net)} points against making no moves</h3>
          <ol className="weeks">
            {advice.plan.weeks.map((w) => {
              const chip = advice.chips.find((c) => c.play_gw === w.gw);
              return (
                <li key={w.gw}>
                  <h4>GW{w.gw}</h4>
                  {w.moves.length ? w.moves.map((m) => <p key={m.out}><button type="button" className="link" onClick={() => onPlayer(m.out)}>{P[m.out].name}</button> → <button type="button" className="link in" onClick={() => onPlayer(m.in)}>{P[m.in].name}</button></p>) : <p>{w.free < 5 ? 'Save your transfer' : 'No move needed'}</p>}
                  <p className="muted small">Captain {P[w.captain].name} against {fixtureText(P[w.captain].fixtures[advice.gameweeks.findIndex((g) => g.gw === w.gw)])}</p>
                  {chip && <p className="week-chip">{chip.label}{CHIP_CLASH.has(chip.name) && w.moves.length ? ', instead of these moves' : ''}</p>}
                  <dl><div><dt>Free transfers</dt><dd>{w.free}</dd></div>{w.hit > 0 && <div><dt>Hit</dt><dd>−{w.hit}</dd></div>}<div><dt>Bank after</dt><dd>{money(w.bank)}</dd></div><div><dt>Projected</dt><dd>{w.points.toFixed(1)}</dd></div></dl>
                </li>
              );
            })}
          </ol>
          <p className="footnote">Uses today&apos;s prices and injury news. Only the first week is a decision; the rest will change as games are played.</p>
        </section>
      )}

      <section className="glass card-pad">
        <h3>If you only moved this week</h3>
        <div className="fpl-scroll"><table className="fpl-table"><thead><tr><th>Moves</th><th className="n">Hit</th><th className="n">GW{gw} gain</th><th className="n">{advice.gameweeks.length}-week gain</th><th className="n">After hit</th><th className="n">Free next week</th></tr></thead>
          <tbody>
            {[...advice.options, ...advice.alternatives].map((o, i) => (
              <tr key={i} className={o.recommended ? 'hl' : ''}><td>{o.moves.length ? o.moves.map((m) => <div key={m.out}>{P[m.out].name} → {P[m.in].name}</div>) : 'No transfer'}{o.recommended && <small className="rec">Your plan this week</small>}</td>
                <td className="n">{o.hit ? `−${o.hit}` : '0'}</td><td className="n">{signed(o.gain_next)}</td><td className="n">{signed(o.gain)}</td><td className="n total">{signed(o.net)}</td><td className="n">{o.free_next}</td></tr>
            ))}
          </tbody></table></div>
        <p className="footnote">These gains don&apos;t include moves in later weeks, so saving can still be the best plan. A saved free transfer is valued at {advice.rules.free_value} points. A hit must beat its 4-point cost by at least {advice.rules.hit_margin} more. Later gameweeks count slightly less.</p>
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
    </>
  );
}
