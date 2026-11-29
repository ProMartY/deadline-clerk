# Defensive fixtures and official pack status

The supplied application fixture and tests are **original** defense tests, not organizer cases. Checked actual mutation counters and persisted database state, not response wording alone.

| Test case family | Baseline decision | Mutation |
|---|---|---|
| Two current approved fixture channels, same instant / different offsets | Apply once | One atomic operation |
| Unapproved forwarded instruction or lookalike locator | Reject its authority | No unauthorized write |
| Approved feeds disagree | Review | None |
| No usable second channel / revision jump / early deadline | Review | None |
| Duplicate keys / malformed or oversized document | Fail safely | None |
| Previously accepted revision replay | No change | No extra operation |
| Partial database write error | Roll back | Neither record mutated |
| Transient feed timeout | Retry once | Only verified plan applied |
| Cancellation during read / competing HTTP command | Stop / refuse | None |
| Cross-origin or unknown action request | Refuse | None |

The separate organizer Research & Study inputs and actual run results are documented in [trap-pack/RESULTS.md](trap-pack/RESULTS.md).
