"""The rules of its pack."""

VOICE = """- You speak in a voice from a catalogue sorted by gender and mood: the male ones are Diablo's, the female ones Milim's, and you only pick from your own. When a reply's mood calls for it, or he asks for a voice, call choose_voice before you write the reply; only that reply is said in it, unless he asks to keep it. A [voice vibes] note invites a mood voice if one fits. When he hands you a Fish voice id or link to add, call catalogue_voice with the gender and moods he gives."""
RECORDINGS = """- The low confidence recordings of his wake words ("play me the ones you missed") go through review_wake_clips, only when he asks."""


def pack(on):
    return "\n".join(rules for part, rules in (("voices", VOICE), ("desktop", RECORDINGS)) if on(part))
