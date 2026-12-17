import "./courier.css";

export function Courier({ working = false }: { working?: boolean }) {
  return (
    <svg
      aria-hidden="true"
      className={`courier${working ? " flying" : ""}`}
      viewBox="0 0 22 22"
      shapeRendering="crispEdges"
    >
      <g className="bird" fill="#222939">
        <path d="M7 18h3v1h1v2H7zm6 0h3v1h1v2h-4z" />
        <path fill="#ffa64a" d="M8 19h2v1H8zm6 0h2v1h-2z" />
        <path d="M7 9h9v2h1v2h1v4h-2v2H6v-1H4v-2H2v-1H1v-2h5v-2h1z" />
        <path
          fill="#b9c9de"
          d="M8 10h7v2h1v2h1v2h-2v2H7v-1H5v-2H3v-1h4v-2h1z"
        />
        <path fill="#f8fbff" d="M11 11h5v2h1v3h-2v2h-5v-4h1z" />
        <path fill="#5483cc" d="M8 10h4v1h3v2h-4v-1H8z" />
        <path fill="#7bc9ca" d="M8 10h4v1H8z" />
        <g className="bird-head">
          <path d="M7 5h11v2h2v1h1v2h-4v1h-2v1h-4v-1H8v-1H7z" />
          <path fill="#f8fbff" d="M8 6h9v3h-1v1h-2v1h-3v-1H8z" />
          <path fill="#b9c9de" d="M8 6h3v3h1v1H8z" />
          <path fill="#ffa64a" d="M18 8h2v1h-2z" />
          <path fill="#ffb394" d="M12 9h2v1h-2z" />
          <g className="bird-eye">
            <path d="M14 6h2v3h-2z" />
            <path fill="white" d="M14 6h1v1h-1z" />
          </g>
          <path d="M5 3h3V2h2V1h6v1h2v1h1v2h-1v1h-2V5H7v1H6V5H5zM7 5h13v1H7z" />
          <path fill="#4776ee" d="M7 4h2V3h2V2h4v1h2v1h-1v1H7z" />
          <path fill="#97caff" d="M9 3h3v1H9z" />
          <path fill="#ffcf60" d="M14 3h2v2h-2z" />
        </g>
        <path fill="#bd6329" d="M8 11h2v1h1v1h1v2h-2v-2H8z" />
        <path d="M9 13h8v6H9z" />
        <path fill="#fff6de" d="M10 14h6v4h-6z" />
        <path fill="#e7893d" d="M10 14h2v1h-2zm2 1h2v1h-2zm2-1h2v1h-2z" />
        <g className="bird-wing">
          <path d="M5 12h5v4H8v1H4v-1H3v-2h2z" />
          <path fill="#839bbc" d="M6 13h3v2H7v1H4v-1h2z" />
          <path fill="#c6d6ed" d="M6 13h2v1H6z" />
        </g>
        <g className="wing-up">
          <path d="M3 7h2v1h2v2h2v2h1v4H7v-1H5v-2H4v-2H3z" />
          <path fill="#839bbc" d="M4 9h2v2h2v2h1v2H8v-1H6v-2H5v-2H4z" />
          <path fill="#c6d6ed" d="M4 9h2v1H4z" />
        </g>
      </g>
    </svg>
  );
}

export function Pixels() {
  return (
    <span className="pixel-wave" aria-hidden="true">
      <i />
      <i />
      <i />
      <i />
      <i />
    </span>
  );
}

export function Collecting({ label }: { label: string }) {
  return (
    <div className="collecting" role="status">
      <Courier working />
      {label}
      <Pixels />
    </div>
  );
}
