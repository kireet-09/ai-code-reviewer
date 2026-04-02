# 🤖 AI Code Reviewer

![AI Code Review](https://img.shields.io/badge/AI%20Code%20Review-passing-brightgreen)
![Python](https://img.shields.io/badge/python-3.11-blue)
![Claude](https://img.shields.io/badge/Powered%20by-Claude%20Opus-orange)
![License](https://img.shields.io/badge/license-MIT-green)

> **Automated, AI-powered pull request reviews using Anthropic Claude — right inside your GitHub workflow.**

AI Code Reviewer is a GitHub Action that triggers on every pull request, fetches the diff, and posts a thorough, structured code review with inline comments directly on the PR. It detects the primary language (Python, Java, JavaScript) and applies language-specific review criteria automatically.

---

## 📸 Example Review

> *Screenshot — Review comment posted on a pull request by the AI Code Reviewer.*

![Example Review Screenshot](https://placehold.co/900x500/1a1a2e/ffffff?text=AI+Code+Review+%E2%80%94+Example+PR+Comment)

---

## ✨ Features

| Feature | Details |
|---|---|
| 🔴🟡🟢 Severity labels | Critical bugs, warnings, and suggestions clearly flagged |
| 💬 Inline PR comments | Issues placed on the exact diff line (GitHub Review API) |
| 🌐 Language-aware | Tailored criteria for Python, Java, and JavaScript |
| 📏 Large PR guard | Auto-warns and skips review when PR > 500 lines |
| 🛡️ Error-safe | Posts a fallback comment instead of silently failing |
| ⚡ Fast | Caps at 10 files / 5000 chars per file for speed |

---

## 🚀 Installation

### Step 1 — Copy the workflow file

Copy `.github/workflows/code_review.yml` into **your target repository** at the same path:

```
your-repo/
└── .github/
    └── workflows/
        └── code_review.yml   ← copy this file
```

Also copy the entire `reviewer/` package and `requirements.txt` to your repository root.

Alternatively, clone this repository and use it as a template.

### Step 2 — Add the Anthropic API key secret

1. Go to your repository on GitHub.
2. Navigate to **Settings → Secrets and variables → Actions**.
3. Click **New repository secret**.
4. Name: `ANTHROPIC_API_KEY`
5. Value: Your Anthropic API key from [console.anthropic.com](https://console.anthropic.com).

> **Note:** `GITHUB_TOKEN` is provided automatically by GitHub — you do not need to add it.

### Step 3 — Open a pull request

That's it! The next time a PR is opened or updated, the **AI Code Review** workflow will run automatically and post its findings directly on the pull request.

---

## 🔧 Configuration Reference

All configuration is done via environment variables set in the workflow file.

| Variable | Source | Description |
|---|---|---|
| `GITHUB_TOKEN` | Auto-provided | GitHub API authentication |
| `ANTHROPIC_API_KEY` | Repository secret | Anthropic Claude API key |
| `GITHUB_REPOSITORY` | Auto-provided | `owner/repo` string |
| `PR_NUMBER` | Auto-provided | Pull request number |

### Tunable constants (in source)

| Constant | Default | File | Description |
|---|---|---|---|
| `MAX_FILES` | `10` | `github_client.py` | Max files reviewed per PR |
| `MAX_CHARS_PER_FILE` | `5000` | `github_client.py` | Max diff chars per file |
| `LARGE_PR_LINE_THRESHOLD` | `500` | `github_client.py` | Lines threshold for large PR warning |
| `MODEL_ID` | `claude-opus-4-6` | `ai_client.py` | Claude model to use |

---

## 📂 Project Structure

```
ai-code-reviewer/
├── .github/
│   └── workflows/
│       └── code_review.yml      # GitHub Actions workflow
├── reviewer/
│   ├── __init__.py
│   ├── main.py                  # Orchestration entry point
│   ├── github_client.py         # PyGithub wrapper
│   ├── ai_client.py             # Anthropic Claude wrapper
│   └── prompts.py               # Language-aware prompt templates
├── tests/
│   ├── __init__.py
│   └── test_reviewer.py         # Unit tests (no API calls)
├── requirements.txt
└── README.md
```

---

## 🧪 Running Tests Locally

```bash
# Install dependencies
pip install -r requirements.txt

# Run the test suite
python -m pytest tests/test_reviewer.py -v
```

All tests use `unittest.mock` — no real API credentials are required.

---

## 📋 Review Output Format

Each AI review contains:

1. **📋 Summary** — 2-3 sentences describing what the PR does
2. **🔍 Issues Found** — Severity-labelled issues with file/line location
   - 🔴 **Critical** — Bugs, security vulnerabilities, data loss risks
   - 🟡 **Warning** — Performance, maintainability, bad practices
   - 🟢 **Suggestion** — Style, readability, minor improvements
3. **👍 What's Good** — Positive feedback on code quality

---

## 🤝 GitHub Marketplace

This action is designed to be published to the [GitHub Marketplace](https://github.com/marketplace/actions). To publish:

1. Create a public repository from this project.
2. Add an `action.yml` at the root with the action metadata.
3. Tag a release (e.g., `v1.0.0`).
4. Submit via **GitHub → Your repository → About → Marketplace**.

---

## 📄 License

MIT License — see [LICENSE](LICENSE) for details.

---

## 🙏 Acknowledgements

- [Anthropic](https://anthropic.com) for Claude
- [PyGithub](https://pygithub.readthedocs.io) for the GitHub API client
- [GitHub Actions](https://github.com/features/actions) for the automation platform
