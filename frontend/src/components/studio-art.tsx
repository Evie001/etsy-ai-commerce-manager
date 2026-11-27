/** A quiet studio-desk illustration for the empty state. Inline SVG: ships with the app, works offline and follows the theme. */
export function StudioIllustration({ className }: { className?: string }) {
  return (
    <svg viewBox="0 0 480 320" role="img" aria-label="An empty desk with blank paper, a pencil and a small plant" className={className} preserveAspectRatio="xMidYMid slice">
      <defs>
        <filter id="sheet-shadow" x="-20%" y="-20%" width="140%" height="140%"><feDropShadow dx="0" dy="6" stdDeviation="8" floodColor="#000" floodOpacity="0.16" /></filter>
      </defs>
      {/* desk line */}
      <rect x="0" y="246" width="480" height="74" fill="currentColor" className="text-foreground" opacity="0.05" />
      {/* back sheet, tilted */}
      <g transform="rotate(-7 190 150)" filter="url(#sheet-shadow)">
        <rect x="120" y="58" width="132" height="176" rx="3" fill="var(--paper)" />
        {[0, 1, 2, 3, 4, 5, 6].map((i) => <line key={i} x1="138" x2="234" y1={110 + i * 16} y2={110 + i * 16} stroke="var(--primary)" strokeOpacity="0.25" strokeWidth="2" />)}
        <rect x="138" y="78" width="60" height="10" rx="2" fill="var(--primary)" opacity="0.55" />
      </g>
      {/* front sheet, blank */}
      <g transform="rotate(4 270 160)" filter="url(#sheet-shadow)">
        <rect x="206" y="70" width="140" height="186" rx="3" fill="var(--paper)" />
        <rect x="224" y="92" width="48" height="8" rx="2" fill="currentColor" className="text-foreground" opacity="0.12" />
        <circle cx="276" cy="168" r="22" fill="none" stroke="var(--primary)" strokeOpacity="0.35" strokeWidth="2" strokeDasharray="4 6" />
        <path d="M268 168h16M276 160v16" stroke="var(--primary)" strokeOpacity="0.55" strokeWidth="2.5" strokeLinecap="round" />
      </g>
      {/* pencil */}
      <g transform="rotate(-28 380 210)">
        <rect x="330" y="204" width="96" height="10" rx="2" fill="#e3a446" />
        <rect x="420" y="204" width="10" height="10" fill="#e9b7a8" />
        <path d="M330 204l-14 5 14 5z" fill="#f2d7b0" /><path d="M316 209l-5 0" stroke="#333" strokeWidth="3" />
      </g>
      {/* plant */}
      <g>
        <path d="M84 246h44l-6 -40h-32z" fill="#c9895c" />
        <path d="M106 206c-2-26-22-40-34-44 4 18 14 36 34 44z" fill="var(--primary)" opacity="0.8" />
        <path d="M106 206c4-30 22-46 36-50-2 20-14 40-36 50z" fill="var(--primary)" opacity="0.6" />
        <path d="M106 206c0-22 4-38 8-50" stroke="var(--primary)" strokeWidth="2" fill="none" />
      </g>
    </svg>
  );
}
