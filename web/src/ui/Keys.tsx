import { keyNames } from "../views/palette/shortcuts";

export function Keys({ keys }: { keys: string }) {
  return (
    <span className="keys">
      {keyNames(keys).map((k) => (
        <kbd key={k}>{k}</kbd>
      ))}
    </span>
  );
}
