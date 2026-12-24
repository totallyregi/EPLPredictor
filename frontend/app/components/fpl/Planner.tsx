'use client';

import type { Advice } from '../../lib/fpl';
import { fixtureText, money, signed } from '../../lib/fpl';

export default function Planner({ advice, onPlayer }: { advice: Advice; onPlayer: (id: number) => void }) {
  const P = advice.players;
  const gw = advice.gameweeks[0].gw;
  const rebuild = Boolean(advice.plan?.weeks[0].chip_squad);
  return (
    <>
      {advice.plan && (
        <section className="glass card-pad">
          <h3>Your next {advice.plan.weeks.length} gameweeks: {signed(advice.plan.net)} points against no moves and no chips</h3>
          <ol className="weeks">
            {advice.plan.weeks.map((w) => {
              return (
                <li key={w.gw}>
                  <h4>GW{w.gw}</h4>
                  {w.chip && <p className="week-chip">Play {w.chip}</p>}
                  {w.chip_squad ? <details><summary>See the squad</summary><p className="small">{w.chip_squad.map((id) => P[id].name).join(', ')}</p></details>
                    : w.moves.length ? w.moves.map((m) => <p key={m.out}><button type="button" className="link" onClick={() => onPlayer(m.out)}>{P[m.out].name}</button> → <button type="button" className="link in" onClick={() => onPlayer(m.in)}>{P[m.in].name}</button></p>) : <p>{w.free < 5 && w.free > 0 ? 'Save your transfer' : 'No move needed'}</p>}
                  <p className="muted small">Captain {P[w.captain].name} against {fixtureText(P[w.captain].fixtures[advice.gameweeks.findIndex((g) => g.gw === w.gw)])}</p>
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
        <div className="fpl-scroll"><table className="fpl-table"><thead><tr><th>Moves</th><th className="n">Hit</th><th className="n">GW{gw} gain</th><th className="n">{advice.gameweeks.length}-week gain</th><th className="n">After hit</th><th className="n">Likely to pay off</th><th className="n">Free next week</th></tr></thead>
          <tbody>
            {[...advice.options, ...advice.alternatives].map((o, i) => (
              <tr key={i} className={o.recommended && !rebuild ? 'hl' : ''}><td>{o.moves.length ? o.moves.map((m) => <div key={m.out}>{P[m.out].name} → {P[m.in].name}</div>) : 'No transfer'}{o.recommended && !rebuild && <small className="rec">Your plan this week</small>}</td>
                <td className="n">{o.hit ? `−${o.hit}` : '0'}</td><td className="n">{signed(o.gain_next)}</td><td className="n">{signed(o.gain)}</td><td className="n total">{signed(o.net)}</td><td className="n">{o.transfers && o.confidence ? `${Math.round(o.confidence * 100)}%` : ""}</td><td className="n">{o.free_next}</td></tr>
            ))}
          </tbody></table></div>
        <p className="footnote">Gains are scaled to what similar suggestions delivered in past gameweeks. A move has to earn about {advice.rules.free_value + advice.rules.move_cost} points to beat saving the transfer, and a hit has to clear its 4 points by {advice.rules.hit_margin} more, because hits didn&apos;t pay off on average when we tested past seasons.</p>
      </section>


      <p className="footnote">To change which chips or transfers this plan uses, go to <a href="#team" className="link">My team</a>.</p>
    </>
  );
}
