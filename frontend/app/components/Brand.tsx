import Link from 'next/link';

/** Logo plus the switch between the site's two halves. */
export default function Brand({ active }: { active: 'matches' | 'fpl' }) {
  return (
    <div className="brand">
      <Link href="/" className="logo" aria-label="EPL Predictor home">
        <svg viewBox="0 0 32 32" aria-hidden="true"><circle cx="16" cy="16" r="14" fill="none" stroke="currentColor" strokeWidth="2" /><path d="M16 9l6 4.5-2.3 7h-7.4L10 13.5z" fill="currentColor" /></svg>
        <span>EPL<b>Predictor</b></span>
      </Link>
      <nav className="products" aria-label="Predictors">
        <Link href="/" aria-current={active === 'matches' ? 'page' : undefined}>Matches</Link>
        <Link href="/fpl" aria-current={active === 'fpl' ? 'page' : undefined}>FPL</Link>
      </nav>
    </div>
  );
}
