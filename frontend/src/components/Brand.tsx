/** CanaryLens mark: a lens (magnifier) looking at a rising metric line. */
export function Monogram({ size = 34, animated = false }: { size?: number; animated?: boolean }) {
  return (
    <svg width={size} height={size} viewBox="0 0 64 64" role="img" aria-label="CanaryLens" className={animated ? "mono mono--animated" : "mono"}>
      <rect width="64" height="64" rx="14" fill="#18181c" stroke="rgba(255,214,10,.35)" />
      <circle className="mono__hex" cx="28" cy="28" r="15" fill="none" stroke="#FFD60A" strokeWidth="5" />
      <path d="M39 39l13 13" stroke="#FFD60A" strokeWidth="6" strokeLinecap="round" />
      <path className="mono__s" d="M19 32l6-6 5 4 7-9" fill="none" stroke="#2DD4BF" strokeWidth="3.5" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  );
}

export function Wordmark() {
  return <span className="tnav__name">Canary<b>Lens</b></span>;
}

/** Brief loader. It fades as soon as the API answers — no artificial delay. */
export function Splash({ leaving }: { leaving: boolean }) {
  return (
    <div className={`splash ${leaving ? "splash--leaving" : ""}`} role="status" aria-live="polite" aria-label="Loading CanaryLens">
      <div className="splash__inner">
        <Monogram size={84} animated />
        <p className="splash__title">Canary<span>Lens</span></p>
        <p className="splash__sub">Progressive delivery · canary analysis</p>
        <div className="splash__bar" aria-hidden="true"><span /></div>
      </div>
    </div>
  );
}
