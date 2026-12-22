"""Files in the web app's composer: the paperclip, pasting and dropping (web/src/views/attach). The
hub's file store stays, the phone app and Telegram use it too."""

from ...part import Part

PART = Part(
    id="attachments",
    title="Files in the web app",
    order=340,
    doc="docs/api.md",
)
