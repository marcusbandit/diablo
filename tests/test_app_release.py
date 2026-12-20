"""The app release workflow publishes although a workflow file changed on main while it built (#655).

GitHub refuses the workflow token a tag on a commit whose workflow files differ from main's, and
lets it publish on a tag that exists. The fake gh here keeps that rule.
"""

import os
import re
import subprocess
import textwrap
from pathlib import Path

import pytest

WORKFLOW = Path(__file__).resolve().parent.parent / ".github/workflows/app-release.yml"
TAG = "app-v1.2.3"

FAKE_GH = r"""#!/usr/bin/env bash
cd "$STATE"
refused() { echo "HTTP 403: Resource not accessible by integration" >&2; exit 1; }
case "$1 $2" in
  "api -X") rm "tags/${4##*/}" ;;
  "api repos/o/r/git/refs")
    [ ! -e moved ] || refused
    tag=${4##*/}; [ ! -e "tags/$tag" ] || exit 1
    echo "${6#sha=}" > "tags/$tag" ;;
  "release list")
    [ ! -e down ] || { echo "HTTP 502" >&2; exit 1; }
    ls releases; [[ " $* " == *" --exclude-drafts "* ]] || ls drafts ;;
  "release delete") rm "drafts/$3" ;;
  "release create")
    if [ ! -e "tags/$3" ] || [[ " $* " == *" --target "* ]]; then [ ! -e moved ] || refused; fi
    [ -e "tags/$3" ] && [ ! -e "drafts/$3" ] || exit 1
    touch "releases/$3" ;;
  *) echo "unexpected gh $*" >&2; exit 2 ;;
esac
"""

FAKE_GIT = r"""#!/usr/bin/env bash
case "$1" in
  rev-parse) echo tip ;;
  ls-remote) tag=${!#}; tag=${tag##*/}; [ ! -e "$STATE/tags/$tag" ] || echo "$(cat "$STATE/tags/$tag") refs/tags/$tag" ;;
  fetch) ;;
  show) echo '    versionCode: 11,' ;;
  *) echo "unexpected git $*" >&2; exit 2 ;;
esac
"""

CONFIG = """  version: "1.2.3",
    versionCode: 12,
"""


def steps():
    text = WORKFLOW.read_text().split("    steps:\n", 1)[1]
    found = {}
    for block in re.split(r"^      - ", text, flags=re.M)[1:]:
        name = re.match(r"name: (.+)", block)
        run = re.search(r"^        run: \|\n((?:          .*\n|\n)+)", block + "\n", flags=re.M)
        found[name[1] if name else block.splitlines()[0]] = (block, textwrap.dedent(run[1]) if run else "")
    return found


@pytest.fixture
def github(tmp_path):
    state = tmp_path / "state"
    for name in ("tags", "releases", "drafts"):
        (state / name).mkdir(parents=True)
    tools = tmp_path / "bin"
    tools.mkdir()
    for name, body in {"gh": FAKE_GH, "git": FAKE_GIT, "node": "#!/bin/sh\necho '- A line'\n"}.items():
        (tools / name).write_text(body)
        (tools / name).chmod(0o755)
    (tmp_path / "app").mkdir()
    (tmp_path / "app/app.config.ts").write_text(CONFIG)
    (state / "releases/app-v1.2.2").touch()
    env = {**os.environ, "PATH": f"{tools}:{os.environ['PATH']}", "STATE": str(state), "RUNNER_TEMP": str(tmp_path),
           "GITHUB_REPOSITORY": "o/r", "GITHUB_SHA": "old", "GITHUB_REF": "refs/heads/main",
           "GITHUB_EVENT_NAME": "push", "GITHUB_OUTPUT": str(state / "output"), "VERSION": "1.2.3", "LAST": "1.2.2"}

    def run(step):
        return subprocess.run(["bash", "-e", "-c", steps()[step][1]], env=env, cwd=tmp_path,
                              stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=20)

    run.state = state
    return run


def test_a_workflow_change_during_the_build_does_not_lose_the_release(github):
    assert github("tag the commit").returncode == 0
    (github.state / "moved").touch()
    done = github("publish")
    assert done.returncode == 0, done.stderr
    assert (github.state / "releases" / TAG).exists()
    assert (github.state / "tags" / TAG).read_text() == "tip\n"


def test_the_tag_comes_before_the_build_and_on_mains_tip():
    names = list(steps())
    assert names.index("version check") < names.index("tag the commit") < names.index("build the release APK")
    assert "ref: ${{ github.ref }}" in steps()["uses: actions/checkout@v4"][0]


def test_a_tag_left_by_a_run_that_died_is_moved(github):
    (github.state / "tags" / TAG).write_text("old\n")
    assert github("tag the commit").returncode == 0
    assert (github.state / "tags" / TAG).read_text() == "tip\n"


def test_a_failed_build_takes_its_tag_back_but_never_a_released_one(github):
    assert github("tag the commit").returncode == 0
    assert github("take the tag back").returncode == 0
    assert not (github.state / "tags" / TAG).exists()
    assert github("tag the commit").returncode == 0
    assert github("publish").returncode == 0
    assert github("take the tag back").returncode == 0
    assert (github.state / "tags" / TAG).exists()


def test_cleanup_keeps_the_tag_when_github_does_not_answer(github):
    assert github("tag the commit").returncode == 0
    (github.state / "down").touch()
    assert github("take the tag back").returncode != 0
    assert (github.state / "tags" / TAG).exists()


def test_a_release_published_meanwhile_keeps_its_tag(github):
    (github.state / "tags" / TAG).write_text("old\n")
    (github.state / "releases" / TAG).touch()
    assert github("tag the commit").returncode == 0
    assert (github.state / "tags" / TAG).read_text() == "old\n"


def test_a_bare_tag_and_a_draft_do_not_count_as_released(github):
    (github.state / "tags" / TAG).write_text("old\n")
    (github.state / "drafts" / TAG).touch()
    checked = github("version check")
    assert checked.returncode == 0, checked.stderr + checked.stdout
    output = (github.state / "output").read_text().splitlines()
    assert "last=1.2.2" in output and "build=true" in output and "publish=true" in output
    assert github("tag the commit").returncode == 0
    assert github("publish").returncode == 0
    assert (github.state / "releases" / TAG).exists()


def test_a_released_version_is_not_built_again(github):
    (github.state / "releases" / TAG).touch()
    assert github("version check").returncode == 0
    output = (github.state / "output").read_text().splitlines()
    assert "build=false" in output and "publish=false" in output
