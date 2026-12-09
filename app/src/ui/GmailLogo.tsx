import Svg, { Path } from "react-native-svg";

/** The Gmail mark, drawn as vectors so it needs no network and stays sharp at any size. Four to three, so the width follows the height. */
export function GmailLogo({ height }: { height: number }) {
  return (
    <Svg width={(height * 4) / 3} height={height} viewBox="52 42 88 66" accessibilityElementsHidden importantForAccessibility="no">
      <Path fill="#4285f4" d="M58 108h14V74L52 59v43c0 3.32 2.69 6 6 6" />
      <Path fill="#34a853" d="M120 108h14c3.32 0 6-2.69 6-6V59l-20 15" />
      <Path fill="#fbbc04" d="M120 48v26l20-15v-8c0-7.42-8.47-11.65-14.4-7.2" />
      <Path fill="#ea4335" d="M72 74V48l24 18 24-18v26L96 92" />
      <Path fill="#c5221f" d="M52 51v8l20 15V48l-5.6-4.2c-5.94-4.45-14.4-.22-14.4 7.2" />
    </Svg>
  );
}
