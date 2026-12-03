---
name: Task
about: One self-contained piece of work (a new session should be able to do it from this alone)
title: ""
labels: []
---

## Why
Plain-English motivation: what problem this solves, and why it matters.

## What to do
Concrete steps, files and approach. Cite papers or docs with links.

## Done means
- [ ] Checkable outcome, including tests.
- [ ] CI is green on the PR; link the run and quote the key output (Q# tests included).

## Depends on
Issue numbers, or "Nothing. Start here."

---
**Before you start:** read [How this is built](https://github.com/ctsquire/quantum-reality-checks#how-this-is-built) in the README. Those rules apply to every issue: tests alongside code, Q# actually run in GitHub Actions (quote the log), plain English, honest limits, pinned versions.
**Workflow:** branch `issue-<number>-<short-name>`, open a PR with `Closes #<number>`, link the passing Actions run and paste the key output. Leave merging to Callum.
