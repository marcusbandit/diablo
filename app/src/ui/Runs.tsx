import { Text } from "react-native";

import type { Run } from "../furigana";
import { learnedInk } from "../tokens";

/** Stretches of a text, each in the ink of its learned colour and the rest in the text's own. */
export const Runs = ({ runs }: { runs: Run[] }) =>
  runs.map((r, i) =>
    r.colour ? (
      <Text key={i} style={{ color: learnedInk[r.colour] }}>
        {r.text}
      </Text>
    ) : (
      r.text
    ),
  );
