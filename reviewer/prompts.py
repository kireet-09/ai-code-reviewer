"""
Prompt templates for the AI Code Reviewer.
Builds language-aware system + user prompts for Claude.
"""

LANGUAGE_CRITERIA = {
    "python": """
- PEP 8 style compliance (naming conventions, line length, imports)
- Type hints usage and correctness
- Exception handling (bare `except`, broad `Exception` catches)
- Resource management (context managers, file/connection cleanup)
- Mutable default arguments anti-pattern
- Use of `is` vs `==` for comparisons
- Potential issues with global state or singletons
""",
    "javascript": """
- Use of `var` vs `let`/`const`
- Unhandled promise rejections and missing `await`
- Prototype pollution risks
- `==` vs `===` strict equality
- XSS risks (innerHTML, dangerouslySetInnerHTML)
- Excessive re-renders in React components
- Missing error boundaries or try/catch in async functions
""",
    "java": """
- Null pointer dereference risks
- Unclosed streams, connections, or resources
- Thread safety and synchronization issues
- Overriding `equals()` without `hashCode()`
- Raw type usage instead of generics
- Catching checked exceptions and swallowing them silently
- Improper use of `static` fields or mutable statics
""",
    "generic": """
- Logic errors and off-by-one mistakes
- Hard-coded credentials or secrets
- Insufficient input validation
- Missing error handling
- Dead code or unreachable branches
- Performance anti-patterns
""",
}

SYSTEM_PROMPT = """You are an expert code reviewer. Your job is to review pull request diffs and produce structured, actionable feedback in valid JSON.

Your response MUST be a single JSON object with NO markdown fences, NO extra text — just the raw JSON.

JSON structure:
{
  "summary": "2-3 sentence description of what the PR does",
  "issues": [
    {
      "severity": "critical" | "warning" | "suggestion",
      "file": "path/to/file.py",
      "line": 42,
      "title": "Short issue title",
      "body": "Detailed explanation with suggested fix"
    }
  ],
  "positives": [
    "Concise positive observation about the code quality"
  ]
}

Rules:
- severity "critical"    → 🔴 bugs, security vulnerabilities, data loss risks
- severity "warning"     → 🟡 performance problems, bad practices, maintainability concerns
- severity "suggestion"  → 🟢 style, readability, minor improvements
- If a file/line cannot be determined, set "file" to the best-guess filename and "line" to null.
- Include at least one positive observation even for low-quality PRs.
- Keep each issue body under 300 characters.
- Respond ONLY with the JSON object."""


def build_review_prompt(diff: str, language: str) -> tuple[str, str]:
    """
    Returns (system_prompt, user_prompt) for the Claude API call.

    Args:
        diff: The unified diff text of the PR.
        language: Detected language ('python', 'javascript', 'java', 'generic').

    Returns:
        A tuple of (system_prompt, user_prompt).
    """
    criteria = LANGUAGE_CRITERIA.get(language, LANGUAGE_CRITERIA["generic"])

    system = SYSTEM_PROMPT + f"\n\nLanguage-specific review criteria for {language.upper()}:{criteria}"

    user = f"""Review the following pull request diff and produce your JSON response.

=== DIFF START ===
{diff}
=== DIFF END ===

Remember: respond ONLY with the JSON object."""

    return system, user
