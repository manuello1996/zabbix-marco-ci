"""Git repository utilities used by export/import commands."""

import subprocess
from pathlib import Path
from typing import Optional, Sequence, Union
from urllib.parse import urlsplit, urlunsplit


def run_cmd(
    args: Sequence[str],
    cwd: Optional[Union[str, Path]] = None,
    check: bool = True,
) -> subprocess.CompletedProcess[str]:
    """Run a subprocess and raise on failure when check is enabled."""
    result = subprocess.run(
        args,
        cwd=cwd,
        capture_output=True,
        text=True,
    )
    # Return stderr/stdout in the error to help diagnostics.
    if check and result.returncode != 0:
        raise RuntimeError(
            f"Command failed: {' '.join(args)}\n{result.stdout}\n{result.stderr}"
        )
    return result


def apply_git_auth(git_cfg: dict) -> str:
    """Inject HTTPS PAT credentials into the repo URL when configured."""
    auth_cfg = git_cfg.get("auth", {}) or {}
    method = auth_cfg.get("method")
    repo_url = git_cfg["repo_url"]
    if method != "https_pat":
        return repo_url

    # Only HTTPS URLs can embed a token.
    token = auth_cfg.get("token", "")
    username = auth_cfg.get("username", "")
    if not token:
        return repo_url

    parts = urlsplit(repo_url)
    if parts.scheme not in {"http", "https"}:
        return repo_url

    userinfo = f"{username}:{token}" if username else token
    netloc = f"{userinfo}@{parts.netloc}"
    return urlunsplit((parts.scheme, netloc, parts.path, parts.query, parts.fragment))


def ensure_repo(git_cfg: dict, no_fetch: bool = False) -> Path:
    """Ensure a local repo exists and is on the configured branch."""
    repo_path = Path(git_cfg["local_path"]).resolve()
    branch = git_cfg["branch"]
    repo_url = apply_git_auth(git_cfg)
    if (repo_path / ".git").exists():
        # Always set the remote URL in case credentials change.
        run_cmd(["git", "remote", "set-url", "origin", repo_url], cwd=repo_path)
        run_cmd(["git", "checkout", branch], cwd=repo_path)
        if not no_fetch:
            run_cmd(["git", "fetch", "--prune"], cwd=repo_path)
            run_cmd(["git", "pull", "--ff-only"], cwd=repo_path)
    else:
        if no_fetch:
            raise RuntimeError(f"Local repo missing at {repo_path} and --no-fetch was set.")
        # Clone only when allowed to fetch.
        repo_path.parent.mkdir(parents=True, exist_ok=True)
        run_cmd(["git", "clone", "--branch", branch, repo_url, str(repo_path)])

    author_name = git_cfg.get("author_name")
    author_email = git_cfg.get("author_email")
    if author_name:
        run_cmd(["git", "config", "user.name", author_name], cwd=repo_path)
    if author_email:
        run_cmd(["git", "config", "user.email", author_email], cwd=repo_path)

    return repo_path


def git_commit_push(repo_path: Path, message: str, push: bool) -> bool:
    """Commit staged changes and optionally push to origin."""
    # Stage any updated files before committing.
    run_cmd(["git", "add", "-A"], cwd=repo_path)
    status = run_cmd(["git", "status", "--porcelain"], cwd=repo_path, check=False)
    if not status.stdout.strip():
        return False
    run_cmd(["git", "commit", "-m", message], cwd=repo_path)
    if push:
        run_cmd(["git", "push"], cwd=repo_path)
    return True


def git_commit_paths(repo_path: Path, message: str, paths: Sequence[Union[str, Path]]) -> bool:
    """Stage specific paths and commit if there are changes."""
    if not paths:
        return False
    # Stage only the provided paths.
    run_cmd(["git", "add", "-A", *[str(path) for path in paths]], cwd=repo_path)
    status = run_cmd(["git", "status", "--porcelain"], cwd=repo_path, check=False)
    if not status.stdout.strip():
        return False
    run_cmd(["git", "commit", "-m", message], cwd=repo_path)
    return True


def git_push(repo_path: Path) -> None:
    """Push commits to origin."""
    run_cmd(["git", "push"], cwd=repo_path)
