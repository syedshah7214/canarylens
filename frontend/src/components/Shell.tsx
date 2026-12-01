import { Menu, RefreshCw, Search, Wifi, WifiOff, X } from "lucide-react";
import { useState, type ReactNode } from "react";
import { ALL_NAV } from "../lib/nav";
import { useRoute } from "../lib/router";
import { useStatus } from "../lib/status";
import { Monogram, Wordmark } from "./Brand";

function Links({ onPick }: { onPick?: () => void }) {
  const { path } = useRoute();
  return (
    <>
      {ALL_NAV.map((it) => {
        const active = it.path === path || (it.path === "/simulate" && path === "/run");
        const Icon = it.icon;
        return (
          <a key={it.path} href={`#${it.path}`} onClick={onPick} className={`tnav__link ${active ? "tnav__link--active" : ""}`} aria-current={active ? "page" : undefined}>
            <Icon size={15} aria-hidden="true" />{it.label}
          </a>
        );
      })}
    </>
  );
}

export function Shell({ children, onSearch }: { children: ReactNode; onSearch: () => void }) {
  const [open, setOpen] = useState(false);
  const { connectivity, version, bump, check } = useStatus();
  return (
    <div className="tshell">
      <a className="skip" href="#main">Skip to content</a>
      <header className="tnav">
        <a href="#/" className="tnav__logo" aria-label="CanaryLens — Overview"><Monogram size={32} /><Wordmark /></a>
        <nav className="tnav__links" aria-label="Main navigation"><Links /></nav>
        <div className="tnav__right">
          <button className="searchbox" onClick={onSearch} aria-label="Search and commands (Ctrl+K)">
            <Search size={14} aria-hidden="true" /><span>Search…</span><kbd>Ctrl K</kbd>
          </button>
          <span className={`conn conn--${connectivity}`} title={version ? `API v${version}` : "API status"}>
            {connectivity === "offline" ? <WifiOff size={14} /> : <Wifi size={14} />}<span className="conn__label">API {connectivity}</span>
          </span>
          <button className="btn btn--ghost" onClick={() => { check(); bump(); }} aria-label="Refresh data"><RefreshCw size={14} /><span className="btn__label">Refresh</span></button>
          <button className="icon-btn icon-btn--lg tnav__burger" onClick={() => setOpen((o) => !o)} aria-label={open ? "Close menu" : "Open menu"} aria-expanded={open}>{open ? <X size={20} /> : <Menu size={20} />}</button>
        </div>
      </header>
      <nav className="mobilenav" hidden={!open} aria-label="Mobile navigation"><Links onPick={() => setOpen(false)} /></nav>
      <main id="main" className="tmain" tabIndex={-1}>{children}</main>
      <footer className="tfoot">
        <span><b>CanaryLens</b> · statistical canary analysis for progressive delivery</span>
        <span>FastAPI · React · Mann-Whitney U · Argo Rollouts</span>
      </footer>
    </div>
  );
}
