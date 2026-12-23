import { NextResponse } from 'next/server';
import { backendFetch } from '../../_backend';

export const dynamic = 'force-dynamic';
export const maxDuration = 60;

const READABLE = /^(overview|accuracy|player\/\d+)$/;

async function relay(path: string, init: RequestInit, cache?: string) {
  try {
    const res = await backendFetch(`/api/fpl/${path}`, init);
    const payload = await res.json().catch(() => null);
    if (!res.ok || !payload) {
      // Validation errors arrive as a list; everything else is a readable sentence.
      const detail = typeof payload?.detail === 'string' ? payload.detail : res.status === 422 ? 'Some of those values are not valid.' : 'FPL data is unavailable right now.';
      const status = res.ok || res.status >= 500 ? 503 : res.status;
      return NextResponse.json({ error: detail, retry: status === 503 }, { status });
    }
    return NextResponse.json(payload, cache ? { headers: { 'Cache-Control': cache } } : undefined);
  } catch {
    return NextResponse.json({ error: 'The prediction server is still working. Trying again usually helps.', retry: true }, { status: 503 });
  }
}

export async function GET(_: Request, { params }: { params: { path: string[] } }) {
  const path = params.path.join('/');
  if (!READABLE.test(path)) return NextResponse.json({ error: 'Not found' }, { status: 404 });
  return relay(path, {}, 's-maxage=300, stale-while-revalidate=900');
}

export async function POST(request: Request, { params }: { params: { path: string[] } }) {
  const path = params.path.join('/');
  if (path !== 'advice' && path !== 'squad') return NextResponse.json({ error: 'Not found' }, { status: 404 });
  const body = await request.json().catch(() => null);
  if (!body) return NextResponse.json({ error: 'Invalid request' }, { status: 400 });
  return relay(path, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) });
}
