/** The words of a conversation he has with somebody else, a call or a meeting. */
export const WORDS = {
  with: { call: "On the phone with {name}", meeting: "In {name}" } as Record<string, string>,
  rings: { call: "Calling {name}", meeting: "Joining {name}" } as Record<string, string>,
  you: "Your words",
  they: "Someone",
  he: "Diablo",
  say: "Say this",
  say_field: "A line for Diablo to say",
  hang_up: { call: "Hang up", meeting: "Leave" } as Record<string, string>,
  open: "Follow",
  forget: "Delete the words",
  forgotten: "The words are deleted",
  no_words: "No words kept",
  loading: "Loading",
  less: "Lower",
  more: "Raise",
};
