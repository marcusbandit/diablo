import Svg, { Circle, G, Path } from "react-native-svg";

import { GLYPHS, HEAD, type Pose, STROKE } from "../poses";

/** A round badge in the exercise's group colour with its figure drawn on it, bundled vectors only. */
export function ExerciseIcon({ pose, fill, size = 56, ink = "#ffffff" }: { pose: Pose; fill: string; size?: number; ink?: string }) {
  const g = GLYPHS[pose];
  const scale = (size / 24) * 0.72;
  const off = size / 2 - 12 * scale;
  return (
    <Svg width={size} height={size} viewBox={`0 0 ${size} ${size}`} accessibilityElementsHidden importantForAccessibility="no-hide-descendants">
      <Circle cx={size / 2} cy={size / 2} r={size / 2} fill={fill} />
      <G transform={`translate(${off} ${off}) scale(${scale})`} fill="none" strokeLinecap="round" strokeLinejoin="round">
        {(g.props ?? []).map((d) => (
          <Path key={`p${d}`} d={d} stroke={ink} strokeOpacity={0.45} strokeWidth={STROKE * 0.8} />
        ))}
        {g.body.map((d) => (
          <Path key={`b${d}`} d={d} stroke={ink} strokeWidth={STROKE} />
        ))}
        {(g.heavy ?? []).map((d) => (
          <Path key={`h${d}`} d={d} stroke={ink} strokeWidth={STROKE * 1.9} />
        ))}
        {g.head ? <Circle cx={g.head[0]} cy={g.head[1]} r={HEAD} fill={ink} /> : null}
      </G>
    </Svg>
  );
}
