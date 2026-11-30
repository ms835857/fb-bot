# Phase 4.2 — Instagram publishing and scheduler recovery

## Contract

An approved Reel binds its caption, media and destination to one publication. A scheduled worker may claim its slot once. After an uncertain publish response, recovery must determine publication independently of whether it can identify the media for Insights. Missing measurements stay unknown. Review scope covers the active Python dashboard backend, including manual publish, queue execution and restart. Meta availability, live permissions, and downstream screens are outside this offline review.

## Findings

| Priority | Evidence and effect | Required correction |
|---|---|---|
| High | In Instagram.reconcile, the mock container reported PUBLISHED while the catalog contained a different Reel posted with the same caption 20 seconds after the attempt. Recovery stored that Reel's ID. Uniqueness in one page of results does not establish identity. | Record confirmed publication separately. Keep the ID unresolved unless Meta provides a direct association or the operator confirms the permalink. |
| Medium | Reconciliation updates ig_posts only. Jobs.execute leaves an ambiguous publish job in needs_review, so even a successful manual reconciliation can leave the command deck showing unfinished recovery. | Link the job to its attempt and settle both states in one transaction. |
| Medium | Instagram.publish commits last_day before quota preflight. A failure before any upload consumes the local day's slot, and reconciling to draft leaves the slot consumed. | Track an in-flight reservation and distinguish a definite pre-publish failure from an uncertain publish. |
| Medium | Reconciliation sets published_at to review time. A Reel confirmed the next day gets all three Insights slots shifted by a day. | Store the verified publication timestamp when available and represent uncertainty separately. |

## Review passes

1. Correctness. Compared the durable post and job transitions with the approval and identity requirements. The same-caption fixture reproduced false attribution.
2. Failure modes. The publisher persists publish_requested before the network call. Restart puts in-flight posts into review. A nonterminal status keeps the post there. The outstanding job and daily-slot issues above occur on distinct recovery paths.
3. Security and privacy. The publish transport uses authorization headers and disables redirects. Preview filenames must match a fixed hexadecimal basename. The preview follows filesystem symlinks, so approval relies on the local media directory being trusted. No credential or real account data was needed for the fixture.
4. Compliance. Manual and scheduled publication select approved API-delivery posts. Manual delivery uses a separate record action. Reconciliation reads Meta and updates local records. These paths do not issue a second publish request during review.
5. Coverage. Existing tests cover draft rejection, leases, duplicate jobs, and interrupted execution. The additional offline fixture exercised catalog ambiguity with a temporary database. Remaining regression cases include reconciliation/job consistency, preflight failure recovery, and polling relative to actual publication.

This was one code audit across five passes. Independent reviewer agreement and live Meta behavior were not verified.
