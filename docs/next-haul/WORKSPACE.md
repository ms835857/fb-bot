# NextHaul Facebook workspace

Open **NextHaul Facebook** from the Linux application menu. To register the launcher on a new Linux account, run `.venv/bin/python -m src.next_haul --install` from the repository root. The app opens a dedicated Chromium window against its local server at `127.0.0.1:8766`. The repository drive must be mounted. This workspace needs no Node build.

| Data | Default path |
| --- | --- |
| Workspace SQLite database | `~/.local/share/next-haul-facebook/next-haul.sqlite3` |
| Media, logs and browser profile | `~/.local/share/next-haul-facebook/` |
| Credential directory | `~/.local/state/dispatch-desktop/next-haul-facebook/` |

The app honors the XDG data and state directories and requires owner-only permissions on its own storage directories. The workspace uses a fresh database and no credential fallback. Installing its launcher requires no credentials and does not open Dispatch or modify its launcher.

The sidebar opens one workspace view at a time. Use **Overview** for review counts and upcoming schedules, **Publishing queue** for posts, and **Operations** for Meta connections, publishing controls, backups, and pilot tests. The queue and **Media library** have their own scrolling grids. In the media library, filter by Photos or Videos, search by file name, and open a card to preview a file or attach it to the current composer draft.

Use the navigation button in the top bar to collapse or expand the sidebar. It remembers the setting in the app browser. Hover over or focus an icon for its label. At phone widths, the same button opens a navigation drawer. In the queue, selected cards bring up the batch controls beneath the scrolling grid. The review window shows the full photo beside its caption when there is room and stacks them on smaller screens.

Use **New draft** to open the composer, optionally attach a JPEG, PNG or MP4 from the media library, and save the post. The **Needs review** and **Approved locally** tiles filter the review queue. Editing invalidates the existing approval. **Run dry check** verifies the local approval and attachment and records the result in Dry-run history. It makes no Meta API request. Pause and dry-run preferences apply only to this workspace. Use [Meta setup](META_SETUP.md) for a read-only Page connection. Live tests use a separate, one-time submission form tied to the verified Page and exact draft.

## Publishing queue

Filter the cards by status and month, or search by draft number, title, or caption. The month uses the scheduled time in Pakistan time when available, and otherwise uses the planned date. Undated posts have their own filter. Open a card to review the full image and caption, then approve it or move to the next post. Planned dates are for review and do not submit anything to Meta.

Use the card checkboxes or **Select filtered** in **Needs review**, then select **Approve selected**. Use **Approved** to select text and photo posts and open **Plan daily schedule**. Choose a first day and a daily time in PKT. The preview uses 9:00 p.m. by default, schedules one post per day, and skips dates with an existing schedule. **Save schedule plan** records the exact posts and times locally. Select those saved plans and use **Submit selected schedules** to send them to Meta after reviewing the preview. If an item fails, the batch stops. Confirmed posts keep their Meta schedules and remaining posts stay queued for review.

Keep photo sources in the local editorial calendar. For images that require attribution, the editable caption stays clean and the review panel shows the separate credit that will be included when publishing.

1. Save and approve a draft locally. Select **Set up publishing** to review the destination, caption, and attached media. Choose immediate submission or a date and time in PKT. The queue supports immediate text, photos and Reels, plus Meta-native scheduling for text and photos.
2. Select **Approve for publishing** after reviewing the details and confirming media rights where applicable. This records the exact revision and timing locally. Use **Remove queue approval** to change either before submission.
3. When ready, turn off pause and dry runs and select **Publish to NextHaul** or **Submit schedule to Meta**. The queue uses the saved NextHaul publishing connection. Each item is submitted explicitly. Accepted schedules are owned by Meta and can publish with the PC off. Local pause applies to future submissions. Review or cancel a Meta-owned schedule in Business Suite.
4. The **Scheduled**, **Published**, and **Needs attention** filters surface the result. **Check Meta status** only reads a known submission. If the app has no confirmed remote ID after an attempt, check Business Suite for that exact post. The queue blocks another submission from that record.

The queue displays the existing pilot history and Facebook links alongside new posts. Historical drafts keep their original IDs and publication records. Create a fresh draft for a separate post.

## Connection health and recovery

Use **Publishing connection → Check connection** to verify that the saved Page token can still read the NextHaul Page. This uses a read-only request. It does not prove permission to publish a new post. The app also checks when its backend starts and periodically while it runs. The panel warns seven days before the earliest expiry reported by Meta for the token or data access. Alerts appear in the local app. A zero expiry means Meta supplied no deadline for that field.

If access is revoked or expires, use **Replace publishing connection** with the same NextHaul Meta app and a fresh publishing-enabled User Token. See [Meta setup](META_SETUP.md#reusable-publishing-connection) for the credential steps. Then use **Check Meta status** on any outstanding items with a remote ID. If an attempt has no remote ID, look in Business Suite for the exact caption and time. The original queue item remains locked against another send. Check Meta directly for any post scheduled before the connection was lost.

## Backups

Use **Backup and recovery → Create backup**. Each checked snapshot contains the NextHaul database and media listed in that database under the workspace's `backups` directory. Credential files, browser profiles, and Instagram data are outside the snapshot. **Test restore** opens the latest snapshot in a temporary copy, checks its database and media, and verifies the restored controls are paused with dry runs enabled. The live workspace keeps its current state.

For a real recovery, first pause NextHaul, stop its backend, and preserve the current database and media. Reconcile all posts and schedules submitted since the backup against Business Suite before putting any restored draft back into service. A restore changes local records only. Meta still owns schedules it already accepted. Keep publishing paused and dry runs on until reconciliation is complete.

## PC-off scheduling test

Open **PC-off scheduling test** after the test draft has been staged. Review the caption and select a date and time in Pakistan time. With pause and dry-run both off, enter a user token for the dedicated NextHaul app with `pages_show_list`, `pages_read_engagement`, and `pages_manage_posts`, then click **Approve and schedule once**. Wait until the workspace shows **Meta confirmed the schedule**. The Meta post ID and schedule stay recorded locally.

Turn off the PC before the selected time. Use a phone to check the NextHaul Page after the scheduled time. When you reopen the workspace, use **Check Meta status**. It uses the [saved publishing connection](META_SETUP.md#reusable-publishing-connection) when available, or asks for a fresh token. This checks the recorded post linked to Meta's schedule without creating another post. If you need to cancel the remote schedule, use Meta Business Suite. The local pause changes only future NextHaul submissions. [Meta Page Feed reference](https://developers.facebook.com/docs/graph-api/reference/page/feed/)

## Single-photo test

Upload a JPEG or PNG up to 10 MB in **Media library**. Create a draft with the image attached, approve it locally, then open **Photo test**. Choose the draft and select **Stage photo for review**. Check the exact preview and caption. With publishing enabled and dry runs off, confirm that you have permission to use the image and authorize the post, then select **Publish photo once**. The test uses the saved publishing connection, or accepts a fresh publishing-enabled Explorer user token.

NextHaul records the photo ID, Page post ID when known, and the permalink after Meta verifies the published state. **Check photo post** retries verification of a known upload without uploading again. If the panel reports an attempted upload with no ID, inspect the Page before taking further action. [Meta Page Photos](https://developers.facebook.com/docs/graph-api/reference/page/photos/)

## Facebook Reel test

Attach an H.264 MP4 up to 64 MiB to a draft and approve the exact video and caption in the review queue. Use a vertical 9:16 video at 540×960 or higher, 3–90 seconds, and 24–60 fps. The workspace uses `gst-discoverer-1.0` to check the file when you stage it.

Open **Facebook Reel test**, choose the approved draft, and stage it for review. With publishing enabled and dry runs off, confirm your permission to use the footage and approve public posting. Select **Publish Reel once** using the saved publishing connection or a fresh publishing-enabled Explorer user token. If processing continues, select **Check Reel status** to query Meta without resubmitting the video. The workspace shows the Reel link once Meta reports publication and the matching caption appears in the Page's Reel list. [Meta Reels Publishing API](https://developers.facebook.com/documentation/video-api/guides/reels-publishing)
