/** Every word on the settings page and in the model menu, except the labels the hub sends with its settings. */
export const LEVELS: Record<string, string> = {
  none: "None",
  minimal: "Minimal",
  low: "Low",
  medium: "Medium",
  high: "High",
  xhigh: "Extra high",
  max: "Max",
};

export const W = {
  auto: "Auto",
  level: "Reasoning level",
  search: "Search models",
  older: "Older models",
  loading: "Loading models",
  none: "No models found",
  retry: "Try again",
  trying: "Testing",
  pick: "Choose model",
  autoOn: "Auto picks the model starting with your next message",
  picked: (name: string) => `Using ${name} starting with your next message`,
  autoOff: (name: string) => `Auto is off. Using ${name} starting with your next message`,
  leveled: (level: string) => `Reasoning set to ${level} starting with your next message`,
};
