'use client';

import { useCallback, useEffect, useRef, useState } from 'react';
import type { Advice, ChipName, Line } from '../../lib/fpl';
import { fplFetch } from '../../lib/fpl';

const KEY = 'fpl-team';
const LINE_KEY = 'fpl-lineup';
export interface Made { out: number; in: number; sold?: number; paid?: number }
export interface Saved { id: number; gw: number; made: Made[]; bank: string; free: string; league: number | null; stance: 'auto' | 'chase' | 'protect'; chips?: ChipName[] | null }

/** The connected team, any manual edits, and the advice for it. Shared by every FPL view. */
export function useTeam(gw: number | null) {
  const [saved, setSaved] = useState<Saved | null>(null);
  const [ready, setReady] = useState(false);
  const [advice, setAdvice] = useState<Advice | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const request = useRef(0);
  // Kept apart from `saved`: changing your line-up is instant and doesn't need a new plan.
  const [line, setLineState] = useState<Line | null>(null);

  useEffect(() => {
    if (gw === null) return;
    try {
      const s = JSON.parse(localStorage.getItem(KEY) ?? 'null') as Saved | null;
      // Edits belong to one gameweek; once the deadline passes FPL has the real squad.
      if (s?.id) setSaved(s.gw === gw ? s : { ...s, gw, made: [], bank: '', free: '', chips: null });
      const l = JSON.parse(localStorage.getItem(LINE_KEY) ?? 'null') as { id: number; gw: number; line: Line } | null;
      if (s?.id && l?.id === s.id && l.gw === gw) setLineState(l.line);
    } catch { /* storage blocked or damaged: start fresh */ }
    setReady(true);
  }, [gw]);

  const run = useCallback((s: Saved) => {
    const n = ++request.current;
    setBusy(true);
    setError('');
    fplFetch<Advice>('advice', { entry_id: s.id, made: s.made, bank: s.bank === '' ? null : Number(s.bank), free_transfers: s.free === '' ? null : Number(s.free), league_id: s.league, stance: s.stance, chips: s.chips ?? null })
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
    setLineState(null);
    try { localStorage.removeItem(KEY); localStorage.removeItem(LINE_KEY); } catch { /* nothing stored */ }
    setSaved(null); setAdvice(null); setError(''); setBusy(false);
  };

  const connect = (id: number) => { if (gw !== null) setSaved({ id, gw, made: [], bank: '', free: '', league: null, stance: 'auto' }); };
  /** Record moves made on FPL, carrying any hand-entered bank or free-transfer count forward. */
  const addMoves = (moves: Made[], bankAfter: number) => setSaved((cur) => (cur ? {
    ...cur, made: [...cur.made, ...moves], bank: cur.bank === '' ? '' : Math.max(0, bankAfter).toFixed(1), free: cur.free === '' ? '' : String(Math.max(0, Number(cur.free) - moves.length)),
  } : cur));
  const setLine = (next: Line | null) => {
    setLineState(next);
    try {
      if (next && saved) localStorage.setItem(LINE_KEY, JSON.stringify({ id: saved.id, gw: saved.gw, line: next }));
      else localStorage.removeItem(LINE_KEY);
    } catch { /* still works for this visit */ }
  };
  const retry = useCallback(() => { if (saved) run(saved); }, [saved, run]);
  return { saved, ready, advice, busy, error, change, forget, connect, retry, addMoves, line, setLine };
}
export type TeamState = ReturnType<typeof useTeam>;
