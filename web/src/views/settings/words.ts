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
  loading: "Reading the models",
  none: "No models found",
  retry: "Try again",
  trying: "Trying it out",
  pick: "Choose the model",
  settings: "All settings",
  autoOn: "Auto picks the model from your next message",
  picked: (name: string) => `${name} answers from your next message`,
  autoOff: (name: string) => `Auto is off. ${name} answers from your next message`,
  leveled: (level: string) => `${level} from your next message`,
};
