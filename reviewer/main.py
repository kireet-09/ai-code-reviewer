"""
main.py — Entry point for the AI Code Reviewer GitHub Action.

Orchestrates:
  1. Read environment configuration
  2. Fetch PR diff via GitHub API
  3. Check PR size limit
  4. Send diff to Claude for review
  5. Format and post the review back to the PR

On any unhandled error, posts a fallback comment instead of silently failing.
"""

import logging
import os
import sys
import textwrap
import traceback

from reviewer.ai_client import AIClient, ReviewResult, SEVERITY_EMOJI
from reviewer.github_client import GitHubClient, DiffResult

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger(__name__)

LARGE_PR_MESSAGE = (
    "⚠️ **This PR is too large — consider splitting it.**\n\n"
    "This PR exceeds 500 changed lines. Large PRs are harder to review thoroughly "
    "and increase the risk of missed bugs. Please consider breaking it into smaller, "
    "focused pull requests.\n\n"
    "_AI Code Review was not performed for this PR._"
)

FALLBACK_MESSAGE_TEMPLATE = textwrap.dedent("""\
    ## 🤖 AI Code Review — Error

    The AI Code Review workflow encountered an error and could not complete the review.

    **Error:** `{error}`

    Please check the [workflow logs]({logs_url}) for details, or re-run the workflow.

    ---
    *If this error persists, verify that `ANTHROPIC_API_KEY` is set in your repository secrets.*
""")


def _build_review_body(result: ReviewResult, diff_result: DiffResult, language: str) -> str:
    """Format the Claude review result into a Markdown PR review body."""
    lines: list[str] = []

    # Header
    lang_display = language.capitalize() if language != "generic" else "Multi-language"
    lines.append(f"## 🤖 AI Code Review — {lang_display}")
    lines.append("")

    # Summary
    lines.append("### 📋 Summary")
    lines.append(result.summary)
    lines.append("")

    # Stats
    lines.append(
        f"*Reviewed {diff_result.file_count} file(s) · "
        f"{diff_result.total_lines} line(s) changed"
        + (f" · {diff_result.skipped_files} file(s) skipped" if diff_result.skipped_files else "")
        + "*"
    )
    lines.append("")

    # Issues
    if result.issues:
        lines.append("### 🔍 Issues Found")
        lines.append("")
        for issue in result.issues:
            emoji_label = SEVERITY_EMOJI.get(issue.severity, "🟢 **Suggestion**")
            location = f"`{issue.file}`"
            if issue.line is not None:
                location += f" line {issue.line}"
            lines.append(f"#### {emoji_label} — {issue.title}")
            lines.append(f"**Location:** {location}")
            lines.append("")
            lines.append(issue.body)
            lines.append("")
    else:
        lines.append("### ✅ No Issues Found")
        lines.append("Great job! No significant issues were detected in this PR.")
        lines.append("")

    # Positives
    if result.positives:
        lines.append("### 👍 What's Good")
        for positive in result.positives:
            lines.append(f"- {positive}")
        lines.append("")

    # Footer
    lines.append("---")
    lines.append(
        "_Review powered by [AI Code Reviewer](https://github.com/marketplace) "
        "using Claude. Results may not be exhaustive — always apply human judgment._"
    )

    return "\n".join(lines)


def _build_inline_comments(result: ReviewResult) -> list[dict]:
    """Convert ReviewIssue list into GitHub inline comment dicts."""
    comments = []
    for issue in result.issues:
        if issue.line is None:
            continue  # can't place inline comment without a line number
        emoji_label = SEVERITY_EMOJI.get(issue.severity, "🟢 **Suggestion**")
        body = f"{emoji_label} **{issue.title}**\n\n{issue.body}"
        comments.append({"path": issue.file, "line": issue.line, "body": body})
    return comments


def main() -> None:
    # ── Read environment ────────────────────────────────────────────────────
    github_token = os.environ.get("GITHUB_TOKEN")
    anthropic_key = os.environ.get("ANTHROPIC_API_KEY")
    repo_name = os.environ.get("GITHUB_REPOSITORY")
    pr_number_str = os.environ.get("PR_NUMBER")
    server_url = os.environ.get("GITHUB_SERVER_URL", "https://github.com")
    run_id = os.environ.get("GITHUB_RUN_ID", "")

    missing = [
        name
        for name, val in [
            ("GITHUB_TOKEN", github_token),
            ("ANTHROPIC_API_KEY", anthropic_key),
            ("GITHUB_REPOSITORY", repo_name),
            ("PR_NUMBER", pr_number_str),
        ]
        if not val
    ]
    if missing:
        logger.error("Missing required environment variables: %s", ", ".join(missing))
        sys.exit(1)

    pr_number = int(pr_number_str)  # type: ignore[arg-type]
    logs_url = f"{server_url}/{repo_name}/actions/runs/{run_id}"

    gh_client = GitHubClient(token=github_token)  # type: ignore[arg-type]

    try:
        # ── Fetch diff ──────────────────────────────────────────────────────
        logger.info("Fetching diff for %s PR #%d …", repo_name, pr_number)
        diff_result: DiffResult = gh_client.get_pr_diff(repo_name, pr_number)  # type: ignore[arg-type]

        # ── Large PR guard ──────────────────────────────────────────────────
        if diff_result.is_large_pr:
            logger.warning(
                "PR #%d exceeds %d lines (%d). Posting size warning.",
                pr_number,
                500,
                diff_result.total_lines,
            )
            gh_client.post_fallback_comment(repo_name, pr_number, LARGE_PR_MESSAGE)  # type: ignore[arg-type]
            return

        logger.info(
            "Diff fetched — %d file(s), %d line(s), language: %s",
            diff_result.file_count,
            diff_result.total_lines,
            diff_result.language,
        )

        # ── AI Review ───────────────────────────────────────────────────────
        ai_client = AIClient(api_key=anthropic_key)  # type: ignore[arg-type]
        logger.info("Sending diff to Claude for review …")
        review_result: ReviewResult = ai_client.review_diff(
            diff_text=diff_result.diff_text,
            language=diff_result.language,
        )

        # ── Format & post review ────────────────────────────────────────────
        review_body = _build_review_body(review_result, diff_result, diff_result.language)
        inline_comments = _build_inline_comments(review_result)

        logger.info(
            "Posting review — %d issue(s), %d inline comment(s) …",
            len(review_result.issues),
            len(inline_comments),
        )
        gh_client.post_review(
            repo_name=repo_name,  # type: ignore[arg-type]
            pr_number=pr_number,
            review_body=review_body,
            inline_comments=inline_comments,
        )
        logger.info("Review posted successfully.")

    except Exception as exc:  # noqa: BLE001
        logger.error("Unhandled error: %s\n%s", exc, traceback.format_exc())
        error_msg = FALLBACK_MESSAGE_TEMPLATE.format(
            error=str(exc)[:300],
            logs_url=logs_url,
        )
        try:
            gh_client.post_fallback_comment(repo_name, pr_number, error_msg)  # type: ignore[arg-type]
        except Exception as post_exc:  # noqa: BLE001
            logger.error("Failed to post fallback comment: %s", post_exc)
        sys.exit(1)


if __name__ == "__main__":
    main()
