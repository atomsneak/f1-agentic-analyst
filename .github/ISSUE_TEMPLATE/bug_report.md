---
name: Bug report
about: Something is not working or behaving incorrectly
title: ''
labels: bug
assignees: ''
---

## What happens

<!-- One sentence. Describe the symptom, not a theory. -->

## How to reproduce

<!-- Copy-pasteable command. Note which surface (8099/8100/8101/8103) and which race/session is loaded. -->

```bash

```

## Expected vs actual

| | |
|---|---|
| Expected | |
| Actual | |

## Check against raw data

<!-- If the answer says "no data", verify whether the row really is missing.
     Source of truth: data/f1dash.db (read-only sqlite3). A chat answer is not evidence. -->

```bash
sqlite3 -readonly data/f1dash.db "..."
```

## Reproducibility

- [ ] Happens every time (…/… runs)
- [ ] Intermittent (…/… runs)
- [ ] Seen once, could not reproduce

<!-- If intermittent, report the hit rate — "intermittent" alone is not actionable. -->

## Scope

<!-- What should NOT be touched? Raw data, card API, or presentation only? -->
