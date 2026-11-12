<!-- CODEGRAPH_START -->
## CodeGraph first

Use CodeGraph before searching or reading application source to locate symbols,
trace behavior, assess impact, or prepare an edit.

1. Identify the specific project root. If its `.codegraph/` index is missing,
   run `codegraph init --yes <project-root>`. The user authorizes local indexing
   of coding projects; initialize the project itself, not the home directory or
   a parent containing unrelated projects. Respect project excludes and user opt-outs.
2. Use MCP `codegraph_explore` with the absolute `projectPath`; discover the
   deferred tool if needed. Without MCP, run `codegraph explore "<question or symbols>"`
   from that root. A missing MCP tool is a reason to use the CLI.
3. If results are stale, run `codegraph sync <project-root>` and retry.
   After changing source, sync before querying the changed code again.
4. Use `rg` or direct source reads for gaps only after a relevant CodeGraph
   query and one targeted retry or sync fail to answer the question. State the
   actual failure or missing coverage. A missing index alone calls for initialization.

Configuration, instructions, logs, and command output may be inspected directly.
If permissions prevent indexing, request the required access; if CodeGraph remains
unavailable, report that limitation and continue with a scoped source inspection.
<!-- CODEGRAPH_END -->

# Repository Guidelines

## Project Structure & Module Organization

This workspace is an initial scaffold. It currently contains empty `.agents/`, `.aws/`, `.codex/`, and `.git/` directories. No application source, tests, assets, or dependency manifests exist yet; Git does not currently recognize it as an initialized repository.

When adding the first implementation, establish clear locations for source, tests, and assets, and document them here. Keep development tooling configuration separate from application code.

## Build, Test, and Development Commands

No build, test, or local development commands are configured. Add reproducible setup and execution instructions alongside the first implementation, using the chosen language's standard tooling.

Useful inspection commands:

- `ls -a`: inspect the workspace, including hidden directories.
- `git status --short`: review changes once Git is initialized.
- `git diff --check`: check patch whitespace once Git is initialized.

## Coding Style & Naming Conventions

No language, indentation standard, formatter, or linter has been selected. Adopt the chosen ecosystem's standard formatter and linter when introducing code, and document their commands. Use descriptive names and consistent indentation. Keep Markdown headings descriptive and examples executable.

## Testing Guidelines

No testing framework or coverage threshold exists. Include tests for new behavior when introducing executable code. Follow the selected framework's discovery and naming conventions, and document the exact test command before treating it as a contributor requirement.

## Commit & Pull Request Guidelines

There is no commit history from which to infer conventions. Recommended practice: use concise, imperative commit subjects, such as `Add initial application scaffold`.

Pull requests should explain the change, link related issues when applicable, and report validation performed. Include screenshots for visible interface changes.

## Security & Agent Instructions

Keep credentials, tokens, and local environment values out of version control, particularly under `.aws/`. Provide placeholder configuration examples when setup requires secrets.

Follow the CodeGraph-first workflow above. Current architecture and contributor commands are documented in `CLAUDE.md` and `docs/ONBOARDING.md`.
