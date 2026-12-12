/** Three ascending bars + CelerisBridge wordmark; accent matches shell purple. */
export function BrandMark({ compact = false }) {
  return (
    <div className={`brand-mark${compact ? " brand-mark--compact" : ""}`}>
      <svg
        className="brand-mark__icon"
        viewBox="0 0 28 28"
        width={compact ? 22 : 28}
        height={compact ? 22 : 28}
        aria-hidden="true"
      >
        <g transform="skewX(-8)">
          <rect x="4" y="14" width="5" height="10" rx="2.5" fill="currentColor" />
          <rect x="11" y="9" width="5" height="15" rx="2.5" fill="currentColor" />
          <rect x="18" y="4" width="5" height="20" rx="2.5" fill="currentColor" />
        </g>
      </svg>
      <span className="brand-mark__text">CelerisBridge</span>
    </div>
  );
}
