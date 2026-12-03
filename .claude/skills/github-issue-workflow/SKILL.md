---
name: github-issue-workflow
description: How to work on Callum's GitHub projects - pick up one issue per session, build with tests and CI proof, raise a PR, then start a fresh session to review it. Use when asked to work on, review, or raise GitHub issues or PRs.
---

# GitHub issue workflow (implement → PR → independent review)

Callum (GitHub: `ctsquire`, UK, Europe/London time) runs his projects through GitHub issues.
**One session works on one issue.** Every PR is reviewed by a **different, fresh session** that
did not write the code. Callum merges; agents never do.

There are three roles. Work out which one you have from the request:

| Request looks like | Your role |
|---|---|
| "Work on owner/repo issue #N" | **Implementer**, section A |
| "Review PR #N in owner/repo" | **Reviewer**, section B |
| "Address the review on PR #N" | **Fixer**, section C |
| "Raise issues for …" / you found extra work | **Issue writer**, section D |

Always start by reading the repo's `CLAUDE.md` (or `AGENTS.md`) and following it. Where it
conflicts with this skill, the repo's own file wins.

---

## Session mechanics (cloud sessions)

These limits are real; plan around them instead of retrying:

- **Attach the repo first:** call `add_repo` (owner, repo, `access: "push"`), clone exactly as its
  result says (shallow, long timeout), then call `register_repo_root`. Don't pre-check with
  curl or `git ls-remote`.
- **Package installs are usually blocked** (`pip`, `npm`). Don't fake running code. **Push the
  branch and let GitHub Actions run it**, then read the result from the logs.
- **`gh` GraphQL is blocked; use REST via `gh api`.** Useful calls (`O/R` = owner/repo):
  - Issue: `gh api repos/O/R/issues/N` · comment: `gh api repos/O/R/issues/N/comments -f body=...`
  - Create issue: `gh api repos/O/R/issues -X POST --input issue.json`
    (`{"title","body","labels":[...]}`)
  - Open PR: `gh api repos/O/R/pulls -f title=... -f head=BRANCH -f base=main -f body=...`
  - PR diff: `gh api repos/O/R/pulls/N -H "Accept: application/vnd.github.diff"`
  - PR files: `gh api repos/O/R/pulls/N/files`
  - Review: `gh api repos/O/R/pulls/N/reviews -f event=COMMENT -f body=...`
    (always `COMMENT`: every session acts as `ctsquire`, and GitHub forbids approving or
    requesting changes on your own PR, so put the verdict in the text)
  - Runs: `gh api "repos/O/R/actions/runs?branch=BRANCH&per_page=5"` ·
    jobs: `gh api repos/O/R/actions/runs/RUN/jobs` ·
    logs: `gh api repos/O/R/actions/jobs/JOB/logs` (or `gh run view RUN --log` if it works)
- **Creating repos and changing repo settings** (archive, visibility, branch protection) are
  blocked from sessions. Ask Callum to do those and give him the exact clicks.
- Commit as `Callum Squire <20185899+ctsquire@users.noreply.github.com>` unless the repo says
  otherwise, and add the session's attribution trailer lines if the system provides them.
- Push with `git -c push.negotiate=true push -u origin BRANCH`.

---

## A. Implementer

1. **Read everything first:** `CLAUDE.md`, the whole issue, its "Depends on" list, and any linked
   issues or PRs. If a dependency is still open and the issue doesn't say you can start anyway,
   stop and tell Callum which dependency blocks it.
2. **Say you've started:** comment on the issue ("Picked up in a new session; branch
   `issue-N-short-name`").
3. **Branch:** `issue-<N>-<short-name>` from the latest `main`.
4. **Build with tests alongside the code**, not afterwards. Follow the repo's standards. For
   Callum's repos that usually means: unit tests for every unit, strict typing, linting and
   formatting clean, no skipped tests, and versions pinned.
5. **Prove it runs.** Push and watch the Actions run. If it fails, fix and push again. Done means
   a green run whose log shows the real tests executed, not "should work". Quote the key lines.
6. **Keep to the issue's scope.** Raise a new issue (section D) for anything extra.
7. **Open the PR** with this body:
   ```
   Closes #N

   ## What this does
   Plain-English summary (2–5 sentences).

   ## Evidence
   - Passing run: <link>
   - Key output (quoted from the log): ...

   ## "Done means" checklist (copied from the issue)
   - [x] item … (where the evidence is)
   - [ ] item not met, and why

   ## Limits and open questions
   What is simplified, assumed or still missing. Be honest.
   ```
8. **Request an independent review** by starting a fresh session (below). Then comment on the PR
   with "Independent review requested (scheduled task <name>)".
9. **Report to Callum:** PR link, what was proved, anything left open. Don't merge.

### Starting the review session

A review must come from a **new session with no memory of the build**. Create it as a one-off
scheduled task. The `create_trigger` tool may be deferred; load it with ToolSearch first.

- `name`: `Review PR #<N> – <repo>`
- `run_once_at`: about 3 minutes from now, written as local time with the zone, e.g.
  `2026-12-03T16:30:00[Europe/London]`
- `initiation`: `human_request` (Callum asked for this workflow)
- `requires_local_device`: false
- `prompt` (standalone, because the new session knows nothing):
  ```
  Review PR #<N> in <owner>/<repo> as an independent reviewer. You did not write this code.
  Use the github-issue-workflow skill, section B (Reviewer). The repo's CLAUDE.md applies.
  Post your findings as a PR review (event COMMENT) with a clear verdict line, then tell
  Callum the verdict and the PR link. Do not merge and do not push to the PR branch.
  ```
Tell Callum the scheduled task was created and whether its runs need his approval (the tool
result says so, as `permission_mode`). If no scheduling tool exists in the session, give Callum
the prompt above to paste into a new chat.

---

## B. Reviewer

You are checking someone else's work. **Don't fix it and don't push to the branch.**

1. Attach and clone the repo, then check out the PR branch read-only:
   `git fetch --depth=50 origin pull/<N>/head:pr-<N>`.
2. Read `CLAUDE.md`, the linked issue (especially "Done means"), the PR body and the full diff.
3. **Check the evidence yourself:**
   - Open the linked Actions run. Is it for the PR's latest commit? Is it green? In the log,
     did the tests really run (counts, no skips; for Q# repos, Q# tests actually executed)?
   - For each "Done means" item: is it met, and where is the proof? Mark each one met, partly
     met or not met.
4. **Check the substance:**
   - Do the tests check real behaviour (edge cases, failure cases), or only that code runs?
   - Correctness: logic, maths, units, off-by-one errors, error handling.
   - Typing, lint, formatting and pinned versions, per the repo rules.
   - Docs: plain English, every technical term explained on first use, honest limits, no claim
     the numbers don't support, every number traceable to a results file or run.
   - Scope: nothing unrelated slipped in.
5. **Post one review** (`event=COMMENT`). Start with exactly one verdict line:
   - `Verdict: ready to merge`
   - `Verdict: changes needed`
   Then list the checklist results, then findings ordered by severity. For each finding give the
   file and line, what is wrong, why it matters and a suggested fix. Keep nitpicks separate and
   clearly marked as optional.
6. **Problems outside the PR's scope:** raise them as new issues (section D) and link them.
7. If the verdict is **changes needed**, start a **fixer** session the same way as in section A
   (scheduled task, name `Fix review on PR #<N> – <repo>`, prompt: "Address the review on PR #<N>
   in <owner>/<repo> using the github-issue-workflow skill, section C."). **Maximum two
   review/fix rounds.** After that, stop and hand the decision to Callum.
8. Tell Callum: the verdict, the PR link and the top findings.

---

## C. Fixer

1. Attach and clone, check out the PR branch, read the latest review and the issue.
2. Address each finding: fix it, or reply in the PR explaining why not.
3. Push, get a green run, and update the PR body's evidence and checklist.
4. Comment on the PR with a list of what changed for each finding.
5. Request a new independent review (section A, "Starting the review session"). Note the round
   number in the task name, e.g. `Review PR #12 (round 2) – repo`.

---

## D. Issue writer

Each issue must be **self-contained**: a brand-new session should be able to do it from the
issue alone plus the repo's `CLAUDE.md`. Use this format:

```
## Why
Plain-English motivation: what problem, and why it matters.

## What to do
Concrete steps, files, approach, and sources to follow (cite papers/docs with links).

## Done means
- [ ] Checkable outcomes, including tests and a passing CI run with quoted output.

## Depends on
#numbers, or "Nothing. Start here."
```
Add the right labels (create them if the repo uses per-area labels). Create issues in
dependency order so numbers referenced in "Depends on" are correct, and check the numbers
afterwards.

---

## Callum's standing rules (apply everywhere)

- **Repo names** say clearly what the project is and **never include the programming language**.
- **Ask before creating a repo.** Suggest a short, plain name.
- **Ideas before code** on new projects: check what already exists, say honestly what would be
  new, and let Callum choose.
- **Engineering from day one**: tests, strict typing, linting/formatting, CI that fails on
  skipped tests, a tag-triggered release workflow, Dependabot.
- **Plain English** in READMEs: lead with why it matters, explain every term on first use, put
  the maths lower down. British English.
- **Honesty**: state limits clearly and never overclaim.
- **When referring to a folder on Callum's PC**, give the full path.
- **Never merge.** Callum merges.
