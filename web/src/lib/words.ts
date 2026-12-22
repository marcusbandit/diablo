/** The words of the palette, search and what else is found and kept here. */
export const WORDS = {
  palette: {
    open: "Jump to",
    placeholder: "Find rooms, pages, actions, messages",
    group_rooms: "Rooms",
    group_pages: "Pages",
    group_actions: "Actions",
    group_messages: "Messages",
    search_all: "Search all messages for {q}",
    act_theme_light: "Switch to light mode",
    act_theme_dark: "Switch to dark mode",
    act_sidebar: "Toggle sidebar",
    act_shortcuts: "Show keyboard shortcuts",
    act_stop: "Stop reply",
    act_intro: "Open introduction",
  },
  shortcuts: {
    title: "Keyboard shortcuts",
    palette: "Jump to",
    list: "Show keyboard shortcuts",
    find: "Find in conversation",
    send: "Send message",
    newline: "Add new line",
    close: "Close",
    group_everywhere: "Everywhere",
    group_writing: "While writing",
  },
  search: {
    title: "Search",
    placeholder: "Search all messages",
    start: "Type to search all messages",
    none: "No messages matched",
    searching: "Searching",
    older: "Load older matches",
    everyone: "Everyone",
    any_channel: "All channels",
    channel_voice: "Voice",
    channel_telegram: "Telegram",
    channel_web: "Web",
    channel_phone: "Phone",
    channel_fleet: "App",
    channel_schedule: "Scheduled",
    open_in: "Open in {room}",
  },
};

/** Puts values into the {places} of a line. */
export function fill(line: string, values: Record<string, string | number>): string {
  return line.replace(/\{(\w+)\}/g, (whole, name) => (name in values ? String(values[name]) : whole));
}
