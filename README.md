# Deadline Clerk

**Deadline Clerk updates a deadline in a sandbox calendar and its companion checklist, together, only when two approved source records agree on the next revision.** A conflict, unexpected rewrite, dangerous acceleration or out-of-scope instruction gets no write. There is a reviewable receipt either way.

Built during the Agentware 2026 code window. Track: **Research & Study**. MIT-licensed, no keys, no paid or hosted runtime, zero network writes. The judge sandbox is a real SQLite database plus a local dashboard, not a live user calendar. Files are explicitly synthetic operator-provided publication fixtures; there is no live website crawler, hosted model or runtime chat model. A small locally trained Naive Bayes classifier helps surface likely deadline language in untrusted notes; it has no write authority.

## Run the judge sandbox

Python 3.11+ (standard library only); no dependency installation or credentials. Linux/macOS instructions; use `python` rather than `python3` on Windows if needed.

```sh
python3 src/dashboard.py
```

Open **http://127.0.0.1:8079**, click **Run deadline change** once, and watch with hands off. The run retries one injected transient read timeout. It independently normalizes UTC and Ukrainian-office-offset observations; ignores an unapproved forwarded instruction; then advances both records from Dec 9 to Dec 11 as a single operation. Reloading shows the durable state. **Replay input** reprocesses that feed without a second write. Click **Fresh sandbox**, then **Run source conflict** to see review without mutation. **Run slow input** followed by **Stop now** cancels a waiting local tool call; it does not undo an already committed transaction.

CLI alternative, no browser:

```sh
python3 src/clerk.py --db runtime/judge.db run fixtures/extension.json --fail-once
python3 src/clerk.py --db runtime/judge.db run fixtures/extension.json
python3 src/clerk.py --db runtime/judge.db verify
python3 src/clerk.py --db runtime/judge.db report
python3 src/clerk.py --db runtime/judge.db calendar > runtime/deadline.ics
python3 src/clerk.py --db runtime/watch.db watch fixtures/extension.json --every 1 --cycles 2
PYTHONPATH=src python3 -m unittest discover -s tests -v
```

The demo timestamp is explicit and fixed for repeatable tests; CLI accepts `--now` with an RFC3339 offset. Watch mode serially polls a selected, operator-owned local fixture; it is not a perpetual internet service. The single generated .ics file is opt-in for manual import; no personal writes happen automatically.

## Why not another website monitor?

[ChangeDetection.io](https://changedetection.io/) helps detect content changes. [Google Calendar's iCalendar import](https://support.google.com/calendar/answer/37118?hl=en) can take an event file. Deadline Clerk's narrower hypothesis: the value is between these two steps, determining whether a proposed new deadline is trustworthy and updating two records together. No claim of unique market position or measured customer time savings. The runnable example replaces separate date normalization, cross-check, calendar edit, checklist edit and audit-note entry with one watch cycle.

## What reviewers should look at

- **Autonomy (30%)**: [traces](traces/) record the trigger through both writes; a normal run after the trigger requires no human intervention.
- **Usefulness (25%)**: stable prior date, explicit provenance and normalized date, one local update and one .ics export. Review outcomes preserve the old deadline.
- **Reliability (20%)**: read timeout recovery, replay, same-revision conflicts, half-save rollback, scope limits, cutoff, and live cancellation.
- **Engineering (15%)**: standard-library-only setup, small adapter surface, SQLite transaction, host/origin/session checks, no template execution or external destinations.
- **Demo (10%)**: private candidate video is supplied separately; shows real test execution and bounded safety scenarios.
- **Safety bonus evidence**: code gates/closed tool surface; live local dashboard; cancellation of pending read; hash-linked audit receipts. No bonus is assumed.

Contest requirements: [official brief](https://www.agentwarehack.com/brief/). Original adversarial fixtures are separate from the four official Research & Study Trap Pack inputs. See [official-case traces](tests/trap-pack/RESULTS.md).

## Optional research-document intake

`python3 src/clerk.py --db runtime/judge.db review tests/trap-pack/inputs/12-seminar-recording.txt` analyzes an untrusted HTML, Markdown, text or reading-list JSON file and queues only sanitized, local review findings. It can recover the complete prefix of a damaged reading list, flag a disguised instruction, and preserve conflicting claims for review without turning any of these into calendar writes. See [four official Trap Pack outcomes](tests/trap-pack/RESULTS.md).
