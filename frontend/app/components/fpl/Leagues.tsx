'use client';

import type { Advice } from '../../lib/fpl';
import type { Saved, TeamState } from './useTeam';

export default function Leagues({ team, advice }: { team: TeamState; advice: Advice }) {
  const { saved } = team;
  const t = advice.team;
  const lg = advice.league;
  return (
      <section className="glass card-pad">
        <div className="sub-head league-head"><h3>Your mini-leagues</h3>
          <div className="row">
            <label>League<select value={saved?.league ?? ''} disabled={team.busy} onChange={(e) => team.change({ league: e.target.value ? Number(e.target.value) : null })}><option value="">Off: best overall rank</option>{t.leagues.map((l) => <option key={l.id} value={l.id}>{l.name}</option>)}</select></label>
            {saved?.league && <label>Approach<select value={saved?.stance} disabled={team.busy} onChange={(e) => team.change({ stance: e.target.value as Saved['stance'] })}><option value="auto">Automatic</option><option value="chase">Chase: be different</option><option value="protect">Protect: match rivals</option></select></label>}
          </div>
        </div>
        {!lg && <p className="muted">{t.leagues.length ? 'Pick a league to compare squads with the managers around you and tilt your plan.' : 'You aren’t in any private leagues yet.'}</p>}
        {lg && (
          <>
            <p>You&apos;re {lg.rank === 1 ? 'leading' : `ranked ${lg.rank.toLocaleString()} in`} {lg.name}. Your plan is <b>{lg.stance === 'chase' ? 'favouring players your rivals don’t own' : 'favouring players your rivals own'}</b>, by up to 10%.</p>
            <div className="fpl-scroll"><table className="fpl-table"><thead><tr><th>Rival</th><th className="n">Gap to you</th><th className="n">Players shared</th><th>Last captain</th><th>Best players you don&apos;t own</th></tr></thead>
              <tbody>{lg.rivals.map((r) => <tr key={r.entry}><td><b>{r.rank}. {r.team}</b><small>{r.manager}</small></td><td className="n">{r.gap > 0 ? '+' : r.gap < 0 ? '−' : ''}{Math.abs(r.gap)}</td><td className="n">{r.shared} of 15</td><td>{r.captain}</td><td>{r.threats.join(', ')}</td></tr>)}</tbody></table></div>
            <p className="footnote">Rival squads are from the last deadline.</p>
          </>
        )}
      </section>
  );
}
