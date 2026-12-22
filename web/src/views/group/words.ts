/** The words of the group room. */
export const WORDS = {
  title: "Group room",
  loading: "Loading the group room",
  empty: "Ask them all at once",
  tries: ["Everyone, what should I do with a free Sunday?", "Diablo, ask @Milim what we have for dinner", "What is left for today?"],
  placeholder: "Message the room",
  you: "You",
  members: "Assistants",
  write_to: "Write to {name}",
  add: "Add an assistant",
  name: "Name",
  brief: "Good at",
  brief_like: "Travel plans, trains and what to pack",
  save: "Add",
  back: "Bring back {name}",
  remove: "Remove {name}",
  close: "Close",
  clear: "Clear the room",
  keep: "Keep",
  start: "The start of the room",
};

export const filled = (text: string, name: string) => text.replace("{name}", () => name);
