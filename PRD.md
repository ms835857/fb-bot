# Facebook Profile Setup Bot · Project brief

This project helps an operator prepare Facebook profile and Page work through browser automation, review steps and local state. The review flow keeps draft preparation separate from external actions.

## User story

As a Page operator, I want to inspect a draft in the correct workspace before any action is taken.

## Scope

Choose workspace → Review draft → Confirm next step

Keep session files, credentials and business records out of commits. No real posts or messages are needed for a review.

## Acceptance checks

- [ ] Use test workspaces and verify a pending item from one Page cannot be approved in another.
- [ ] Keep live publishing disabled.
