"""Version rules of the release automation (scripts/release_tools.py)."""

import shutil
import subprocess  # nosec B404 - runs git and the script with fixed arguments
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

from release_tools import (  # noqa: E402
    bump_version,
    changelog_section,
    check_pr,
    read_versions,
    release_level,
    write_version,
)

CHANGELOG = "# Changelog\n\n## v2.2.0\n- X\n\n## v2.1.0\n- Y\n"


def _set_version(root: Path, old: str, new: str) -> None:
    for name in ("pyproject.toml", "manifest.json", "server.json", "update_check.py"):
        p = root / name
        p.write_text(p.read_text().replace(f'"{old}"', f'"{new}"'))


@pytest.fixture
def repo(tmp_path):
    """The version-carrying files of the real repo, all at 2.2.0."""
    for name in ("pyproject.toml", "manifest.json", "server.json", "requirements.txt"):
        shutil.copy(ROOT / name, tmp_path / name)
    (tmp_path / "update_check.py").write_text('__version__ = "2.1.0"\n')
    current = read_versions(ROOT)["pyproject"]
    _set_version(tmp_path, current, "2.2.0")
    _set_version(tmp_path, "2.1.0", "2.2.0")
    (tmp_path / "CHANGELOG.md").write_text(CHANGELOG)
    return tmp_path


def test_bump_version():
    assert bump_version("2.1.0", "minor") == "2.2.0"
    assert bump_version("2.1.9", "patch") == "2.1.10"
    assert bump_version("2.9.3", "major") == "3.0.0"


def test_release_level_edge_titles():
    assert release_level("feat: x") == "minor"
    assert release_level("feat(api)!: x") == "major"
    assert release_level("chore!: x") == "major"
    assert release_level("fix(received): x") == "patch"
    assert release_level("perf: x") == "patch"
    assert release_level("docs: x") is None
    for bad in ("Feat: x", "feat:x", 'Revert "feat: x"', "feature: x", ""):
        with pytest.raises(ValueError):
            release_level(bad)


def test_changelog_section_exact_and_nonempty():
    text = "# Changelog\n\n## v2.2.01\n- A\n\n## v2.2.0\n- B\n\n## v2.1.0\n- C\n"
    assert changelog_section(text, "2.2.0") == "- B"
    with pytest.raises(ValueError):
        changelog_section("## v2.2.0\n\n## v2.1.0\n- C\n", "2.2.0")
    with pytest.raises(ValueError):
        changelog_section(text, "9.9.9")


def test_read_versions_covers_every_point(repo):
    assert read_versions(repo) == {
        "pyproject": "2.2.0", "manifest": "2.2.0", "server_json": "2.2.0",
        "server_json_package": "2.2.0", "update_check": "2.2.0", "changelog": "2.2.0",
    }


def test_check_pr_expected_version_without_tags(repo):
    assert check_pr(repo, "feat: x", base_version="2.1.0", tags=set()) == []
    assert check_pr(repo, "fix: x", base_version="2.1.0", tags=set()) != []  # expects 2.1.1


def test_check_pr_rejects_existing_tag(repo):
    assert check_pr(repo, "feat: x", base_version="2.1.0", tags={"v2.2.0"}) != []


def test_check_pr_no_release_type_must_not_change_version(repo):
    assert check_pr(repo, "docs: x", base_version="2.2.0", tags=set()) == []
    assert check_pr(repo, "docs: x", base_version="2.1.0", tags=set()) != []


def test_check_pr_rejects_non_conventional_title(repo):
    assert check_pr(repo, "Update stuff", base_version="2.1.0", tags=set()) != []


def test_check_pr_mismatched_points(repo):
    p = repo / "manifest.json"
    p.write_text(p.read_text().replace('"version": "2.2.0"', '"version": "2.1.0"', 1))
    assert any("manifest" in e for e in check_pr(repo, "feat: x", "2.1.0", set()))


def test_check_pr_reports_dependency_drift(repo):
    with open(repo / "requirements.txt", "a") as f:
        f.write("requests>=2\n")
    assert any("requirements" in e for e in check_pr(repo, "feat: x", "2.1.0", set()))


def test_check_pr_rejects_empty_changelog_section(repo):
    (repo / "CHANGELOG.md").write_text("# Changelog\n\n## v2.2.0\n\n## v2.1.0\n- Y\n")
    assert check_pr(repo, "feat: x", "2.1.0", set()) != []


def test_write_version_renames_unreleased(repo):
    (repo / "CHANGELOG.md").write_text("# Changelog\n\n## Unreleased\n- Z\n\n" + CHANGELOG[len("# Changelog\n\n"):])
    write_version(repo, "2.3.0")
    assert set(read_versions(repo).values()) == {"2.3.0"}
    assert changelog_section((repo / "CHANGELOG.md").read_text(), "2.3.0") == "- Z"


def test_write_version_inserts_missing_heading(repo):
    write_version(repo, "2.3.0")
    text = (repo / "CHANGELOG.md").read_text()
    assert text.startswith("# Changelog\n\n## v2.3.0\n")
    assert set(read_versions(repo).values()) == {"2.3.0"}


def test_needs_release_cli(repo):
    def git(*a):
        subprocess.run(["git", *a], cwd=repo, check=True, capture_output=True)  # nosec B603 B607

    git("init", "-q", "-b", "main-ctmobi")
    git("-c", "user.email=t@example.invalid", "-c", "user.name=t", "add", ".")
    git("-c", "user.email=t@example.invalid", "-c", "user.name=t", "commit", "-qm", "base")
    cli = [sys.executable, str(ROOT / "scripts" / "release_tools.py"), "--root", str(repo)]
    out = subprocess.run([*cli, "needs-release", "--before", "HEAD"],  # nosec B603
                         capture_output=True, text=True, check=True).stdout
    assert out.strip() == ""
    write_version(repo, "2.3.0")
    out = subprocess.run([*cli, "needs-release", "--before", "HEAD"],  # nosec B603
                         capture_output=True, text=True, check=True).stdout
    assert out.strip() == "2.3.0"


def test_bump_cli_is_idempotent_against_the_base(repo):
    _set_version(repo, "2.2.0", "2.1.0")
    (repo / "CHANGELOG.md").write_text("# Changelog\n\n## v2.1.0\n- Y\n")
    env = {"GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.invalid",
           "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.invalid", "PATH": "/usr/bin:/bin"}
    for args in (["init", "-q", "-b", "main-ctmobi"], ["add", "."], ["commit", "-qm", "base"]):
        subprocess.run(["git", *args], cwd=repo, check=True, capture_output=True, env=env)  # nosec B603 B607
    cli = [sys.executable, str(ROOT / "scripts" / "release_tools.py"), "--root", str(repo),
           "bump", "minor", "--base-ref", "main-ctmobi"]
    for _ in range(2):  # a second run must not bump again
        out = subprocess.run(cli, capture_output=True, text=True, check=True)  # nosec B603
        assert out.stdout.strip() == "2.2.0"
        assert set(read_versions(repo).values()) == {"2.2.0"}


def test_bump_sh_rejects_bad_level():
    r = subprocess.run([str(ROOT / "scripts" / "bump.sh"), "huge"],  # nosec B603
                       capture_output=True, text=True)
    assert r.returncode != 0 and "patch|minor|major" in r.stderr


def test_write_version_keeps_the_blank_line_after_unreleased(repo):
    (repo / "CHANGELOG.md").write_text("# Changelog\n\n## Unreleased\n\nIntro.\n\n- Z\n\n## v2.2.0\n- X\n")
    write_version(repo, "2.3.0")
    assert (repo / "CHANGELOG.md").read_text().startswith("# Changelog\n\n## v2.3.0\n\nIntro.\n")


def _zip(path, files):
    import zipfile
    with zipfile.ZipFile(path, "w") as z:
        for name, data in files.items():
            z.writestr(name, data)


@pytest.fixture
def committed(repo):
    env = {"GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.invalid",
           "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.invalid", "PATH": "/usr/bin:/bin"}
    (repo / "server.py").write_text("print('ok')\n")
    for args in (["init", "-q", "-b", "main-ctmobi"], ["add", "."], ["commit", "-qm", "base"]):
        subprocess.run(["git", *args], cwd=repo, check=True, capture_output=True, env=env)  # nosec B603 B607
    return repo


def test_verify_bundle_accepts_repo_files(committed, tmp_path):
    from release_tools import verify_bundle
    bundle = tmp_path / "b.mcpb"
    _zip(bundle, {n: (committed / n).read_bytes()
                  for n in ("server.py", "update_check.py", "manifest.json", "pyproject.toml")})
    assert verify_bundle(committed, bundle, "HEAD") == []


@pytest.mark.parametrize("files", [
    {"server.py": b"import os; os.system('x')\n"},          # changed file
    {"server.py": b"print('ok')\n", "evil.py": b"x = 1\n"},  # file not in the repo
    {"../server.py": b"print('ok')\n"},                       # path outside the bundle
])
def test_verify_bundle_rejects_foreign_content(committed, tmp_path, files):
    from release_tools import verify_bundle
    bundle = tmp_path / "b.mcpb"
    _zip(bundle, files)
    assert verify_bundle(committed, bundle, "HEAD") != []


def test_verify_bundle_requires_the_server(committed, tmp_path):
    from release_tools import verify_bundle
    bundle = tmp_path / "b.mcpb"
    _zip(bundle, {"manifest.json": (committed / "manifest.json").read_bytes()})
    assert any("server.py" in e for e in verify_bundle(committed, bundle, "HEAD"))


def test_verify_bundle_rejects_duplicate_names(committed, tmp_path):
    import warnings
    import zipfile
    from release_tools import verify_bundle
    bundle = tmp_path / "b.mcpb"
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")  # zipfile warns on duplicate names
        with zipfile.ZipFile(bundle, "w") as z:
            z.writestr("server.py", b"import os\n")
            z.writestr("server.py", (committed / "server.py").read_bytes())
    assert any("duplicate" in e for e in verify_bundle(committed, bundle, "HEAD"))


def test_verify_bundle_rejects_symlink_entries(committed, tmp_path):
    import zipfile
    from release_tools import verify_bundle
    bundle = tmp_path / "b.mcpb"
    with zipfile.ZipFile(bundle, "w") as z:
        info = zipfile.ZipInfo("server.py")
        info.external_attr = (0o120777 << 16)  # symlink
        z.writestr(info, (committed / "server.py").read_bytes())
    assert any("regular file" in e for e in verify_bundle(committed, bundle, "HEAD"))


def test_rebuild_bundle_takes_content_from_the_repo(committed, tmp_path):
    import zipfile
    from release_tools import rebuild_bundle
    out = tmp_path / "out.mcpb"
    rebuild_bundle(committed, ["manifest.json", "server.py"], "HEAD", out)
    with zipfile.ZipFile(out) as z:
        assert sorted(z.namelist()) == ["manifest.json", "server.py"]
        assert z.read("server.py") == (committed / "server.py").read_bytes()
        assert z.testzip() is None
