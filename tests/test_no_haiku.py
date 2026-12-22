"""Haiku is used nowhere (hub/models.py): not as a default, not from a stored setting, not inside a claude process."""

import json
import re
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from hub import claudeauth, db, models, route, settings, threads
from hub.parts.phone import hooknames
from hub.parts.practice import practice
from hub.parts.mail import mailstore

ROOT = Path(__file__).resolve().parent.parent
CODE = ("*.py", "*.sh", "*.ts", "*.tsx", "*.js", "*.rs", "*.toml", "*.yml", "*.service", "*.qml")
SKIP = {"node_modules", "dist", "build", "target", "tests", "test", "venv", ".venv", ".git", "__pycache__", "android", "ios"}
NAMES = {"hub/models.py", "hub/route.py", "hub/settings.py"}
ID = re.compile(r"claude-(?:[\w.]+-)*haiku|haiku-\d|[\"'|]haiku[\"'|]", re.I)


def files():
    stack = [ROOT]
    while stack:
        for path in stack.pop().iterdir():
            if path.is_dir():
                if path.name not in SKIP and not path.is_symlink():
                    stack.append(path)
            elif any(path.match(kind) for kind in CODE):
                yield path


class TestNoHaiku(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        db.init(str(Path(self.tmp.name) / "diablo.db"))

    def test_no_runtime_file_names_a_haiku_model(self):
        found = []
        for path in files():
            name = str(path.relative_to(ROOT))
            for number, line in enumerate(path.read_text(errors="ignore").splitlines(), 1):
                if ID.search(line) and name not in NAMES:
                    found.append(f"{name}:{number}: {line.strip()[:120]}")
        self.assertEqual(found, [])

    def test_the_guard_sees_the_ways_a_model_is_named(self):
        for line in ('MODEL = "claude-haiku-5-5"', "x = 'haiku'", '"claude-3-5-haiku-latest"', '"anthropic/claude-haiku-5-5|medium"', "haiku-5"):
            self.assertRegex(line, ID)

    def test_the_files_left_out_hold_no_default(self):
        for name in NAMES:
            self.assertNotRegex((ROOT / name).read_text(), r"claude-haiku|haiku-\d")

    def test_every_default_is_another_model(self):
        defaults = [*route.TIER_DEFAULTS.values(), route.SPOKEN_DEFAULT, route.SPOKEN_QUICK_DEFAULT, *mailstore.DEFAULTS.values(),
                    *settings.DEFAULTS.values(), practice.MODEL, hooknames.MODEL, models.OPUS, threads.model()]
        self.assertFalse([value for value in defaults if models.RETIRED in str(value).lower()])

    def test_a_side_call_never_runs_on_it(self):
        for model in (None, "haiku", "claude-haiku-5-5"):
            argv = threads.Quick("x", model=model).argv("claude")
            self.assertEqual(argv[argv.index("--model") + 1], models.OPUS)

    def test_a_claude_process_gets_opus_for_its_own_small_work(self):
        env = claudeauth.env()
        for name in ("ANTHROPIC_DEFAULT_HAIKU_MODEL", "ANTHROPIC_SMALL_FAST_MODEL"):
            self.assertEqual(env[name], models.OPUS)


class TestStored(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        db.init(str(Path(self.tmp.name) / "diablo.db"))

    def test_stored_haiku_is_moved_and_everything_else_stays(self):
        old = {"route.tier.fast": "claude-haiku-5-5|medium", "route.spoken": "claude-haiku-5-5|xhigh", "threads.model": "haiku",
               "mail.model.default": "haiku", "japanese.tutor": "openrouter|anthropic/claude-haiku-4.5:batch|none",
               "rank.duke": "openrouter|~anthropic/claude-haiku-latest"}
        kept = {"route.spoken_quick": "claude-opus-5-6|medium", "route.tier.deep": "claude-fable-5-2|high", "mail.model.priority": "sonnet",
                "mail.hints": "a haiku a day is fine", "note.topic": "haiku", "mail.effort.default": "high"}
        for key, value in {**old, **kept}.items():
            db.set_setting(key, value)
        self.assertEqual(sorted(settings.retire_models()), sorted(old))
        self.assertEqual({key: db.get_setting(key) for key in old}, {
            "route.tier.fast": "claude-opus-5-6|medium", "route.spoken": "claude-opus-5-6|xhigh", "threads.model": "claude-opus-5-6",
            "mail.model.default": "claude-opus-5-6", "japanese.tutor": "openrouter|anthropic/claude-opus-5.6|none",
            "rank.duke": "openrouter|anthropic/claude-opus-5.6"})
        self.assertEqual({key: db.get_setting(key) for key in kept}, kept)
        self.assertEqual(settings.retire_models(), [], "a second start moves nothing")

    def test_a_setting_set_to_haiku_is_stored_and_read_as_opus(self):
        settings.set_setting("route.spoken_quick", "claude-haiku-5-5|medium")
        self.assertEqual(db.get_setting("route.spoken_quick"), "claude-opus-5-6|medium")
        db.set_setting("threads.model", "claude-haiku-5-5")
        self.assertEqual(settings.get("threads.model"), models.OPUS)
        self.assertNotIn("haiku", json.dumps(settings.get_all()).lower())


if __name__ == "__main__":
    unittest.main()
