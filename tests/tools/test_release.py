"""Release from a repository in a temporary folder. The commands uv and gh are never run."""

import itertools
import json
import subprocess
import time
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any

import pytest
import release
from release import Shell, Stop

CHANGELOG = "# Changelog\n\n## [Unreleased]\n\n### Added\n\n- Open photos\n- [Dev] A test\n"
PROJECT = '[project]\nversion = "0.1.0"\n'
WINDOWS = "Build (Windows (x86_64))"
MAC = "Test (macOS (arm64))"
NO_RUNNER = "The job was not acquired by Runner of type hosted even after multiple attempts"


def job(name: str, conclusion: str = "success", status: str = "completed") -> dict[str, Any]:
    return {"databaseId": 7, "name": name, "status": status, "conclusion": conclusion}


def git(folder: Path, *command: str) -> str:
    result = subprocess.run(["git", *command], cwd=folder, capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
    return result.stdout.strip()


class FakeShell(Shell):
    """Uses the real git, and imitates uv and GitHub."""

    def __init__(self, root: Path, dry_run: bool = False) -> None:
        super().__init__(root, dry_run)
        self.changes: list[str] = []
        self.releases: dict[str, str] = {}
        self.assets: list[str] = []
        # What to answer with no
        self.no = ""
        self.jobs = [job(WINDOWS), job(MAC)]
        self.annotation = NO_RUNNER
        self.workflows: tuple[str, ...] = release.WORKFLOWS
        self.during: Callable[[str], None] = lambda command: None

    def read(self, *command: str) -> str:
        match command:
            case ("gh", "release", "view", *_):
                return json.dumps({"assets": [{"name": name} for name in self.assets]})
            case ("gh", "auth", *_):
                return ""
            case ("gh", "release", "list", *_):
                return json.dumps([{"tagName": name} for name in self.releases])
            case ("gh", "run", "list", *_):
                ended = all(job["status"] == "completed" for job in self.jobs)
                passed = all(job["conclusion"] == "success" for job in self.jobs)
                run = {
                    "status": "completed" if ended else "in_progress",
                    "conclusion": "success" if passed else "failure",
                    "url": "address",
                }
                runs = [run | {"databaseId": 1, "workflowName": name} for name in self.workflows]
                return json.dumps(runs)
            case ("gh", "run", "view", *_):
                return json.dumps({"jobs": self.jobs})
            case ("gh", "api", *_):
                return json.dumps([{"message": self.annotation}])
            case ("gh", *_):
                raise AssertionError(command)
            case _:
                return super().read(*command)

    def change(
        self,
        *command: str,
        text: str | None = None,
        folder: Path | None = None,
        environment: Mapping[str, str] | None = None,
    ) -> None:
        if not self.dry_run:
            self.changes.append(" ".join(command[:3]))
            self.during(" ".join(command))
        match command:
            case ("uv", "version", _, version) if not self.dry_run:
                path = self.root / "pyproject.toml"
                path.write_text(PROJECT.replace("0.1.0", version), newline="\n")
            case ("gh", "release", "create", tag, *_) if not self.dry_run:
                assert text is not None
                self.releases[tag] = text
            case ("uv" | "gh", *_) if not self.dry_run:
                pass
            case _:
                super().change(*command, text=text, folder=folder, environment=environment)

    def ask(self, question: str) -> bool:
        return "on this Mac" not in question and not (self.no and self.no in question)


@pytest.fixture
def shell(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> FakeShell:
    """Return a shell in a main checkout with one commit that is also on "GitHub"."""
    ticks = itertools.count(step=release.INTERVAL)
    monkeypatch.setattr(time, "monotonic", lambda: next(ticks))
    monkeypatch.setattr(time, "sleep", lambda _: None)
    root = tmp_path / "cutout"
    git(tmp_path, "init", "--bare", "-b", "main", "github")
    git(tmp_path, "init", "-b", "main", "cutout")
    for name, value in {
        "user.name": "Test",
        "user.email": "test@example.com",
        "commit.gpgsign": "false",
        "core.autocrlf": "false",
    }.items():
        git(root, "config", name, value)
    git(root, "remote", "add", "origin", str(tmp_path / "github"))
    for name, text in {"pyproject.toml": PROJECT, "uv.lock": "", "CHANGELOG.md": CHANGELOG}.items():
        (root / name).write_text(text, newline="\n")
    commit(root, "First")
    git(root, "push", "origin", "main")
    return FakeShell(root)


def commit(root: Path, message: str) -> str:
    git(root, "add", ".")
    git(root, "commit", "--allow-empty", "-m", message)
    return git(root, "rev-parse", "HEAD")


def state(shell: Shell) -> tuple[str, str, str]:
    """Return everything that a release changes."""
    files = "".join((shell.root / name).read_text() for name in release.FILES)
    return git(shell.root, "show-ref"), git(shell.root, "ls-remote", "origin"), files


def test_release(shell: FakeShell) -> None:
    release.release(shell, "0.2.0")
    head = git(shell.root, "rev-parse", "HEAD")
    assert git(shell.root, "log", "-1", "--format=%B") == "Bump version to 0.2.0"
    assert git(shell.root, "status", "--porcelain") == ""
    on_github = release.remote_refs(shell)
    assert on_github["refs/heads/main"] == on_github["refs/tags/v0.2.0"] == head
    assert "## [Unreleased]\n\n## [0.2.0] - " in (shell.root / "CHANGELOG.md").read_text()
    assert shell.releases == {"v0.2.0": "### Added\n\n- Open photos\n"}
    assert shell.changes[0] == "uv run poe"

    with pytest.raises(Stop, match="not newer"):
        release.release(shell, "0.2.0")


def test_dry_run_changes_nothing(shell: FakeShell, capsys: pytest.CaptureFixture[str]) -> None:
    shell.dry_run = True
    before = state(shell)
    release.release(shell, None)
    release.add_dmg(shell, "0.1.0")
    # It also shows the steps after a problem.
    (shell.root / "new.txt").touch()
    release.release(shell, "0.3.0")
    assert state(shell) == before
    assert not shell.changes
    output = capsys.readouterr().out
    assert "Not run: gh release create v0.1.0" in output
    assert "A release would stop here: there are changes" in output


def test_wrong_state_of_the_checkout(shell: FakeShell) -> None:
    (shell.root / "new.txt").touch()
    with pytest.raises(Stop, match="not committed"):
        release.release(shell, "0.2.0")
    (shell.root / "new.txt").unlink()

    git(shell.root, "switch", "-c", "integration")
    with pytest.raises(Stop, match="not on main"):
        release.release(shell, "0.2.0")
    commit(shell.root, "Landed")
    git(shell.root, "switch", "main")
    with pytest.raises(Stop, match=r"(?s)integration has commits.*Landed"):
        release.release(shell, "0.2.0")
    assert not shell.changes


@pytest.mark.parametrize("version", ["0.2", "v0.2.0", "0.0.9"])
def test_wrong_version(shell: FakeShell, version: str) -> None:
    with pytest.raises(Stop):
        release.release(shell, version)
    assert not shell.changes


@pytest.mark.parametrize("no", ["Commit", "Change"])
def test_files_are_put_back(shell: FakeShell, no: str) -> None:
    before = state(shell)
    shell.no = no
    with pytest.raises(Stop, match="as you wanted"):
        release.release(shell, "0.2.0")
    assert state(shell) == before


def test_files_are_put_back_after_a_failure(shell: FakeShell) -> None:
    def fail(command: str) -> None:
        if command.startswith("git commit"):
            raise KeyboardInterrupt

    before = state(shell)
    shell.during = fail
    with pytest.raises(KeyboardInterrupt):
        release.release(shell, "0.2.0")
    assert state(shell) == before


def push_from_elsewhere(shell: Shell) -> None:
    other = shell.root.parent / "other"
    git(shell.root.parent, "clone", str(shell.root.parent / "github"), "other")
    git(other, "config", "user.name", "Test")
    git(other, "config", "user.email", "test@example.com")
    commit(other, "Other work")
    git(other, "push", "origin", "main")


@pytest.mark.parametrize("moment", ["uv run poe gate", "git commit"])
def test_main_moves_on_github(shell: FakeShell, moment: str) -> None:
    def move(command: str) -> None:
        if command.startswith(moment):
            push_from_elsewhere(shell)

    shell.during = move
    with pytest.raises(Stop, match="on GitHub"):
        release.release(shell, "0.2.0")
    assert "git push origin" not in shell.changes


def test_main_moves_here(shell: FakeShell) -> None:
    def move(command: str) -> None:
        if command.endswith("gate"):
            commit(shell.root, "Other work")

    shell.during = move
    with pytest.raises(Stop, match="here"):
        release.release(shell, "0.2.0")
    assert shell.changes == ["uv run poe"]


@pytest.mark.parametrize("conclusion", ["failure", "cancelled", "timed_out"])
@pytest.mark.parametrize("name", [WINDOWS, MAC])
def test_failed_checks_stop_the_release(shell: FakeShell, name: str, conclusion: str) -> None:
    # Another job still waits for a Mac, which must not hide or delay the failure.
    shell.jobs = [job(name, conclusion), job("Build (macOS (arm64))", "", "queued")]
    shell.annotation = "Process completed with exit code 1."
    with pytest.raises(Stop, match="These checks failed"):
        release.release(shell, "0.2.0")
    assert "refs/tags/v0.2.0" not in release.remote_refs(shell)
    assert not shell.releases


@pytest.mark.parametrize(
    "mac_job", [job(MAC, "cancelled"), job(MAC, "", "queued")], ids=["canceled", "queued"]
)
def test_no_mac(shell: FakeShell, mac_job: dict[str, Any]) -> None:
    shell.jobs = [job(WINDOWS), mac_job]
    shell.no = "without these checks"
    with pytest.raises(Stop, match="pushed, but not released"):
        release.release(shell, "0.2.0")
    assert not shell.releases

    # The next start goes on without another commit.
    head = git(shell.root, "rev-parse", "HEAD")
    shell.no = ""
    release.release(shell, None)
    assert "v0.2.0" in shell.releases
    assert release.remote_refs(shell)["refs/tags/v0.2.0"] == head


def test_goes_on_after_new_commits(shell: FakeShell) -> None:
    shell.jobs = [job(WINDOWS), job(MAC, "cancelled")]
    shell.no = "without these checks"
    with pytest.raises(Stop):
        release.release(shell, "0.2.0")
    prepared = git(shell.root, "rev-parse", "HEAD")
    commit(shell.root, "Other work")

    shell.no = "without the new commits"
    with pytest.raises(Stop, match="move its entries"):
        release.release(shell, None)

    shell.no = ""
    release.release(shell, None)
    assert release.remote_refs(shell)["refs/tags/v0.2.0"] == prepared
    assert shell.releases == {"v0.2.0": "### Added\n\n- Open photos\n"}


def test_checks_that_never_end(shell: FakeShell) -> None:
    shell.jobs = [job(WINDOWS, "", "queued"), job(MAC)]
    with pytest.raises(Stop, match="not ended after 3 hours"):
        release.wait_for_checks(shell, "commit")


def test_workflow_that_cannot_start(shell: FakeShell) -> None:
    shell.jobs = []
    shell.workflows = ("Build",)
    with pytest.raises(Stop, match=r"not started this for the commit: Test"):
        release.wait_for_checks(shell, "commit")


@pytest.fixture
def tagged(shell: FakeShell, monkeypatch: pytest.MonkeyPatch) -> FakeShell:
    """Return a shell with a tag that only "GitHub" has, and newer commits on main."""
    monkeypatch.setattr(release, "can_build_dmg", lambda: True)
    git(shell.root, "tag", "-a", "v0.1.0", "-m", "A tag with its own message")
    git(shell.root, "push", "origin", "v0.1.0")
    git(shell.root, "tag", "-d", "v0.1.0")
    commit(shell.root, "Other work")
    return shell


def test_dmg_is_built_from_the_tag(tagged: FakeShell) -> None:
    built: list[str] = []

    def look(command: str) -> None:
        if command == "uv run poe build":
            folder = git(tagged.root, "worktree", "list", "--porcelain").split("worktree ")[-1]
            built.append(git(Path(folder.splitlines()[0]), "log", "-1", "--format=%s"))

    tagged.during = look
    release.add_dmg(tagged, "0.1.0")
    assert built == ["First"]
    assert tagged.changes[-4:] == [
        "uv run poe",
        "uv run --script",
        "gh release upload",
        "git worktree remove",
    ]
    assert len(git(tagged.root, "worktree", "list").splitlines()) == 1


@pytest.mark.parametrize("failing", ["uv run poe build", "uv run --script"])
def test_dmg_is_not_uploaded_after_a_failure(tagged: FakeShell, failing: str) -> None:
    def fail(command: str) -> None:
        if command.startswith(failing):
            raise Stop("failed")

    tagged.during = fail
    with pytest.raises(Stop, match="failed"):
        release.add_dmg(tagged, "0.1.0")
    assert "gh release upload" not in tagged.changes
    assert len(git(tagged.root, "worktree", "list").splitlines()) == 1


def test_dmg_is_never_replaced(tagged: FakeShell) -> None:
    def upload(command: str) -> None:
        if command.startswith("uv run --script"):
            tagged.assets = [release.DMG]

    # GitHub adds it while this Mac still builds it.
    tagged.during = upload
    release.add_dmg(tagged, "0.1.0")
    assert "gh release upload" not in tagged.changes

    tagged.changes.clear()
    release.add_dmg(tagged, "0.1.0")
    assert not tagged.changes
