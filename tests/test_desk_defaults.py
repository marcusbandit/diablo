"""What belongs to one owner or one box comes from local.env, not from the desk's code (#882)."""
import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

NAMED = {"DIABLO_OWNER_NAME": "Alex"}
PROMPTS = """
from pool import panel, pool, repl
from voice.config import owner_name
print(panel.SYSTEM.replace("{owner}", owner_name()))
print(pool.build_coordinator_prompt("tea", "msg"))
print(repl.system_prompt("/").split("Lay of the land")[0])
print(pool.RETAKE_TEXT)
print(pool.build_language_prompt("tea"))
"""


def run(code, home, **env):
    pytest.importorskip("httpx")
    base = {"HOME": str(home), "PATH": "/usr/bin:/bin", "PYTHONPATH": str(ROOT), "DIABLO_LOCAL_ENV": str(home / "local.env")}
    done = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, env={**base, **env}, cwd=ROOT, timeout=60)
    assert done.returncode == 0, done.stderr
    return done


def lang_ok(text, *codes):
    return subprocess.run([sys.executable, str(ROOT / "deploy" / "lang_ok.py"), *codes], input=text, text=True,
                          capture_output=True, timeout=30).returncode


def test_the_prompts_name_the_owner_of_this_box(tmp_path):
    out = run(PROMPTS, tmp_path, **NAMED).stdout
    assert "serving Alex as your lord. Your words are spoken aloud" in out
    assert "Reply in the language Alex used." in out
    assert "Alex speaks through his fast tongue" in out
    assert "in the language Alex used, saying what is underway" in out
    assert "serving Alex as your lord.\nYou are his hands-on agent" in out
    assert "{owner}" not in out


def test_without_a_name_git_knows_one_and_the_box_says_what_is_missing(tmp_path):
    code = "from voice.config import owner_name; print(owner_name())"
    bare = run(code, tmp_path)
    assert bare.stdout == "your owner\n"
    assert "DIABLO_OWNER_NAME" in bare.stderr
    (tmp_path / ".gitconfig").write_text("[user]\n\tname = Robin Example\n")
    known = run(code, tmp_path)
    assert known.stdout == "Robin\n"
    assert "DIABLO_OWNER_NAME" in known.stderr
    assert run(code, tmp_path, **NAMED).stderr == ""


def test_the_languages_of_the_pool_are_a_setting(tmp_path):
    out = run(PROMPTS, tmp_path, **NAMED).stdout
    assert "only in English, Japanese or Danish. The request was: " in out
    assert "report only in English, Japanese, or Danish. The task was: tea" in out
    out = run(PROMPTS, tmp_path, DIABLO_LANGUAGES="de, en", **NAMED).stdout
    assert "only in German or English. The request was: " in out


def test_the_language_gate_passes_what_he_speaks():
    russian, kana = "Привет, как твои дела сегодня?", "おはようございます、ご主人様。"
    assert (lang_ok(russian), lang_ok(kana)) == (1, 0)
    assert (lang_ok(russian, "en", "ja", "da"), lang_ok(kana, "en", "ja", "da")) == (1, 0)
    assert (lang_ok(russian, "ru"), lang_ok(kana, "ru")) == (0, 1)


def test_the_desk_scripts_run_from_the_checkout_they_are_in():
    for name in ("stagehand.sh", "tmux-start.sh"):
        assert "Projects/diablo" not in (ROOT / "deploy" / name).read_text()


def test_the_command_finds_the_checkout_with_the_voice_environment(tmp_path):
    (tmp_path / "deploy").mkdir()
    (tmp_path / "hub").symlink_to(ROOT / "hub")
    (tmp_path / "deploy" / "diablo").write_text((ROOT / "deploy" / "diablo").read_text())
    code = (f"import runpy; found = runpy.run_path({str(tmp_path / 'deploy' / 'diablo')!r}, run_name='cli'); "
            "print(found['checkout']())")
    assert run(code, tmp_path).stdout == f"{tmp_path}/Projects/diablo\n"
    (tmp_path / ".venv-voice").mkdir()
    assert run(code, tmp_path).stdout == f"{tmp_path}\n"
    assert run(code, tmp_path, DIABLO_REPO_DIR="~/src/diablo").stdout == f"{tmp_path}/src/diablo\n"


def test_no_prompt_of_the_desk_names_a_person():
    owner = "Mar" + "cus"
    for path in [*(ROOT / "pool").glob("*.py"), *(ROOT / "core" / "src").glob("*.rs")]:
        assert owner not in path.read_text(), path.name
    assert os.environ["DIABLO_OWNER_NAME"] == "Alex"
