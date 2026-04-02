"""
Anthropic Claude API client for the AI Code Reviewer.
Sends PR diffs to Claude and parses structured review output.
"""

import json
import logging
import re
from dataclasses import dataclass, field
from typing import Optional

import anthropic

from reviewer.prompts import build_review_prompt

logger = logging.getLogger(__name__)

MODEL_ID = "claude-opus-4-6"
MAX_TOKENS = 4096


@dataclass
class ReviewIssue:
    severity: str          # "critical" | "warning" | "suggestion"
    file: str
    line: Optional[int]
    title: str
    body: str


@dataclass
class ReviewResult:
    summary: str
    issues: list[ReviewIssue] = field(default_factory=list)
    positives: list[str] = field(default_factory=list)
    raw: str = ""


SEVERITY_EMOJI = {
    "critical": "🔴 **Critical**",
    "warning": "🟡 **Warning**",
    "suggestion": "🟢 **Suggestion**",
}


def _parse_response(raw: str) -> ReviewResult:
    """
    Parse Claude's JSON response into a ReviewResult.

    Attempts to extract a JSON object even if surrounding text exists.
    Falls back gracefully if parsing fails.
    """
    # Strip markdown fences if present
    cleaned = re.sub(r"^```(?:json)?\s*", "", raw.strip(), flags=re.MULTILINE)
    cleaned = re.sub(r"\s*```$", "", cleaned.strip(), flags=re.MULTILINE)

    try:
        data = json.loads(cleaned)
    except json.JSONDecodeError:
        # Try to extract the first JSON object from the response
        match = re.search(r"\{.*\}", raw, re.DOTALL)
        if match:
            try:
                data = json.loads(match.group())
            except json.JSONDecodeError:
                logger.error("Could not parse JSON from Claude response.")
                return ReviewResult(
                    summary="⚠️ Could not parse structured review from AI response.",
                    raw=raw,
                )
        else:
            logger.error("No JSON object found in Claude response.")
            return ReviewResult(
                summary="⚠️ Could not parse structured review from AI response.",
                raw=raw,
            )

    issues = []
    for item in data.get("issues", []):
        try:
            issues.append(
                ReviewIssue(
                    severity=str(item.get("severity", "suggestion")).lower(),
                    file=str(item.get("file", "unknown")),
                    line=int(item["line"]) if item.get("line") is not None else None,
                    title=str(item.get("title", "Issue")),
                    body=str(item.get("body", "")),
                )
            )
        except (TypeError, ValueError) as exc:
            logger.warning("Skipping malformed issue entry: %s — %s", item, exc)

    return ReviewResult(
        summary=data.get("summary", ""),
        issues=issues,
        positives=data.get("positives", []),
        raw=raw,
    )


class AIClient:
    """Wraps the Anthropic SDK for PR diff reviews."""

    def __init__(self, api_key: str) -> None:
        self._client = anthropic.Anthropic(api_key=api_key)

    def review_diff(self, diff_text: str, language: str) -> ReviewResult:
        """
        Send the diff to Claude and parse the structured review response.

        Args:
            diff_text: The unified diff of the PR.
            language: Detected primary language of the PR.

        Returns:
            A ReviewResult with parsed issues, positives, and summary.
        """
        system_prompt, user_prompt = build_review_prompt(diff_text, language)

        logger.info(
            "Sending diff to Claude (%s) — language: %s, diff length: %d chars",
            MODEL_ID,
            language,
            len(diff_text),
        )

        message = self._client.messages.create(
            model=MODEL_ID,
            max_tokens=MAX_TOKENS,
            system=system_prompt,
            messages=[{"role": "user", "content": user_prompt}],
        )

        raw = message.content[0].text
        logger.debug("Raw Claude response: %s", raw[:500])

        return _parse_response(raw)
