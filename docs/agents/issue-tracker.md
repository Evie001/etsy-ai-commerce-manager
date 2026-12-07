# GitHub Issues

Use GitHub Issues for specs and tickets in `Evie001/etsy-ai-commerce-manager`. Pass `--repo Evie001/etsy-ai-commerce-manager` to `gh` issue commands to target this repo explicitly.

## Work with issues

- Publish a spec or ticket with `gh issue create --title "<title>" --body-file "<path>"`.
- Fetch a ticket with `gh issue view <number> --json number,title,body,labels,comments`.
- Find tickets with `gh issue list --state open --json number,title,body,labels`. Use `--label` to filter and `--state all` to include closed issues.
- Add a comment with `gh issue comment <number> --body-file "<path>"`.
- Apply or remove labels with `gh issue edit <number> --add-label "<label>"` or `--remove-label "<label>"`.
- Post the resolution as a comment before closing with `gh issue close <number>`.

## Link related work

- Create a child with `gh issue create --parent <parent>` or link an existing one with `gh issue edit <parent> --add-sub-issue <child>`. If sub-issues are unavailable, put `Part of #<parent>` at the top of the child body.
- Record dependencies with `gh issue create --blocked-by <number>` or `gh issue edit <child> --add-blocked-by <blocker>`. If native dependencies are unavailable, put `Blocked by: #<number>` at the top of the blocked issue.
- Check native blocker states with `gh issue view <number> --json blockedBy`. A ticket is unblocked once every blocker is closed.

## Pull requests as a triage surface

**PRs as a request surface: no.**

If enabled, apply the same triage labels and states to external PRs using `gh pr view`, `gh pr diff`, `gh pr comment`, `gh pr edit`, and `gh pr close`. To resolve a bare number, check `gh pr view <number>` first, then `gh issue view <number>`.

## Wayfinding

- Use an issue labelled `wayfinder:map` for the map. Keep Notes, Decisions so far, and Fog in its body.
- Link tickets as sub-issues and label each `wayfinder:<type>`, where the type is `research`, `prototype`, `grilling`, or `task`. If sub-issues are unavailable, also list the tickets in a task list on the map.
- Choose the first open, unassigned, unblocked ticket in map order. Assign it to yourself with `gh issue edit <number> --add-assignee @me` before starting.
- To resolve a ticket, post the answer, close the issue, and append a short summary and a link to the map's Decisions so far.
