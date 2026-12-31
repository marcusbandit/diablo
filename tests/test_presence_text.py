"""Every text on the desktop that shows more than a fixed word says how it is drawn, and all but a named few are plain."""

import re
import unittest
from pathlib import Path

PRESENCE = Path(__file__).resolve().parent.parent / "presence"
OPENS = re.compile(r"\b(?:Text|TextEdit) \{")
BLOCK = re.compile(r"^( *)(?:[\w ]+: )?(?:Text|TextEdit) \{$")
FIXED = re.compile(r'"(?:[^"\\]|\\.)*"$')
PLAIN = {"Text.PlainText", "TextEdit.PlainText"}
STYLED = {
    ("CodeBlock.qml", "Text.RichText"): 2,
    ("History.qml", "Text.StyledText"): 2,
    ("History.qml", "line.sought ? TextEdit.RichText : line.mine ? TextEdit.PlainText : TextEdit.MarkdownText"): 1,
    ("Ruby.qml", "Text.StyledText"): 1,
}


def texts(source):
    """(line number, text, textFormat) of each Text and TextEdit in some QML, None for one it does not set."""
    lines, found = source.splitlines(), []
    for at, line in enumerate(lines):
        if not OPENS.search(line):
            continue
        own = {}
        if block := BLOCK.match(line):
            for later in lines[at + 1:]:
                if later.startswith(block[1] + "}"):
                    break
                if pair := re.match(block[1] + r" {4}(text|textFormat): (.*)$", later):
                    own[pair[1]] = pair[2]
        found.append((at + 1, own.get("text"), own.get("textFormat")))
    return found


def undeclared(source):
    return [at for at, text, how in texts(source) if how is None and not (text and FIXED.match(text))]


class PresenceTextCase(unittest.TestCase):
    def test_a_text_is_read_with_its_format(self):
        self.assertEqual(undeclared('Text {\n    text: "Search"\n}'), [])
        self.assertEqual(undeclared("Text {\n    text: card.title\n}"), [1])
        self.assertEqual(undeclared('Text {\n    text: "To " + card.title\n}'), [1])
        self.assertEqual(undeclared("Text {\n    textFormat: Text.PlainText\n    text: card.title\n}"), [])
        self.assertEqual(undeclared("Item {\n    TextEdit {\n        text: a\n        Item {\n            textFormat: b\n        }\n    }\n}"), [2])
        self.assertEqual(undeclared("component Line: Text {\n    color: red\n}"), [1])
        self.assertEqual(undeclared("Text { text: card.title }"), [1])

    def test_every_text_that_shows_data_declares_its_format(self):
        for path in sorted(PRESENCE.rglob("*.qml")):
            with self.subTest(path.name):
                self.assertEqual(undeclared(path.read_text(encoding="utf-8")), [])

    def test_only_the_named_texts_are_styled(self):
        styled = {}
        for path in sorted(PRESENCE.rglob("*.qml")):
            for _, _, how in texts(path.read_text(encoding="utf-8")):
                if how and how not in PLAIN:
                    styled[path.name, how] = styled.get((path.name, how), 0) + 1
        self.assertEqual(styled, STYLED)


if __name__ == "__main__":
    unittest.main()
