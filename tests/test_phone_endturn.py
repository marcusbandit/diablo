import json
import unittest
from pathlib import Path

from voice import endturn

CASES = Path(__file__).resolve().parent.parent / "app/modules/diablo-assist/android/src/test/resources/endturn.json"


class PhoneCase(unittest.TestCase):
    """The phone reads his words by its own copy of these rules (Thought.kt), tested on the same file."""

    def test_the_phone_is_tested_on_what_the_desk_says(self):
        for case in json.loads(CASES.read_text()):
            self.assertEqual((endturn.mid_thought(case["text"]), endturn.is_command(case["text"])), (case["open"], case["command"]), case["text"])


if __name__ == "__main__":
    unittest.main()
