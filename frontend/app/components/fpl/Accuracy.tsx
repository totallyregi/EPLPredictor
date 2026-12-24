'use client';

import { useCallback, useEffect, useState } from 'react';
import type { Accuracy as Data } from '../../lib/fpl';
import { fplFetch } from '../../lib/fpl';

const NAMES = [['model', 'This model'], ['last5', 'Average of last 5 games'], ['season_avg', 'Season average']] as const;

export default function Accuracy() {
  const [data, setData] = useState<Data | null>(null);
  const [error, setError] = useState('');
  const load = useCallback(() => { setError(''); fplFetch<Data>('accuracy').then(setData).catch((e) => setError(e.message)); }, []);
  useEffect(load, [load]);
  if (error) return <div className="glass card-pad" role="alert">{error} <button type="button" className="ghost" onClick={load}>Try again</button></div>;
  if (!data) return <div className="glass card-pad tr-loading"><span className="spinner" /> Replaying this season…</div>;
  if (!data.weeks.length) return <div className="glass card-pad">There aren&apos;t enough finished gameweeks to measure accuracy yet.</div>;
  return (
    <div className="fpl-stack">
      <div className="glass card-pad">
        <h3>Would it have helped this season?</h3>
        <p className="muted">Each gameweek from GW{data.weeks[0].gw} to GW{data.weeks[data.weeks.length - 1].gw} was re-projected using only earlier results, then compared with what happened. Injury news, match odds and transfer trends weren&apos;t stored week by week, so this test does without them.</p>
        <div className="fpl-scroll"><table className="fpl-table"><thead><tr><th>Method</th><th className="n">Typical miss per player</th><th className="n">Best XI, points per week</th><th className="n">Top captain pick, points</th></tr></thead>
          <tbody>{NAMES.map(([k, l]) => <tr key={k} className={k === 'model' ? 'hl' : ''}><td>{l}</td><td className="n">{data.summary[k].mae.toFixed(2)}</td><td className="n">{data.summary[k].xi_points.toFixed(1)}</td><td className="n">{data.summary[k].captain_points.toFixed(1)}</td></tr>)}</tbody></table></div>
        <p className="footnote">Best XI ignores budget and leaves out the captain bonus. Captain points are before doubling. With {data.weeks.length} gameweeks, luck still plays a big part in the last two columns.</p>
      </div>
      <div className="glass card-pad">
        <h3>Do its suggestions pay off?</h3>
        <p className="muted">We replayed 228 squads over 2025/26 and 2026/27, followed the suggestions, and counted the points.</p>
        <div className="fpl-scroll"><table className="fpl-table"><thead><tr><th>Decision</th><th className="n">Raw projection</th><th className="n">Really gained</th><th className="n">Paid off</th></tr></thead>
          <tbody><tr><td>One transfer, over 5 gameweeks</td><td className="n">+5.6</td><td className="n total">+5.8</td><td className="n">66%</td></tr><tr><td>Two transfers, over 5 gameweeks</td><td className="n">+10.8</td><td className="n total">+7.9</td><td className="n">67%</td></tr><tr><td>Free Hit, for one gameweek</td><td className="n">+10.2</td><td className="n total">+6.0</td><td className="n">64%</td></tr></tbody></table></div>
        <p className="footnote">Double moves and Free Hits looked better on paper than they turned out, so the app now scales them down. These were random squads, usually weaker than a real one, so expect smaller gains from a good team.</p>
      </div>
      <div className="glass card-pad">
        <h3>When it says 4 points, is it 4 points?</h3>
        <div className="fpl-scroll"><table className="fpl-table"><thead><tr><th>Projected points</th><th className="n">Average projection</th><th className="n">Average actual</th><th className="n">Player gameweeks</th></tr></thead>
          <tbody>{data.calibration.map((c) => <tr key={c.band}><td>{c.band}</td><td className="n">{c.predicted.toFixed(1)}</td><td className="n total">{c.actual.toFixed(1)}</td><td className="n muted">{c.n.toLocaleString()}</td></tr>)}</tbody></table></div>
        <p className="footnote">Averages are reliable; single games are not. A player projected for 5 points will often score 2 and sometimes 13.</p>
      </div>
    </div>
  );
}
