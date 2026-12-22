/** The picture on the setup page: a fox in the snow, drawn here so nothing has to be made for it. `small` is the changed one. */
export function Fox({ small = false }: { small?: boolean }) {
  return (
    <svg className="pic-fox" viewBox="0 0 320 150" role="presentation">
      <rect width="320" height="150" fill="#b9d3e6" />
      <circle cx="262" cy="34" r="15" fill="#fff4d6" />
      <path d="M0 78l46-34 38 26 52-40 58 44 44-24 82 40v60H0z" fill="#94b4cc" />
      <path d="M36 98V66l-13 14 10-2-14 16zM36 98V66l13 14-10-2 14 16zM286 104V74l-12 13 9-2-13 15zM286 104V74l12 13-9-2 13 15z" fill="#3f6b62" />
      <path d="M0 100c60-16 120-6 170 0s110 4 150-6v56H0z" fill="#f4f8fb" />
      <g transform={small ? "translate(190 92) scale(.42)" : "translate(118 40)"}>
        <path d="M70 62c22-2 40 8 34 26-14 8-34 2-42-8z" fill="#d9692c" />
        <path d="M98 74c6 4 8 9 6 14-6 3-12 3-17 2z" fill="#fff" />
        <path d="M22 44c22-6 52 2 58 24 3 12 0 20-4 22H26c-6-12-8-32-4-46z" fill="#e0762f" />
        <path d="M30 56c10 6 14 22 10 34H27c-4-10-4-24 3-34z" fill="#fff" />
        <path d="M6 10l12 14h20L50 10l3 28-25 24L3 38z" fill="#e0762f" />
        <path d="M3 38l14 0 11 13 11-13 14 0-25 24z" fill="#fff" />
        <circle cx="18" cy="34" r="2.6" fill="#22282c" />
        <circle cx="38" cy="34" r="2.6" fill="#22282c" />
        <circle cx="28" cy="58" r="3.4" fill="#22282c" />
        <path d="M30 88h8v4h-8zM62 88h9v4h-9z" fill="#5a2f1a" />
      </g>
      <g fill="#fff">
        <circle cx="60" cy="24" r="2.4" />
        <circle cx="104" cy="48" r="2" />
        <circle cx="212" cy="22" r="2.4" />
        <circle cx="236" cy="70" r="2" />
        <circle cx="22" cy="46" r="2" />
        <circle cx="150" cy="16" r="2" />
      </g>
    </svg>
  );
}
