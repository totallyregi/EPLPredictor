'use client';

import { useMemo, useState } from 'react';
import type { FplFixture, Overview } from '../../lib/fpl';

type Mode = 'attack' | 'defence';

export default function FixtureOutlook({ data }: { data: Overview }) {
  const [mode, setMode] = useState<Mode>('attack');
  const [span, setSpan] = useState(5);
  const max = data.clubs[0]?.games.length ?? 0;
  const n = Math.min(span, max);
  const val = (f: FplFixture) => (mode === 'attack' ? f.goals_for : f.clean_sheet);
  const rows = useMemo(() => data.clubs.map((c) => ({ ...c, total: c.games.slice(0, n).flat().reduce((s, f) => s + (mode === 'attack' ? f.goals_for : f.clean_sheet), 0) })).sort((a, b) => b.total - a.total), [data, mode, n]);
  const all = data.clubs.flatMap((c) => c.games.flat()).map(val);
  const lo = Math.min(...all), hi = Math.max(...all);
  const show = (f: FplFixture) => (mode === 'attack' ? f.goals_for.toFixed(1) : `${Math.round(f.clean_sheet * 100)}%`);
  return (
    <section className="glass card-pad">
      <div className="sub-head league-head">
        <div><h3>Whose fixtures are best?</h3><p className="muted">{mode === 'attack' ? 'Goals each club is expected to score. Target their midfielders and forwards.' : 'Chance each club keeps a clean sheet. Target their goalkeepers and defenders.'}</p></div>
        <div className="row"><label>Show<select value={mode} onChange={(e) => setMode(e.target.value as Mode)}><option value="attack">Expected goals</option><option value="defence">Clean sheet chance</option></select></label>
          <label>Gameweeks<select value={span} onChange={(e) => setSpan(Number(e.target.value))}>{[3, 5, 8].filter((k) => k <= max || k === 3).map((k) => <option key={k} value={k}>Next {k}</option>)}</select></label></div>
      </div>
      <div className="fpl-scroll"><table className="fpl-table ticker"><thead><tr><th>Club</th>{Array.from({ length: n }, (_, g) => <th key={g} className="n">GW{data.clubs[0].first_gw + g}</th>)}<th className="n">{mode === 'attack' ? 'Goals' : 'Clean sheets'}</th></tr></thead>
        <tbody>{rows.map((c) => <tr key={c.team}><td><b>{c.name}</b></td>{c.games.slice(0, n).map((g, i) => <td key={i} className="n cell">{g.length ? g.map((f, k) => <div key={k}><span style={{ background: `rgba(91,140,255,${0.05 + 0.6 * ((val(f) - lo) / (hi - lo || 1))})` }}>{show(f)}</span><small>{f.opp} ({f.home ? 'H' : 'A'})</small></div>) : <span className="muted">No game</span>}</td>)}<td className="n total">{c.total.toFixed(1)}</td></tr>)}</tbody></table></div>
      <p className="footnote">Brighter is better. These come from the same model as the match predictions. A gameweek with two games shows both, and counts double.</p>
    </section>
  );
}
