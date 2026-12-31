"""What a gh command line says: the group and the verb gh itself would run, its options with their values, and the
words that are left. hub/risky.py and hub/private.py ask this, so an option may stand anywhere in the line."""

from typing import NamedTuple

STDIN = {"-", "/dev/stdin", "/dev/fd/0", "/proc/self/fd/0"}
# The long options that take a value, and the few that take none under one verb.
LONG = {f"--{name}" for name in """
add add-assignee add-blocked-by add-blocking add-label add-project add-reviewer add-sub-issue add-topic after agent app archive assignee
attach attempt author author-date author-email author-name base blocked-by blocking body body-file branch branch-repo bundle cache category
cert-identity cert-identity-regex cert-oidc-issuer checks closed codespace color comment commenter comments commit committer committer-date
committer-email committer-name count created custom-agent custom-trusted-root data-type date days debug-file default-branch desc description
devcontainer-path digest-alg dir discussion-category display-name duplicate-of env env-file event exclude extension field field-id filename
filter followers fork-name forks format from-file git-protocol gitignore good-first-issues hash hash-algorithm head header
help-wanted-issues homepage host hostname id idle-timeout include-forks input interactions interval involves iteration-id job jq json key
label language license limit location machine match match-head-commit mention mentions merged-at method milestone name notes notes-file
notes-start-tag number number-topics order org output owner page parent pattern pin precompiled predicate-type preview profile project
project-id query raw-field reactions readme reason recover ref remote remote-name remove remove-assignee remove-blocked-by remove-blocking
remove-label remove-project remove-reviewer remove-scopes remove-sub-issue remove-topic repo repo-owner repos resource restore-version
retention-period review review-requested reviewed-by reviewer scope scopes search search-type server-port shell signer-digest signer-repo
signer-workflow single-select-option-id single-select-options size sort source source-digest source-owner source-ref
squash-merge-commit-message stars state status subject subscription tag target target-owner team team-mentions template text timeout title
topic tree tuf-root tuf-url type updated upstream-remote-name url user value version visibility workflow worktree
""".split()}
BARE = {"pr review": {"--comment"}, "repo edit": {"--template"}, "repo fork": {"--remote"}, "alias set": {"--shell"}, "secret set": {"--user"}, "workflow run": {"--json"}}
# The letters that take a value, for what sends something. SHORT is for any other verb.
VALUED = {
    "api": "FHqXpft", "pr create": "aBbFHlmprTt", "pr edit": "BbFmt", "pr comment": "bF", "pr review": "bF", "pr merge": "AbFt", "pr close": "c", "pr reopen": "c",
    "pr lock": "r", "pr revert": "bFt", "issue create": "abFlmpTt", "issue edit": "bFmt", "issue comment": "bF", "issue close": "cr", "issue reopen": "c",
    "issue develop": "bn", "issue lock": "r", "issue artifact": "bF", "discussion create": "bFclt", "discussion edit": "bFct", "discussion comment": "bF",
    "release create": "nFt", "release edit": "nFt", "release upload": "", "gist create": "df", "gist edit": "adfr", "repo create": "dghlrstp", "repo edit": "dh",
    "repo sync": "bs", "repo deploy-key": "t", "label create": "cd", "label edit": "cdn", "label clone": "", "variable set": "beforv", "secret set": "abeforv",
    "workflow run": "Ffr", "run rerun": "j", "project edit": "dqt", "project link": "RT", "agent-task create": "baF",
}
SHORT = "bFtBHmlaTnXqcu"
GROUPS = set("""agent agent-task agent-tasks agents alias api at attestation auth browse cache co codespace completion config copilot cs discussion event ext
extension extensions gist gpg-key help issue label licenses org pr preview project release repo rs ruleset run search secret skill skills ssh-key status
variable version workflow""".split())
EXTENSIONS = {"ext", "extension", "extensions"}
# What only looks, or stays on this box. Anything else sends something.
LOCAL = {"", "alias", "at", "attestation", "auth", "browse", "co", "completion", "config", "gpg-key", "help", "licenses", "search", "secret", "ssh-key", "status",
         "version"}
LOOKS = {"", "checkout", "checks", "clone", "co", "diff", "download", "field-list", "get", "help", "item-list", "list", "ls", "set-default", "status", "verify",
         "verify-asset", "view", "watch"}
# What changes something and carries no words of its own.
QUIET = {"archive", "cancel", "delete", "delete-asset", "disable", "enable", "pin", "ready", "rerun", "unarchive", "unlock", "unpin", "update-branch"}
OFF = {"false", "0", "f"}
FIELDS = ("-f", "-F", "--field", "--raw-field", "--input")


class Line(NamedTuple):
    group: str
    verb: str
    options: tuple
    rest: tuple

    def last(self, *names):
        """The value the last of these options was given, which is the one gh takes, or ""."""
        return next((value for name, value in reversed(self.options) if name in names), "")

    def has(self, *names):
        """Whether one option is on, under any of its names. gh goes by the last."""
        return next((value.lower() not in OFF for name, value in reversed(self.options) if name in names), False)

    @property
    def asks(self):
        """The method `gh api` uses: the one it is given, else POST when it carries fields."""
        return self.last("-X", "--method").upper() or ("POST" if any(name in FIELDS for name, _ in self.options) else "GET")

    @property
    def sends(self):
        """Whether it puts words of his on GitHub."""
        if self.group == "api":
            return self.asks in ("POST", "PUT", "PATCH") or any(name in FIELDS for name, _ in self.options)
        if self.group in EXTENSIONS:
            return self.verb == "exec"
        return self.group not in LOCAL and not (self.group in GROUPS and self.verb in LOOKS | QUIET)

    @property
    def alias(self):
        """What an alias set here would run, as a shell line, or ""."""
        if (self.group, self.verb) != ("alias", "set") or len(self.rest) < 2:
            return ""
        runs = self.rest[1]
        return runs.removeprefix("!") if runs.startswith("!") or self.has("-s", "--shell") else f"gh {runs}"


def read(words):
    """The words after gh. Before the verb gh takes the word after any option for its value, so this does too."""
    words, found, options, at = list(words), [], [], 0
    while at < len(words) and len(found) < 2 and found != ["api"]:
        word = words[at]
        at += 1
        if word == "--":
            break
        if not word.startswith("-"):
            found += [word] if word else []
            continue
        name, eq, value = word.partition("=")
        if word in ("--help", "-h", "--version"):
            options.append((word, ""))
        elif eq:
            options.append((name[:2] if not name.startswith("--") else name, (name[2:] if not name.startswith("--") else "") + value))
        elif not word.startswith("--") and len(word) > 2:
            options.append((word[:2], word[2:]))
        else:
            options.append((word, words[at] if at < len(words) else ""))
            at += 1
    group, verb = (*found, "", "")[:2]
    what = f"{group} {'create' if verb == 'new' else verb}".strip()
    letters, bare = VALUED.get(what, SHORT) + ("" if group == "api" else "R"), BARE.get(what, ())
    rest = []
    while at < len(words):
        word = words[at]
        at += 1
        if word == "--":
            rest += words[at:]
            break
        if not word.startswith("-") or word == "-":
            rest.append(word)
        elif word.startswith("--"):
            name, eq, value = word.partition("=")
            if not eq and name in LONG and name not in bare:
                value = words[at] if at < len(words) else ""
                at += 1
            options.append((name, value))
        else:
            for i, letter in enumerate(word[1:], 2):
                if letter not in letters:
                    given = word[i:].partition("=")[2] if word[i:].startswith("=") else ""
                    options.append((f"-{letter}", given))
                    if given:
                        break
                    continue
                value = word[i:].removeprefix("=")
                if not word[i:]:
                    value = words[at] if at < len(words) else ""
                    at += 1
                options.append((f"-{letter}", value))
                break
    return Line(group, verb, tuple(options), tuple(rest))
