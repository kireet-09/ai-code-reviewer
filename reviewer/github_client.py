"""
GitHub API client for the AI Code Reviewer.
Handles fetching PR diffs and posting reviews/comments.
"""

import logging
import os
from dataclasses import dataclass
from typing import Optional

from github import Github, GithubException
from github.PullRequest import PullRequest
from github.Repository import Repository

logger = logging.getLogger(__name__)

# Review limits
MAX_FILES = 10
MAX_CHARS_PER_FILE = 5000
LARGE_PR_LINE_THRESHOLD = 500

# Binary file extensions to skip
BINARY_EXTENSIONS = {
    ".png", ".jpg", ".jpeg", ".gif", ".bmp", ".ico", ".svg", ".webp",
    ".pdf", ".zip", ".tar", ".gz", ".rar", ".7z",
    ".exe", ".dll", ".so", ".dylib", ".bin",
    ".mp3", ".mp4", ".wav", ".avi", ".mov",
    ".woff", ".woff2", ".ttf", ".eot", ".otf",
    ".pyc", ".class", ".o",
    ".lock",  # lock files are rarely useful to review
}

LANGUAGE_EXTENSION_MAP = {
    ".py": "python",
    ".pyw": "python",
    ".js": "javascript",
    ".jsx": "javascript",
    ".ts": "javascript",
    ".tsx": "javascript",
    ".mjs": "javascript",
    ".cjs": "javascript",
    ".java": "java",
    ".kt": "java",   # Kotlin — similar criteria
    ".scala": "java",
}


@dataclass
class DiffResult:
    """Result of fetching a PR diff."""
    diff_text: str
    language: str
    total_lines: int
    file_count: int
    skipped_files: int
    is_large_pr: bool


class GitHubClient:
    """Wraps PyGithub for PR diff fetching and review posting."""

    def __init__(self, token: str) -> None:
        self._gh = Github(token)

    def _get_repo_and_pr(self, repo_name: str, pr_number: int) -> tuple[Repository, PullRequest]:
        repo = self._gh.get_repo(repo_name)
        pr = repo.get_pull(pr_number)
        return repo, pr

    def _is_binary(self, filename: str) -> bool:
        """Return True if the file should be skipped."""
        _, ext = os.path.splitext(filename.lower())
        return ext in BINARY_EXTENSIONS

    def detect_language(self, filenames: list[str]) -> str:
        """
        Detect the primary language from the list of changed file names.
        Returns 'python', 'javascript', 'java', or 'generic'.
        """
        counts: dict[str, int] = {}
        for fname in filenames:
            _, ext = os.path.splitext(fname.lower())
            lang = LANGUAGE_EXTENSION_MAP.get(ext)
            if lang:
                counts[lang] = counts.get(lang, 0) + 1

        if not counts:
            return "generic"
        return max(counts, key=lambda k: counts[k])

    def get_pr_diff(self, repo_name: str, pr_number: int) -> DiffResult:
        """
        Fetch the PR diff, skipping binary files and applying size caps.

        Returns a DiffResult with the combined diff text and metadata.
        """
        _, pr = self._get_repo_and_pr(repo_name, pr_number)
        files = list(pr.get_files())

        all_filenames = [f.filename for f in files]
        language = self.detect_language(all_filenames)

        diff_parts: list[str] = []
        total_lines = 0
        included_count = 0
        skipped_count = 0

        for f in files:
            if included_count >= MAX_FILES:
                skipped_count += (len(files) - MAX_FILES - skipped_count)
                break

            if self._is_binary(f.filename):
                logger.debug("Skipping binary file: %s", f.filename)
                skipped_count += 1
                continue

            patch = f.patch or ""
            patch_lines = patch.count("\n")
            total_lines += patch_lines

            # Truncate individual file diffs to keep prompt manageable
            if len(patch) > MAX_CHARS_PER_FILE:
                patch = patch[:MAX_CHARS_PER_FILE] + f"\n... [truncated — {len(f.patch) - MAX_CHARS_PER_FILE} chars omitted]"

            diff_parts.append(f"--- a/{f.filename}\n+++ b/{f.filename}\n{patch}")
            included_count += 1

        diff_text = "\n\n".join(diff_parts) if diff_parts else "(No reviewable changes found)"

        return DiffResult(
            diff_text=diff_text,
            language=language,
            total_lines=total_lines,
            file_count=included_count,
            skipped_files=skipped_count,
            is_large_pr=(total_lines > LARGE_PR_LINE_THRESHOLD),
        )

    def post_review(
        self,
        repo_name: str,
        pr_number: int,
        review_body: str,
        inline_comments: list[dict],
    ) -> None:
        """
        Post a GitHub Pull Request Review with optional inline comments.

        inline_comments items: {"path": str, "line": int, "body": str}
        """
        repo, pr = self._get_repo_and_pr(repo_name, pr_number)
        commit = repo.get_commit(pr.head.sha)

        # Build pull_request_review_comments list (filter out items with null lines)
        valid_comments = []
        for c in inline_comments:
            if c.get("line") is not None:
                valid_comments.append(
                    {
                        "path": c["path"],
                        "line": int(c["line"]),
                        "body": c["body"],
                        "side": "RIGHT",
                    }
                )

        try:
            pr.create_review(
                commit=commit,
                body=review_body,
                event="COMMENT",
                comments=valid_comments,
            )
            logger.info(
                "Posted review with %d inline comments on PR #%d",
                len(valid_comments),
                pr_number,
            )
        except GithubException as exc:
            # GitHub rejects inline comments if the line isn't in the diff;
            # fall back to review without inline comments.
            logger.warning(
                "Inline comments failed (%s). Retrying without inline comments.", exc
            )
            pr.create_review(commit=commit, body=review_body, event="COMMENT")

    def post_fallback_comment(self, repo_name: str, pr_number: int, message: str) -> None:
        """Post a plain issue comment when the review pipeline fails."""
        _, pr = self._get_repo_and_pr(repo_name, pr_number)
        pr.create_issue_comment(message)
        logger.info("Posted fallback comment on PR #%d", pr_number)
