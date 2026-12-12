import type { TextStyle } from "react-native";

import { rubySize } from "./rubySize";

export function Ruby({ base, ruby, style }: { base: string; ruby: string; style: TextStyle }) {
  const small = rubySize(style.fontSize ?? 16);
  return (
    <ruby>
      {base}
      <rt style={{ fontSize: small.size, lineHeight: 1, opacity: 0.72 }}>{ruby}</rt>
    </ruby>
  );
}
