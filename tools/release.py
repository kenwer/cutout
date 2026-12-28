"""Release a version on GitHub, and ask before each step. DEVELOPMENT.md describes how to use it.

It can be stopped at any time. If the commit with the version is already made, the next start goes
on from there.
"""

import argparse
import difflib
import json
import os
import platform
import re
import shlex
import subprocess
import sys
import tempfile
import time
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import Any

from changelog import UNRELEASED, has_version, release_notes, set_version

ROOT = Path(__file__).resolve().parent.parent
# The files that get the version
FILES = ("pyproject.toml", "uv.lock", "CHANGELOG.md")
MAIN = "refs/heads/main"
DMG = "Cutout-macos-arm64.dmg"
VERSION = re.compile(r"(\d+)\.(\d+)\.(\d+)")

# The names of the workflows that have to pass on main
WORKFLOWS = ("Build", "Test")
# In the names of all jobs that need a Mac
MAC = "macOS"
# What GitHub writes at a job that it has canceled because it had no computer for it
NO_RUNNER = "not acquired by Runner"
NOT_STARTED = " (not started)"
# In seconds. GitHub gives up on a Mac after about 15 minutes, but this is not documented.
MAC_LIMIT = 20 * 60
START_LIMIT = 10 * 60
LIMIT = 3 * 60 * 60
INTERVAL = 30
# GitHub sometimes does not answer. This many failures in a row end the script.
ATTEMPTS = 10


class Stop(Exception):
    """The reason why the release does not go on, shown without a traceback."""


class Shell:
    """Runs the commands. In a dry run it only runs those that change nothing."""

    def __init__(self, root: Path, dry_run: bool) -> None:
        self.root = root
        self.dry_run = dry_run
        # uv and poe would point commands in another folder back at this one. Git would otherwise
        # write to its index even for `git status`.
        self.environment = {
            key: value
            for key, value in os.environ.items()
            if key != "VIRTUAL_ENV" and not key.startswith(("POE_", "GIT_"))
        } | {"GIT_OPTIONAL_LOCKS": "0"}

    def read(self, *command: str) -> str:
        """Return the output of a command that changes nothing, neither here nor on GitHub."""
        result = subprocess.run(
            command,
            cwd=self.root,
            env=self.environment,
            capture_output=True,
            text=True,
            encoding="utf-8",
        )
        if result.returncode != 0:
            raise Stop(f"{shlex.join(command)} failed:\n{result.stderr or result.stdout}".rstrip())
        return result.stdout.rstrip()

    def change(
        self,
        *command: str,
        text: str | None = None,
        folder: Path | None = None,
        environment: Mapping[str, str] | None = None,
    ) -> None:
        """Run a command that changes something, with the text as its input. A dry run shows it."""
        print(f"{'Not run' if self.dry_run else 'Running'}: {shlex.join(command)}", flush=True)
        if self.dry_run:
            return
        result = subprocess.run(
            command,
            cwd=folder or self.root,
            env=self.environment | dict(environment or {}),
            input=text,
            text=True,
            encoding="utf-8",
        )
        if result.returncode != 0:
            raise Stop(f"{shlex.join(command)} failed")

    def ask(self, question: str) -> bool:
        """Ask a question. Everything but yes means no."""
        if self.dry_run:
            print(f"A release asks: {question}")
            return True
        try:
            return input(f"{question} [y/N] ").strip().lower() in ("y", "yes")
        except EOFError:
            print()
            return False

    def confirm(self, question: str) -> None:
        """Stop unless the answer is yes."""
        if not self.ask(question):
            raise Stop("Stopped, as you wanted")

    def require(self, condition: bool, problem: str) -> None:
        """Stop because of a problem. A dry run shows it and goes on."""
        if condition:
            return
        if not self.dry_run:
            raise Stop(problem)
        print(f"A release would stop here: {problem}")


def step(title: str) -> None:
    print(f"\n== {title}", flush=True)


def numbers(version: str) -> tuple[int, ...]:
    """Return the parts of a version, to compare it."""
    match = VERSION.fullmatch(version)
    if not match:
        raise Stop(f"{version} is not a version like 1.2.3")
    return tuple(int(part) for part in match.groups())


def project_version(shell: Shell) -> str:
    text = (shell.root / "pyproject.toml").read_text(encoding="utf-8")
    match = re.search(r'^version = "(.*)"$', text, re.MULTILINE)
    if not match:
        raise Stop("pyproject.toml has no version")
    return match[1]


def remote_refs(shell: Shell, *patterns: str) -> dict[str, str]:
    """Return the commits of branches and tags on GitHub, without fetching anything."""
    lines = shell.read("git", "ls-remote", "origin", *patterns).splitlines()
    return {name: commit for commit, name in (line.split("\t") for line in lines)}


def released_versions(shell: Shell) -> list[str]:
    """Return the versions that have a tag on GitHub, the newest one last."""
    names = [name.removeprefix("refs/tags/v") for name in remote_refs(shell, "refs/tags/v*")]
    return sorted((name for name in names if VERSION.fullmatch(name)), key=numbers)


def has_release(shell: Shell, version: str) -> bool:
    command = ["gh", "release", "list", "--limit", "1000", "--json", "tagName"]
    return any(item["tagName"] == f"v{version}" for item in json.loads(shell.read(*command)))


@dataclass(frozen=True)
class Start:
    """What main was when the script started."""

    commit: str
    on_github: str


def contains(shell: Shell, commit: str, older: str) -> bool:
    """Return whether the older commit is part of the history of the other one."""
    try:
        shell.read("git", "merge-base", "--is-ancestor", older, commit)
    except Stop:
        # Also if this repository does not have the commit
        return False
    return True


def check_start(shell: Shell) -> Start:
    """Check that main can be released."""
    step("Check the main checkout")
    shell.read("gh", "auth", "status")
    branch = shell.read("git", "branch", "--show-current")
    shell.require(branch == "main", f"this checkout is on {branch or 'no branch'}, not on main")
    changes = shell.read("git", "status", "--porcelain")
    shell.require(not changes, f"there are changes that are not committed:\n{changes}")
    if shell.read("git", "for-each-ref", "refs/heads/integration"):
        missing = shell.read("git", "log", "--oneline", "main..integration")
        shell.require(not missing, f"integration has commits that are not in main:\n{missing}")
    start = Start(shell.read("git", "rev-parse", "HEAD"), remote_refs(shell, MAIN)[MAIN])
    known = contains(shell, start.commit, start.on_github)
    shell.require(known, "main on GitHub has commits that are missing here")
    print(f"main is at {shell.read('git', 'log', '-1', '--format=%h %s')}")
    return start


def check_unmoved(shell: Shell, start: Start, commit: str) -> None:
    """Check that nobody has changed main, here or on GitHub, since the script started."""
    here = shell.read("git", "rev-parse", "HEAD"), shell.read("git", "branch", "--show-current")
    problem = "main has changed since the start of this script. Nothing was pushed"
    if commit != start.commit:
        problem += (
            ". If the last commit is the one with the version, undo it with"
            " `git reset --keep HEAD~1`. Then get the new commits and start again"
        )
    # A dry run may be on another branch, which it has reported already.
    shell.require(here[0] == commit and (shell.dry_run or here[1] == "main"), f"{problem} (here)")
    shell.require(remote_refs(shell, MAIN)[MAIN] == start.on_github, f"{problem} (on GitHub)")


def choose_version(shell: Shell, wanted: str | None, current: str, changelog: str) -> str:
    """Return the version to release, which is newer than all others."""
    released = released_versions(shell)
    major, minor, patch = numbers(current)
    notes = release_notes(changelog, UNRELEASED)
    if current not in released:
        suggested = current
    elif re.search("^### (?!Fixed)", notes, re.MULTILINE):
        suggested = f"{major}.{minor + 1}.0"
    else:
        suggested = f"{major}.{minor}.{patch + 1}"
    print(f"Last release: {released[-1] if released else 'none'}. In pyproject.toml: {current}")
    if wanted is None and shell.dry_run:
        wanted = suggested
    if wanted is None:
        try:
            wanted = input(f"Version to release [{suggested}]: ").strip() or suggested
        except EOFError:
            raise Stop("Stopped, there was no answer") from None
    if released and numbers(wanted) <= numbers(released[-1]):
        raise Stop(f"{wanted} is not newer than {released[-1]}")
    # Also refuses anything that is not a version
    if numbers(wanted) < numbers(current):
        raise Stop(f"{wanted} is older than {current} in pyproject.toml")
    return wanted


def commit_version(shell: Shell, start: Start, version: str, changelog: str) -> tuple[str, str]:
    """Set the version, commit it, and return the commit and the new changelog.

    If this is stopped, the files are put back.
    """
    step(f"Set the version to {version}")
    try:
        new = set_version(changelog, version, date.today().isoformat())
    except ValueError as error:
        raise Stop(str(error)) from None
    shell.confirm("Change pyproject.toml, uv.lock and CHANGELOG.md?")
    originals = {shell.root / name: (shell.root / name).read_bytes() for name in FILES}
    try:
        # The environment gets the new version with the next `uv run`.
        shell.change("uv", "version", "--no-sync", version)
        if shell.dry_run:
            lines = changelog.splitlines(), new.splitlines()
            print("Not changed: CHANGELOG.md")
            print(*difflib.unified_diff(*lines, n=1, lineterm=""), sep="\n")
        else:
            (shell.root / "CHANGELOG.md").write_text(new, encoding="utf-8", newline="\n")
            print(shell.read("git", "diff"))
        step("Commit the version")
        shell.confirm("Commit this?")
        check_unmoved(shell, start, start.commit)
        shell.change("git", "commit", "-m", f"Bump version to {version}", "--", *FILES)
        if shell.dry_run:
            print(f"The steps below show {start.commit[:7]} instead of the new commit")
    except BaseException:
        if not shell.dry_run and shell.read("git", "rev-parse", "HEAD") == start.commit:
            for path, content in originals.items():
                path.write_bytes(content)
            print("The files are as before")
        raise
    return shell.read("git", "rev-parse", "HEAD"), new


@dataclass
class Checks:
    """The jobs on GitHub that have not passed."""

    waiting: list[str] = field(default_factory=list)
    # Waiting for a Mac, and nothing else is wrong with them
    queued_macs: list[str] = field(default_factory=list)
    # GitHub had no Mac for them
    no_mac: list[str] = field(default_factory=list)
    failed: list[str] = field(default_factory=list)
    # The numbers of the runs that have such a job
    runs: list[str] = field(default_factory=list)


def read_checks(shell: Shell, commit: str) -> Checks:
    """Return the state of all jobs that the push of the commit to main has started."""

    def read(*command: str) -> Any:  # noqa: ANN401
        return json.loads(shell.read("gh", *command))

    options = ["--branch", "main", "--event", "push", "--commit", commit]
    fields = "databaseId,workflowName,status,conclusion,url"
    runs = read("run", "list", *options, "--json", fields)
    started = {run["workflowName"] for run in runs}
    checks = Checks(waiting=[name + NOT_STARTED for name in WORKFLOWS if name not in started])
    for run in runs:
        number = str(run["databaseId"])
        found = unfinished = False
        for job in read("run", "view", number, "--json", "jobs")["jobs"]:
            name = job["name"]
            if job["status"] != "completed":
                unfinished = True
                queued_mac = MAC in name and job["status"] == "queued"
                (checks.queued_macs if queued_mac else checks.waiting).append(name)
            elif job["conclusion"] not in ("success", "skipped", "neutral"):
                found = True
                address = f"repos/{{owner}}/{{repo}}/check-runs/{job['databaseId']}/annotations"
                notes = read("api", address) if MAC in name else []
                if any(NO_RUNNER in note["message"] for note in notes):
                    checks.no_mac.append(name)
                else:
                    checks.failed.append(f"{name}: {job['conclusion']}, {run['url']}")
        if run["status"] != "completed":
            # The jobs that need another one are not listed before that one has ended.
            if not unfinished:
                checks.waiting.append(run["workflowName"])
        elif not found and run["conclusion"] not in ("success", "skipped", "neutral"):
            # For example, because GitHub cannot read the workflow
            checks.failed.append(f"{run['workflowName']}: {run['conclusion']}, {run['url']}")
        if found:
            checks.runs.append(number)
    return checks


def wait_for_checks(shell: Shell, commit: str) -> Checks:
    """Wait until all jobs have ended, and return those that GitHub had no Mac for.

    Stops at the first real failure.
    """
    start = time.monotonic()
    only_macs_since: float | None = None
    failures = 0
    shown = ""
    while True:
        try:
            checks = read_checks(shell, commit)
            failures = 0
        except Stop as error:
            failures += 1
            if failures == ATTEMPTS:
                raise
            print(f"Trying again: {error}", flush=True)
            time.sleep(INTERVAL)
            continue
        if checks.failed:
            raise Stop("These checks failed:\n" + "\n".join(checks.failed))
        now = time.monotonic()
        if not checks.waiting:
            if not checks.queued_macs:
                return checks
            only_macs_since = now if only_macs_since is None else only_macs_since
            if now - only_macs_since >= MAC_LIMIT:
                checks.no_mac += checks.queued_macs
                return checks
        else:
            only_macs_since = None
        missing = [name for name in checks.waiting if name.endswith(NOT_STARTED)]
        if missing and now - start >= START_LIMIT:
            raise Stop(f"GitHub has not started this for the commit: {', '.join(missing)}")
        if now - start >= LIMIT:
            raise Stop(f"The checks have not ended after {LIMIT // 3600} hours")
        state = f"Waiting for: {', '.join(checks.waiting + checks.queued_macs)}"
        if state != shown:
            print(state, flush=True)
            shown = state
        time.sleep(INTERVAL)


def push_and_check(shell: Shell, start: Start, version: str, commit: str) -> None:
    """Push main, unless an earlier start has done it, and wait for the checks on GitHub."""
    step("Push main")
    if not shell.dry_run and contains(shell, start.on_github, commit):
        print("The commit is already on GitHub")
    else:
        print(shell.read("git", "log", "--oneline", f"{start.on_github}..{commit}"))
        shell.confirm("Push these commits to main on GitHub?")
        check_unmoved(shell, start, commit)
        # Git refuses it if main on GitHub has got other commits just now.
        shell.change("git", "push", "origin", f"{commit}:{MAIN}")

    step("Wait for the checks on GitHub")
    print(f"{' and '.join(WORKFLOWS)} have to pass on main. A failure stops the release.")
    if shell.dry_run:
        print("If GitHub has no Mac for its jobs, a release asks if it should go on without them.")
        return
    again = "Start this script again to go on from here"
    try:
        checks = wait_for_checks(shell, commit)
    except Stop as error:
        raise Stop(
            f"{error}\n{version} is pushed, but not released. If nothing is wrong with the code,"
            f" start the failed jobs again on GitHub. {again}.\n"
            "Otherwise see DEVELOPMENT.md."
        ) from None
    if not checks.no_mac:
        print("All checks passed")
        return
    print("All other checks passed, but GitHub had no Mac for:", *checks.no_mac, sep="\n- ")
    print("So GitHub has not checked this commit on macOS.")
    if not shell.ask("Release it without these checks?"):
        commands = [f"gh run rerun {number} --failed" for number in checks.runs]
        if commands:
            print("To give GitHub another try:", *commands, sep="\n  ")
        raise Stop(f"{version} is pushed, but not released. {again}")


def publish(shell: Shell, version: str, commit: str, changelog: str) -> None:
    """Make the tag and the release, unless an earlier start has made them."""
    tag = f"v{version}"
    ref = f"refs/tags/{tag}"
    step(f"Make the tag {tag}")
    remote = remote_refs(shell, ref).get(ref)
    local = shell.read("git", "for-each-ref", "--format=%(objectname)", ref)
    for place, existing in (("on GitHub", remote), ("here", local)):
        shell.require(existing in (None, "", commit), f"there is another tag {tag} {place}")
    if remote:
        print("It is already on GitHub")
    else:
        shell.confirm(f"Make the tag {tag} and push it?")
        if not local:
            shell.change("git", "tag", "--no-sign", tag, commit)
        shell.change("git", "push", "origin", f"{ref}:{ref}")

    step(f"Publish the release {tag}")
    notes = release_notes(changelog, f"[{version}]")
    print(f"Notes of the release:\n\n{notes}")
    shell.confirm("Publish the release? GitHub then builds the installers and adds them.")
    command = ["gh", "release", "create", tag, "--verify-tag", "--title", f"Cutout {version}"]
    shell.change(*command, "--notes-file", "-", text=notes)
    print("GitHub adds the installers to the release after their smoke tests.")


def assets(shell: Shell, tag: str) -> list[str]:
    """Return the names of the files in a release."""
    return [
        asset["name"]
        for asset in json.loads(shell.read("gh", "release", "view", tag, "--json", "assets"))[
            "assets"
        ]
    ]


def can_build_dmg() -> bool:
    return sys.platform == "darwin" and platform.machine() == "arm64"


def add_dmg(shell: Shell, version: str) -> None:
    """Build the DMG of a release on this Mac, check it and add it to the release."""
    numbers(version)
    tag = f"v{version}"
    step(f"Build the DMG of {tag} on this Mac")
    shell.require(can_build_dmg(), "this needs a Mac with Apple silicon")
    if not shell.dry_run and DMG in assets(shell, tag):
        print(f"The release already has {DMG}")
        return
    ref = f"refs/tags/{tag}"
    refs = remote_refs(shell, ref, f"{ref}^{{}}")
    # The second one is the commit of a tag that has its own message.
    commit = refs.get(f"{ref}^{{}}") or refs.get(ref)
    shell.require(commit is not None, f"GitHub has no tag {tag}")
    shell.confirm("Build it from the tag? The smoke test opens the app for some seconds.")
    with tempfile.TemporaryDirectory() as temporary:
        folder = Path(temporary) / "cutout"
        dmg = folder / "dist" / DMG
        shell.change("git", "fetch", "--no-tags", "origin", ref)
        try:
            shell.change("git", "worktree", "add", "--detach", str(folder), commit or tag)
            locked = {"UV_LOCKED": "1"}
            shell.change("uv", "run", "poe", "build", folder=folder, environment=locked)
            test = ["uv", "run", "--script", "tools/smoke_test_installer.py"]
            shell.change(*test, str(dmg), str(folder / "build" / "pictures"), folder=folder)
            # GitHub may have got a Mac in the meantime.
            if not shell.dry_run and DMG in assets(shell, tag):
                print(f"GitHub has added {DMG} in the meantime. That file stays.")
                return
            # Without --clobber, this never replaces a file.
            shell.change("gh", "release", "upload", tag, str(dmg))
        finally:
            if folder.exists():
                shell.change("git", "worktree", "remove", "--force", str(folder))


def find_prepared(shell: Shell, start: Start, version: str) -> str | None:
    """Return the commit that has set the version, if the version is not released yet."""
    pattern = f"^Bump version to {re.escape(version)}$"
    commit = shell.read("git", "log", "-1", "--format=%H", f"--grep={pattern}")
    if not commit or has_release(shell, version):
        return None
    if commit != start.commit:
        print(f"{version} is prepared, but not released. main has got new commits since then.")
        pushed = contains(shell, start.on_github, commit)
        if not pushed or not shell.ask(f"Release {version} without the new commits?"):
            raise Stop(
                f"To release {version} with the new commits: move its entries in CHANGELOG.md"
                f" back to {UNRELEASED}, remove its heading, commit this and start again"
            )
    return commit


def release(shell: Shell, wanted: str | None) -> None:
    """Do all steps, or the remaining ones if the commit with the version is already there."""
    start = check_start(shell)
    version = project_version(shell)
    changelog = (shell.root / "CHANGELOG.md").read_text(encoding="utf-8")
    # Without the section, the user has taken back an earlier try.
    known = has_version(changelog, version)
    commit = find_prepared(shell, start, version) if known else None
    if commit:
        if wanted not in (None, version):
            raise Stop(f"The version is already set to {version}, but not released")
        print(f"The version is already set to {version}. The release goes on from there.")
        changelog = shell.read("git", "show", f"{commit}:CHANGELOG.md")
    else:
        version = choose_version(shell, wanted, version, changelog)
        step("Run the gate")
        shell.confirm("Run all static checks and the tests?")
        shell.change("uv", "run", "poe", "gate")
        check_unmoved(shell, start, start.commit)
        if not shell.dry_run and shell.read("git", "status", "--porcelain"):
            raise Stop("There are new changes that are not committed")
        commit, changelog = commit_version(shell, start, version, changelog)
    push_and_check(shell, start, version, commit)
    publish(shell, version, commit, changelog)

    step("Add the DMG")
    print("GitHub often has no Mac. This Mac can build the DMG instead, now or later:")
    print(f"  uv run poe release --dmg {version}")
    if shell.ask("Build it on this Mac now?") and not shell.dry_run:
        add_dmg(shell, version)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("version", nargs="?", help="the version to release, otherwise it asks")
    parser.add_argument(
        "--dry-run", action="store_true", help="show the steps, but change and publish nothing"
    )
    parser.add_argument(
        "--dmg", action="store_true", help="only add the DMG, built on this Mac, to a release"
    )
    options = parser.parse_args()
    if options.dmg and not options.version:
        parser.error("--dmg needs the version of a release")
    shell = Shell(ROOT, options.dry_run)
    try:
        if options.dmg:
            add_dmg(shell, options.version)
        else:
            release(shell, options.version)
    except (Stop, KeyboardInterrupt) as error:
        print(f"\n{str(error) or 'Stopped'}", file=sys.stderr)
        return 1
    if shell.dry_run:
        print("\nThis was a dry run. Nothing was changed, pushed or published.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
