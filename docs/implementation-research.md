# Social workflow implementation research

Research reviewed on November 28, 2026. This note records the project decisions for original content, Facebook publishing, and lead attribution. Meta documentation and permissions can change, so verify endpoint requirements again when requesting app review or configuring a new Meta product.

## Instagram content workflow

- Keep manual writing and AI-assisted idea generation as separate paths. Require review before a post becomes publishable.
- Build reusable original-video templates inside Dispatch. Each template should define a repeatable format, hook, scene/slide beats, caption shape, call to action, and target audience. Keep the rendered text editable and never auto-publish generated work without approval.
- Treat audio and trend signals as evidence-backed inputs. Meta's authenticated audio catalog can supply tracks visible to the account. Do not call a track trending based on model knowledge alone. Hashtag suggestions should be framed as topical relevance unless current reach data is supplied.
- Use the existing Instagram professional-account publishing integration for Reels. The current token path uses Graph API v27.0 and the connected Instagram account. Keep upload status, Meta media ID, review state, and retry decisions durable.
- Test generated formats against actual approved posts and lead outcomes. Do not claim a format, hashtag, or time improves reach without measured account data.

## Facebook publishing boundary

- The project currently posts to a personal Facebook profile and groups through a reviewed, manual workflow. Meta's supported Graph API publishing endpoint is for a Facebook Page and publishes in the Page's voice. It requires a Page access token, `pages_manage_posts`, `pages_read_engagement`, `pages_show_list`, and the account's Page `CREATE_CONTENT` task.
- The current Dispatch Facebook configuration is an AI provider credential, not a Meta publishing credential. It cannot authorize Facebook publishing.
- Do not promise API publishing to a personal profile or to ordinary trucking groups. Keep those destinations as draft, scheduled reminder, copy, and manual confirmation workflows unless Meta exposes a supported permission for the exact destination.
- A separate Page integration can be added only after the owner connects a Page and grants the required Meta permissions. Keep its token separate from Instagram's token, verify the Page and tasks before enabling the API publisher, and show the destination identity before approval.

## Insights and lead attribution

- Meta provides Insights endpoints for Instagram professional accounts and owned media. Query account insights from `/{ig-user-id}/insights` and media/Reel metrics from the corresponding media insights endpoint. Available metrics depend on media type, account type, token/login mode, permissions, and API version.
- Begin with per-Reel metrics that are available for the account, such as reach, views/plays, likes, comments, shares, and saves. Fetch only documented metrics, tolerate metrics that are unavailable for an item, and store the raw metric name, value, retrieval time, and media ID so API changes do not corrupt history.
- Use a manual **Refresh insights** action first. Store dated snapshots locally and avoid frequent polling. Present missing metrics as unavailable, not zero.
- Attribute leads through the existing source-post relationship, supplemented by a campaign/DM keyword saved at lead entry. Compare post reach and interactions with qualified, booked, and won leads. Instagram API insights do not establish that a viewer became a customer, so report lead links as tracked attribution rather than causal proof.
- Facebook Page Insights can be added separately if a connected Page and `read_insights`/Page `ANALYZE` access are available. Personal-profile insights are not covered by the Page Insights API.

## Implementation sequence

1. Add editable, reusable Reel formats and a template-to-draft path using the existing approval queue.
2. Add Instagram media Insights snapshots and connect the existing lead source field to the post performance view.
3. Keep the existing Facebook profile/group approval and manual publishing flow. Add a Facebook Page publishing connector only after a Page token and permissions are configured and verified.

## Implementation results

- Dispatch includes three editable Reel shot plans and captions for SaaS demos, CV and LinkedIn reviews, and portfolio walkthroughs. They enter the existing Reel approval queue.
- Reel performance stores dated snapshots from Meta and shows the inquiries and wins linked to each Reel. The existing account token returned Graph error 10 when asked to read the published Reel's Insights.
- The Page connector verifies granted permissions and content access through `/me/permissions` and `/me/accounts`. It stores the Page token separately. Meta holds scheduled Page posts, and Dispatch records the returned post ID for status checks. An uncertain submission requires review before a second attempt.
- Meta Content Library provides trend research in controlled research environments. Dispatch continues to use account-visible audio and user-supplied trend observations for ideas. A regional Instagram hashtag ranking remains open.

## Official references

- [Instagram API changelog and Instagram Login capabilities](https://developers.facebook.com/docs/instagram/platform/instagram-api/changelog/)
- [Meta Insights API overview and access requirements](https://developers.facebook.com/docs/insights/overview/)
- [Meta Insights endpoints](https://developers.facebook.com/docs/insights/references/)
- [Facebook Page Feed publishing endpoint and permissions](https://developers.facebook.com/docs/graph-api/reference/page/feed/)
- [Facebook Page Insights requirements](https://developers.facebook.com/docs/graph-api/reference/insights/)
- [Meta Page access token workflow](https://www.postman.com/meta/facebook/documentation/r56bjfd/facebook-api)
- [Meta Content Library access and trend research](https://developers.facebook.com/documentation/meta-content-library)
