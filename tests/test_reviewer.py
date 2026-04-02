"""
Unit tests for the AI Code Reviewer.
Uses unittest.mock — no real API calls are made.
"""

import json
import os
import sys
import unittest
from unittest.mock import MagicMock, patch, PropertyMock

# Ensure the project root is on the path
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from reviewer.ai_client import AIClient, ReviewResult, ReviewIssue, _parse_response
from reviewer.github_client import GitHubClient, DiffResult, LARGE_PR_LINE_THRESHOLD


# ─────────────────────────────────────────────────────────────
# Helpers
# ─────────────────────────────────────────────────────────────

def _make_mock_file(filename: str, patch_text: str = "+line\n" * 10, binary: bool = False):
    """Build a mock GitHub PullRequestFile-like object."""
    f = MagicMock()
    f.filename = filename
    f.patch = None if binary else patch_text
    return f


VALID_CLAUDE_RESPONSE = json.dumps({
    "summary": "This PR adds a new user authentication module.",
    "issues": [
        {
            "severity": "critical",
            "file": "auth/login.py",
            "line": 42,
            "title": "SQL Injection risk",
            "body": "User input is interpolated directly into SQL query.",
        },
        {
            "severity": "warning",
            "file": "auth/login.py",
            "line": None,
            "title": "Bare except clause",
            "body": "Using bare `except:` swallows all exceptions.",
        },
    ],
    "positives": [
        "Good use of context managers for database connections.",
        "Comprehensive docstrings on public methods.",
    ],
})


# ─────────────────────────────────────────────────────────────
# TestParseResponse
# ─────────────────────────────────────────────────────────────

class TestParseResponse(unittest.TestCase):
    """Tests for the JSON response parser in ai_client."""

    def test_valid_json_parses_correctly(self):
        result = _parse_response(VALID_CLAUDE_RESPONSE)
        self.assertEqual(result.summary, "This PR adds a new user authentication module.")
        self.assertEqual(len(result.issues), 2)
        self.assertEqual(result.issues[0].severity, "critical")
        self.assertEqual(result.issues[0].line, 42)
        self.assertIsNone(result.issues[1].line)
        self.assertEqual(len(result.positives), 2)

    def test_json_inside_markdown_fences(self):
        """Claude sometimes wraps JSON in ```json blocks."""
        fenced = f"```json\n{VALID_CLAUDE_RESPONSE}\n```"
        result = _parse_response(fenced)
        self.assertEqual(len(result.issues), 2)

    def test_malformed_json_returns_fallback(self):
        result = _parse_response("This is not JSON at all!")
        self.assertIn("Could not parse", result.summary)
        self.assertEqual(result.issues, [])

    def test_partial_json_with_embedded_object(self):
        """Embedded JSON object should be extracted via regex fallback."""
        embedded = f'Some preamble text.\n{VALID_CLAUDE_RESPONSE}\nSome trailing text.'
        result = _parse_response(embedded)
        self.assertEqual(len(result.issues), 2)

    def test_malformed_issue_entry_is_skipped(self):
        bad_response = json.dumps({
            "summary": "Test",
            "issues": [
                {"severity": "critical", "file": "x.py", "line": "not-an-int", "title": "T", "body": "B"},
                {"severity": "warning", "file": "y.py", "line": 5, "title": "OK", "body": "Fine"},
            ],
            "positives": [],
        })
        result = _parse_response(bad_response)
        # The entry with line="not-an-int" should be skipped; the valid one kept
        self.assertEqual(len(result.issues), 1)
        self.assertEqual(result.issues[0].line, 5)


# ─────────────────────────────────────────────────────────────
# TestGitHubClient
# ─────────────────────────────────────────────────────────────

class TestGitHubClient(unittest.TestCase):
    """Tests for GitHubClient diff fetching and language detection."""

    def _make_client(self):
        with patch("reviewer.github_client.Github"):
            return GitHubClient(token="fake-token")

    def test_language_detection_python(self):
        client = self._make_client()
        lang = client.detect_language(["src/main.py", "utils/helper.py", "README.md"])
        self.assertEqual(lang, "python")

    def test_language_detection_javascript(self):
        client = self._make_client()
        lang = client.detect_language(["app.js", "components/Button.tsx", "styles.css"])
        self.assertEqual(lang, "javascript")

    def test_language_detection_java(self):
        client = self._make_client()
        lang = client.detect_language(["Main.java", "Service.java", "build.gradle"])
        self.assertEqual(lang, "java")

    def test_language_detection_generic_fallback(self):
        client = self._make_client()
        lang = client.detect_language(["README.md", "Makefile", ".gitignore"])
        self.assertEqual(lang, "generic")

    def test_binary_file_skipped(self):
        client = self._make_client()
        self.assertTrue(client._is_binary("image.png"))
        self.assertTrue(client._is_binary("archive.zip"))
        self.assertTrue(client._is_binary("binary.exe"))
        self.assertFalse(client._is_binary("script.py"))

    def test_get_pr_diff_skips_binary_files(self):
        client = self._make_client()

        mock_files = [
            _make_mock_file("script.py", patch_text="+hello\n"),
            _make_mock_file("logo.png", binary=True),
        ]

        mock_pr = MagicMock()
        mock_pr.get_files.return_value = mock_files
        mock_pr.head.sha = "abc123"

        mock_repo = MagicMock()
        mock_repo.get_pull.return_value = mock_pr

        client._gh.get_repo = MagicMock(return_value=mock_repo)

        result = client.get_pr_diff("owner/repo", 1)

        self.assertIn("script.py", result.diff_text)
        self.assertNotIn("logo.png", result.diff_text)
        self.assertEqual(result.skipped_files, 1)
        self.assertEqual(result.file_count, 1)

    def test_get_pr_diff_caps_at_max_files(self):
        client = self._make_client()

        # Create 15 Python files (exceeds MAX_FILES=10)
        mock_files = [_make_mock_file(f"file_{i}.py") for i in range(15)]

        mock_pr = MagicMock()
        mock_pr.get_files.return_value = mock_files
        mock_pr.head.sha = "abc123"

        mock_repo = MagicMock()
        mock_repo.get_pull.return_value = mock_pr
        client._gh.get_repo = MagicMock(return_value=mock_repo)

        result = client.get_pr_diff("owner/repo", 1)
        self.assertLessEqual(result.file_count, 10)

    def test_large_pr_flag(self):
        client = self._make_client()

        big_patch = "+line\n" * (LARGE_PR_LINE_THRESHOLD + 10)
        mock_files = [_make_mock_file("big.py", patch_text=big_patch)]

        mock_pr = MagicMock()
        mock_pr.get_files.return_value = mock_files
        mock_pr.head.sha = "abc123"

        mock_repo = MagicMock()
        mock_repo.get_pull.return_value = mock_pr
        client._gh.get_repo = MagicMock(return_value=mock_repo)

        result = client.get_pr_diff("owner/repo", 1)
        self.assertTrue(result.is_large_pr)

    def test_diff_truncated_per_file(self):
        client = self._make_client()

        # 6000 char patch — should be truncated to 5000
        big_patch = "+" + "x" * 5999
        mock_files = [_make_mock_file("long.py", patch_text=big_patch)]

        mock_pr = MagicMock()
        mock_pr.get_files.return_value = mock_files
        mock_pr.head.sha = "abc123"

        mock_repo = MagicMock()
        mock_repo.get_pull.return_value = mock_pr
        client._gh.get_repo = MagicMock(return_value=mock_repo)

        result = client.get_pr_diff("owner/repo", 1)
        self.assertIn("truncated", result.diff_text)


# ─────────────────────────────────────────────────────────────
# TestAIClient
# ─────────────────────────────────────────────────────────────

class TestAIClient(unittest.TestCase):
    """Tests for AIClient review_diff method."""

    def _make_client(self):
        with patch("reviewer.ai_client.anthropic.Anthropic"):
            return AIClient(api_key="fake-key")

    def test_review_diff_returns_parsed_result(self):
        client = self._make_client()

        mock_content = MagicMock()
        mock_content.text = VALID_CLAUDE_RESPONSE
        mock_message = MagicMock()
        mock_message.content = [mock_content]

        client._client.messages.create = MagicMock(return_value=mock_message)

        result = client.review_diff("diff text", "python")

        self.assertIsInstance(result, ReviewResult)
        self.assertEqual(len(result.issues), 2)
        self.assertEqual(result.issues[0].severity, "critical")

    def test_review_diff_handles_malformed_response(self):
        client = self._make_client()

        mock_content = MagicMock()
        mock_content.text = "Sorry, I cannot review this diff."
        mock_message = MagicMock()
        mock_message.content = [mock_content]

        client._client.messages.create = MagicMock(return_value=mock_message)

        result = client.review_diff("diff text", "java")
        self.assertIn("Could not parse", result.summary)


# ─────────────────────────────────────────────────────────────
# TestMain (orchestration)
# ─────────────────────────────────────────────────────────────

class TestMain(unittest.TestCase):
    """Integration-style tests for main.py logic with mocked clients."""

    def _base_env(self):
        return {
            "GITHUB_TOKEN": "fake-gh-token",
            "ANTHROPIC_API_KEY": "fake-ai-key",
            "GITHUB_REPOSITORY": "owner/repo",
            "PR_NUMBER": "7",
            "GITHUB_SERVER_URL": "https://github.com",
            "GITHUB_RUN_ID": "99999",
        }

    @patch("reviewer.main.AIClient")
    @patch("reviewer.main.GitHubClient")
    def test_large_pr_posts_warning_and_returns(self, MockGH, MockAI):
        mock_gh = MockGH.return_value
        mock_gh.get_pr_diff.return_value = DiffResult(
            diff_text="big diff",
            language="python",
            total_lines=600,
            file_count=5,
            skipped_files=0,
            is_large_pr=True,
        )

        with patch.dict(os.environ, self._base_env()):
            from reviewer import main as main_module
            main_module.main()

        mock_gh.post_fallback_comment.assert_called_once()
        call_args = mock_gh.post_fallback_comment.call_args
        self.assertIn("too large", call_args[0][2])
        MockAI.return_value.review_diff.assert_not_called()

    @patch("reviewer.main.AIClient")
    @patch("reviewer.main.GitHubClient")
    def test_normal_pr_posts_review(self, MockGH, MockAI):
        mock_gh = MockGH.return_value
        mock_gh.get_pr_diff.return_value = DiffResult(
            diff_text="small diff",
            language="python",
            total_lines=50,
            file_count=2,
            skipped_files=0,
            is_large_pr=False,
        )

        mock_ai = MockAI.return_value
        mock_ai.review_diff.return_value = ReviewResult(
            summary="Adds login feature.",
            issues=[
                ReviewIssue(
                    severity="warning",
                    file="auth.py",
                    line=10,
                    title="Bare except",
                    body="Avoid bare except.",
                )
            ],
            positives=["Well structured code."],
        )

        with patch.dict(os.environ, self._base_env()):
            from reviewer import main as main_module
            main_module.main()

        mock_gh.post_review.assert_called_once()
        review_body = mock_gh.post_review.call_args[1]["review_body"]
        self.assertIn("Adds login feature.", review_body)
        self.assertIn("🟡", review_body)

    @patch("reviewer.main.AIClient")
    @patch("reviewer.main.GitHubClient")
    def test_api_error_posts_fallback_comment(self, MockGH, MockAI):
        mock_gh = MockGH.return_value
        mock_gh.get_pr_diff.side_effect = RuntimeError("Network error")

        with patch.dict(os.environ, self._base_env()):
            from reviewer import main as main_module
            with self.assertRaises(SystemExit) as cm:
                main_module.main()
            self.assertEqual(cm.exception.code, 1)

        mock_gh.post_fallback_comment.assert_called_once()
        call_args = mock_gh.post_fallback_comment.call_args
        self.assertIn("Network error", call_args[0][2])

    def test_missing_env_vars_exits_with_code_1(self):
        clean_env = {k: v for k, v in os.environ.items()
                     if k not in {"GITHUB_TOKEN", "ANTHROPIC_API_KEY", "GITHUB_REPOSITORY", "PR_NUMBER"}}
        with patch.dict(os.environ, clean_env, clear=True):
            from reviewer import main as main_module
            with self.assertRaises(SystemExit) as cm:
                main_module.main()
            self.assertEqual(cm.exception.code, 1)


if __name__ == "__main__":
    unittest.main()
