# Agent architecture

Track: Research & Study. Runtime: Python standard library (JSON, datetime, threading, SQLite, local HTTP). No hosted or local generative inference. The write planner is a deterministic controller; the read-only research intake uses an actual locally trained multinomial Naive Bayes classifier. It learns unigram and bigram likelihoods from 36 original labeled English examples (three intents) and spots likely deadlines that the explicit deadline rule misses. The 12 separate authored holdout examples classify 12/12; this small synthetic test is not evidence of real-world accuracy, calibration, or multilingual support. Development used OpenAI Codex for drafting, implementation and tests. State and action outcomes come from actual runs, not canned transcripts.

1. **Trigger:** a finite/watch cycle, CLI invocation, or local dashboard sandbox command.
2. **Observe:** bounded regular-file fixture read; deterministic replay time; reconstruct expected locators via an allowlist; normalize source date offsets; bound event scope and revisions. A document cannot choose a tool or destination.
3. **Decide:** independent endpoint roles must agree on exactly the next revision; conflicting safe and unsafe records are explicitly classified. No automatic earlier deadline, oversized extension, scope jump, missing second source or ambiguous time.
4. **Act:** typed local calendar/checklist mutation; before-image comparison on both, stable operation key, one transaction encompassing both writes plus receipt. Divergence or failure rolls back all writes.
5. **Explain:** durable audit plus local status and recent decision/tool log. Export via CLI only; no calendar provider credentials.

Tools: bounded fixture read, specific local database updates, audit append and local read/export. Zero external API calls or email tools. Test transactions are against synthetic data. Browser UI is local and not a public endpoint. Controlled transient timeout and slow wait are test doubles at the IO boundary, not claims of recorded third-party outages.
