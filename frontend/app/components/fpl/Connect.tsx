'use client';

import { FormEvent, ReactNode, useState } from 'react';
import type { Advice } from '../../lib/fpl';
import type { TeamState } from './useTeam';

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

/** Shows the connect form, loading and error states; renders children once advice is ready. */
export default function TeamGate({ team, children }: { team: TeamState; children: (a: Advice) => ReactNode }) {
  const { saved, ready, advice, busy, error } = team;
  if (!ready) return null;
  if (!saved) return <Connect onSave={team.connect} />;
  if (!advice) {
    return (
      <div className="fpl-stack">
        {error ? <div className="glass card-pad" role="alert"><p>{error}</p><div className="row"><button type="button" className="cta" onClick={team.retry}>Try again</button><button type="button" className="ghost" onClick={team.forget}>Use a different team</button></div></div>
          : <div className="glass card-pad tr-loading"><span className="spinner" /> Loading your team and planning the next five gameweeks. This can take a minute or two when the server has been asleep.</div>}
        {error && saved.made.length > 0 && <div className="glass card-pad"><p>If the transfers you entered are the problem, you can clear them and start again.</p><div className="row"><button type="button" className="ghost" onClick={() => team.change({ made: [], bank: '', free: '' })}>Clear entered transfers</button></div></div>}
      </div>
    );
  }
  return (
    <div className={`fpl-stack ${busy ? 'busy' : ''}`} aria-busy={busy}>
      {error && <div className="glass card-pad err" role="alert">{error} What you see below is from before that change.</div>}
      {busy && <p className="tr-loading" role="status"><span className="spinner" /> Updating your plan, captain, bench and chips for these changes. This can take up to 30 seconds.</p>}
      {children(advice)}
    </div>
  );
}
