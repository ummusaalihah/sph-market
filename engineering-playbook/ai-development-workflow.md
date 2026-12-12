# AI-assisted development

Human-directed, AI-assisted, test-verified. The engineer owns requirements, decisions, acceptance and release.

## Tool allocation
| Tool | Default use |
|---|---|
| ChatGPT Plus | Learning, reasoning, task design, targeted review |
| Codex Desktop | Bounded repository-wide changes, test execution, investigation |
| Copilot in VS Code | Inline completion and small contextual edits |
| Local terminal | Inspect, reproduce, test, lint, Git |

Use the available 5-hour/weekly Codex limits and 200 monthly Copilot credits as reported by the user; actual consumption and resets must be checked in the tools. Do not assume a credit equals a prompt. No need to exhaust one tool first. Prefer local commands and ordinary completion for routine work; reserve higher-cost agent runs for tasks that benefit from them. Track actual usage and adjust. Avoid sending identical tasks to multiple agents.

## Delegation
L1: AI explains; human implements. L2: collaborative implementation. L3: AI implements; human reviews/tests. L4: AI handles low-risk routine work; human approves resulting changes. Use L1/L2 for unfamiliar or sensitive logic, L3 for established patterns, L4 for low-risk documentation. Never delegate final financial/security acceptance.

## Context and prompts
Keep concise permanent instructions in AGENTS.md and Copilot instructions. Link relevant specifications, files, acceptance criteria and exact errors; avoid whole-repo dumps. Reuse a session for related work, start fresh for unrelated work or stale context. Persist decisions in files, not chat alone. Define allowed changes and exclusions. Ask for a summary, changed files, tests run and unresolved issues.

## Safety and review
Before agent changes: inspect git status and create a safe checkpoint without discarding human changes. After: inspect git status, git diff --stat, git diff, staged diff and new files. Review correctness, architecture, security, integrity, concurrency, failures, performance, tests and maintainability. Run tests locally. No secrets or production data in prompts. Approved tests cannot be changed without explicit human authorization; never skip or weaken tests to pass.

## Debugging
Reproduce → collect traceback/logs → isolate → identify root cause → smallest fix → rerun failing and regression tests. If repeated AI attempts do not progress, stop delegation and investigate personally. Revert only understood changes, preserving unrelated work. Ask for diagnosis before edits when uncertain.

## Example prompt
Implement only asynchronous session creation and cleanup following the relevant architecture section. Do not add auth or change approved tests. Run the specified tests, report actual results and explain lifecycle decisions. Stop and report blockers rather than broadening scope.
