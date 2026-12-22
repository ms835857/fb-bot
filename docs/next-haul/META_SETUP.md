# Connect NextHaul to Meta in read-only mode

## Meta App Dashboard

1. Sign in to [Meta for Developers](https://developers.facebook.com/apps/) using the Facebook account with full access to NextHaul. Complete developer registration on Meta if prompted.
2. Choose **Create App** for a dedicated NextHaul app unless you already have a Facebook-only Meta app for NextHaul. Use a name such as **NextHaul Page Connector** and a contact email you control. In the content management use cases, look for **Manage everything on your Page**. Select the Business Portfolio that owns the NextHaul Page when prompted and finish creating the app.
3. Open the Facebook Page use case under **Use cases → Customize**. Make `pages_show_list` and `pages_read_engagement` available for testing. Keep this owner test in Development mode if your dashboard provides that setting. Leave publishing, Instagram, ads, and Messenger permissions out of this authorization. Do not change the existing Instagram app. [Meta permissions reference](https://developers.facebook.com/documentation/development/permissions)

## Graph API Explorer

1. Open [Graph API Explorer](https://developers.facebook.com/tools/explorer/). Select the new **NextHaul Page Connector** in the **Meta App** dropdown. Select `v27.0` if offered, or use the available version selected in Explorer and enter the same version locally.
2. Under **User or Page**, use **Get User Access Token**. Select `pages_show_list` and `pages_read_engagement` and choose **Generate Access Token**. During consent, grant access to **NextHaul** if Meta asks which Pages to include. Meta may include `public_profile` by default. Use only the two requested Page scopes. Read-only setup does not require an app secret, Page token copied by hand, app publication, or a publishing permission.
3. Optionally select **GET** and submit `me/accounts?fields=id,name` in Explorer. Look for **NextHaul** with the Page asset ID from Business Settings. If the list is empty but the [Access Token Debugger](https://developers.facebook.com/tools/debug/accesstoken/) shows both read permissions for that Page, continue with the local form. NextHaul can ask Meta for that exact Page's token directly.
4. Copy the Explorer **user access token** into **NextHaul Facebook → Meta connection** on your own machine. Enter the Page asset ID and the Explorer version, then select **Verify and connect**. Do not share either token or a screenshot showing it. [Meta's Graph API Explorer guide](https://developers.facebook.com/docs/graph-api/guides/explorer), [Meta's Page access token example](https://www.postman.com/meta/facebook/documentation/r56bjfd/facebook-api)

## What verification means

NextHaul checks the user token's granted scopes, discovers the matching managed Page, and checks the Page token against Meta's `GET /me?fields=id,name`. If the managed-Page list omits the entered Page, it tries Meta's direct lookup for that ID, requires a matching ID and Page token, and performs the same identity check. On success the screen displays the Page name, ID, selected Graph version and last verified time. NextHaul keeps only the derived Page token in its owner-only credential directory. The submitted user token is discarded. All requests to Meta are GET requests. Local drafts, approvals and dry runs never post to the Page. [Meta's direct Page-token lookup](https://www.postman.com/meta/facebook/request/tass6hw/get-specific-page-access-token)

**Recheck Page** repeats the saved Page-token identity check. An expired or revoked token requires a fresh Explorer user token. A read-only verification does not prove the app can publish. If Meta will not offer either scope or return the Page, share the screen name and sanitized error code with credential fields hidden.

## Reusable publishing connection

1. Open **NextHaul Page Connector** in the [Meta App Dashboard](https://developers.facebook.com/apps/). In **Use cases → Manage everything on your Page → Customize**, confirm `pages_show_list`, `pages_read_engagement`, and `pages_manage_posts` are available. The immediate and scheduled text tests used these permissions.
2. Go to **App settings → Basic**. Copy the **App ID** and reveal the **App Secret** using **Show**. [Meta App Secret location](https://developers.facebook.com/docs/graph-api/guides/secure-requests/)
3. Select the same app in [Graph API Explorer](https://developers.facebook.com/tools/explorer/). Generate a fresh **User Token** with the three Page permissions above, and grant access to **NextHaul** if asked. Use the version already verified in the NextHaul workspace.
4. Open **NextHaul Facebook → Publishing connection**. Paste the App ID, App Secret, and Explorer User Token there, then click **Save publishing connection**. The local backend exchanges the User Token, gets a Page token, and verifies the app, Page, permissions, and expiry. Only the Page token and verification metadata are saved. Enter credentials only in the local app. [Meta's long-lived token flow](https://developers.facebook.com/documentation/facebook-login/guides/access-tokens/get-long-lived)
5. Check that the publishing panel shows **NextHaul** with the same Page asset ID. If Meta returns a token with no scheduled expiry, the app displays **Meta did not set a token expiration**. Revocation or expiration of data access can still require reconnection. The PC-off status check automatically uses the saved credential when it is available.

Saving the connection only verifies and stores the credential. The scheduled test keeps its existing Meta post ID, and **Check Meta status** reads that post without creating another.
