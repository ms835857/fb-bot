"""Meta Page discovery, identity verification, and text publishing for NextHaul."""

import json
import re
from datetime import datetime, timezone
from threading import Lock
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener
from uuid import uuid4

GRAPH_VERSION = "v27.0"
CREDENTIAL = "facebook-page-read-only"
READ_SCOPES = {"pages_show_list", "pages_read_engagement"}
ALLOWED_SCOPES = READ_SCOPES | {"public_profile"}
PUBLISH_SCOPE = "pages_manage_posts"
RESPONSE_LIMIT = 512 * 1024
PHOTO_LIMIT = 10_000_000
PHOTO_EXTENSIONS = {"image/jpeg": "jpg", "image/png": "png"}


def post_caption(draft):
    credit = draft["public_credit"]
    return draft["caption"] + "\n\n" + credit if credit else draft["caption"]


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


class MetaRequestError(ValueError):
    def __init__(self, error, endpoint, method):
        code = error.get("code") if isinstance(error, dict) else None
        self.code = code if type(code) is int and 0 <= code <= 9999999 else None
        super().__init__(graph_error(error, endpoint, method))


def graph_error(error, endpoint, method="GET"):
    code = error.get("code") if isinstance(error, dict) else None
    if code == 190:
        subcode = error.get("error_subcode")
        reference = f"code 190, subcode {subcode}" if type(subcode) is int and 0 <= subcode <= 9999999 else "code 190"
        if endpoint == "me":
            return f"Meta rejected its Page token during Page identity verification ({reference}). Try Verify and connect with a fresh User Token."
        if endpoint.endswith(("/feed", "/photos", "/video_reels")) and method == "POST":
            return f"Meta rejected the Page token during the publish attempt ({reference})."
        if endpoint.startswith("/video-upload/"):
            return f"Meta rejected the Page token during the Reel upload ({reference})."
        if endpoint in ("oauth/access_token", "debug_token"):
            return f"Meta rejected the credential during publishing connection setup ({reference})."
        step = {"me/permissions": "checking permissions", "me/accounts": "listing managed Pages"}.get(
            endpoint, "looking up the Page directly"
        )
        return f"Meta rejected the Explorer User Token while {step} ({reference}). Check the token in Explorer and try again."
    if code in (10, 200, 283):
        return f"Meta denied access (code {code}). Check the selected app, Page access, and token permissions."
    suffix = f" (code {code})" if type(code) is int and 0 <= code <= 9999999 else ""
    return f"Meta could not complete the request{suffix}."


def graph_get(version, endpoint, token, **query):
    # Only internally defined Graph paths are accepted. Never follow paging URLs from Meta.
    if not re.fullmatch(r"v[0-9]{1,3}\.0", version):
        raise ValueError("Choose a supported Graph API version.")
    if not re.fullmatch(
        r"debug_token|me(?:/(?:accounts|permissions))?|[0-9]{1,30}(?:_[0-9]{1,30}|/scheduled_posts|/video_reels)?",
        endpoint,
    ):
        raise ValueError("Unsupported read-only Meta endpoint.")
    request = Request(
        f"https://graph.facebook.com/{version}/{endpoint}" + ("?" + urlencode(query) if query else ""),
        headers={"Authorization": f"Bearer {token}", "Accept": "application/json"},
        method="GET",
    )
    return graph_response(request, endpoint)


def exchange_user_token(version, app_id, secret, token):
    if not re.fullmatch(r"v[0-9]{1,3}\.0", version):
        raise ValueError("Verify a supported Graph API version in Meta connection first.")
    endpoint = "oauth/access_token"
    query = urlencode({"grant_type": "fb_exchange_token", "client_id": app_id,
                       "client_secret": secret, "fb_exchange_token": token})
    request = Request(f"https://graph.facebook.com/{version}/{endpoint}?{query}",
                      headers={"Accept": "application/json"}, method="GET")
    return validate_token(graph_response(request, endpoint).get("access_token"))


def graph_response(request, endpoint, *, timeout=10):
    try:
        with build_opener(ProxyHandler({}), NoRedirect()).open(request, timeout=timeout) as reply:
            body = reply.read(RESPONSE_LIMIT + 1)
        if len(body) > RESPONSE_LIMIT:
            raise ValueError("Meta returned an oversized response.")
        result = json.loads(body)
    except HTTPError as exc:
        with exc:
            try:
                payload = json.loads(exc.read(RESPONSE_LIMIT))
            except (ValueError, OSError):
                payload = {}
        raise MetaRequestError(payload.get("error") if isinstance(payload, dict) else None,
                               endpoint, request.get_method()) from None
    except (URLError, OSError):
        raise ValueError("Could not reach Meta Graph API. Check your internet connection and try again.") from None
    except (ValueError, RecursionError):
        raise ValueError("Meta returned an unreadable response.") from None
    if not isinstance(result, dict) or "error" in result:
        raise MetaRequestError(result.get("error") if isinstance(result, dict) else None,
                               endpoint, request.get_method())
    return result


def validate_token(token):
    if not isinstance(token, str) or not re.fullmatch(r"[A-Za-z0-9._~+/-]{16,4096}={0,2}", token):
        raise ValueError("Enter the access token copied from Meta Graph API Explorer.")
    return token


def graph_rows(response):
    data = response.get("data")
    if not isinstance(data, list) or not all(isinstance(row, dict) for row in data):
        raise ValueError("Meta returned an unexpected permission or Page list.")
    return data


def discover_page(version, token, page_id, *, publishing=False):
    permissions = graph_rows(graph_get(version, "me/permissions", token))
    granted = {row["permission"] for row in permissions
               if row.get("status") == "granted" and isinstance(row.get("permission"), str)}
    if not READ_SCOPES <= granted:
        raise ValueError("Grant pages_show_list and pages_read_engagement on the Graph API Explorer user token.")
    if publishing and PUBLISH_SCOPE not in granted:
        raise ValueError("Grant pages_manage_posts on the NextHaul Explorer User Token before the live test.")
    allowed = ALLOWED_SCOPES | {PUBLISH_SCOPE} if publishing else ALLOWED_SCOPES
    if granted - allowed:
        if publishing:
            raise ValueError("Use an Explorer User Token with only the three required Page permissions.")
        raise ValueError("This token has additional permissions. Generate one with only the two Page read scopes.")
    query = {"fields": "id,name,access_token", "limit": 100}
    seen = set()
    for _ in range(10):
        result = graph_get(version, "me/accounts", token, **query)
        for page in graph_rows(result):
            if str(page.get("id")) == page_id:
                return validate_token(page.get("access_token"))
        paging = result.get("paging")
        if not isinstance(paging, dict) or not paging.get("next"):
            # Meta also documents a direct Page-token lookup for a known ID.
            page = graph_get(version, page_id, token, fields="id,name,access_token")
            page_token = page.get("access_token")
            if str(page.get("id")) != page_id or not page_token:
                raise ValueError("Meta did not return a Page token for the requested Page ID.")
            return validate_token(page_token)
        cursors = paging.get("cursors")
        after = cursors.get("after") if isinstance(cursors, dict) else None
        if not isinstance(after, str) or not after or len(after) > 4096 or after in seen:
            break
        seen.add(after)
        query["after"] = after
    raise ValueError("Couldn't finish checking the managed Pages. Grant this app access to NextHaul only and try again.")


def send_text_post(version, page_id, token, caption, *, scheduled_at=None):
    if not re.fullmatch(r"v[0-9]{1,3}\.0", version) or not re.fullmatch(r"[0-9]{1,30}", page_id):
        raise ValueError("Invalid Page ID or Graph API version.")
    endpoint = f"{page_id}/feed"
    fields = {"message": caption}
    if scheduled_at is not None:
        fields.update(published="false", scheduled_publish_time=scheduled_at)
    request = Request(f"https://graph.facebook.com/{version}/{endpoint}",
                      data=urlencode(fields).encode(),
                      headers={"Authorization": f"Bearer {token}", "Accept": "application/json",
                               "Content-Type": "application/x-www-form-urlencoded"}, method="POST")
    return graph_response(request, endpoint)


def send_photo_post(version, page_id, token, caption, mime, image, *, scheduled_at=None):
    if not re.fullmatch(r"v[0-9]{1,3}\.0", version) or not re.fullmatch(r"[0-9]{1,30}", page_id):
        raise ValueError("Invalid Page ID or Graph API version.")
    if mime not in PHOTO_EXTENSIONS or not 0 < len(image) <= PHOTO_LIMIT:
        raise ValueError("Choose a JPEG or PNG up to 10 MB.")
    endpoint = f"{page_id}/photos"
    boundary = uuid4().hex
    parts = []
    fields = {"caption": caption, "published": "true"}
    if scheduled_at is not None:
        fields.update(published="false", scheduled_publish_time=str(scheduled_at), unpublished_content_type="SCHEDULED")
    for key, value in fields.items():
        parts.append(f'--{boundary}\r\nContent-Disposition: form-data; name="{key}"\r\n\r\n{value}\r\n'.encode())
    filename = f"next-haul.{PHOTO_EXTENSIONS[mime]}"
    parts.extend([
        f'--{boundary}\r\nContent-Disposition: form-data; name="source"; filename="{filename}"\r\n'
        f'Content-Type: {mime}\r\n\r\n'.encode(),
        image,
        f"\r\n--{boundary}--\r\n".encode(),
    ])
    request = Request(f"https://graph.facebook.com/{version}/{endpoint}", data=b"".join(parts),
                      headers={"Authorization": f"Bearer {token}", "Accept": "application/json",
                               "Content-Type": f"multipart/form-data; boundary={boundary}"}, method="POST")
    return graph_response(request, endpoint)


def verified_page_name(version, page_id, page_token):
    identity = graph_get(version, "me", page_token, fields="id,name")
    name = identity.get("name")
    if str(identity.get("id")) != page_id or not isinstance(name, str) or "".join(name.casefold().split()) != "nexthaul":
        raise ValueError("Meta did not confirm the NextHaul name and expected Page ID. No token was saved.")
    return name


def reel_phase(version, page_id, token, *, video_id=None, caption=None):
    if not re.fullmatch(r"v[0-9]{1,3}\.0", version) or not re.fullmatch(r"[0-9]{1,30}", page_id):
        raise ValueError("Invalid Page ID or Graph API version.")
    fields = {"upload_phase": "start"}
    if video_id is not None:
        if not re.fullmatch(r"[0-9]{1,30}", video_id) or not isinstance(caption, str):
            raise ValueError("Invalid Meta Reel ID or caption.")
        fields = {"upload_phase": "finish", "video_state": "PUBLISHED", "video_id": video_id, "description": caption}
    endpoint = f"{page_id}/video_reels"
    request = Request(f"https://graph.facebook.com/{version}/{endpoint}", data=json.dumps(fields).encode(),
                      headers={"Authorization": f"Bearer {token}", "Accept": "application/json",
                               "Content-Type": "application/json"}, method="POST")
    return graph_response(request, endpoint)


def upload_reel(version, video_id, token, video):
    if not re.fullmatch(r"v[0-9]{1,3}\.0", version) or not re.fullmatch(r"[0-9]{1,30}", video_id):
        raise ValueError("Invalid Meta Reel ID or Graph API version.")
    # Build Meta's documented endpoint from validated IDs, never forward credentials to a returned URL.
    endpoint = f"/video-upload/{version}/{video_id}"
    request = Request("https://rupload.facebook.com" + endpoint, data=video,
                      headers={"Authorization": f"OAuth {token}", "Content-Type": "application/octet-stream",
                               "offset": "0", "file_size": str(len(video))}, method="POST")
    return graph_response(request, endpoint, timeout=60)


class PageConnection:
    def __init__(self, credentials):
        self.credentials = credentials
        self.lock = Lock()

    def status(self):
        saved = self.credentials.read(CREDENTIAL)
        return {"mode": "read_only", "version": saved.get("version", GRAPH_VERSION),
                "page_id": saved.get("page_id", ""), "page_name": saved.get("page_name", ""),
                "verified_at": saved.get("verified_at", "")}

    def connect(self, data):
        token = data.get("token", "")
        token = validate_token(token.strip() if isinstance(token, str) else token)
        version = data.get("version")
        page_id = data.get("page_id")
        if not isinstance(version, str) or not re.fullmatch(r"v[0-9]{1,3}\.0", version):
            raise ValueError("Enter the Graph API version selected in Explorer, such as v27.0.")
        if not isinstance(page_id, str) or not re.fullmatch(r"[0-9]{1,30}", page_id):
            raise ValueError("Enter the numeric Page asset ID from Meta Business Settings.")
        with self.lock:
            pinned = self.credentials.read(CREDENTIAL).get("page_id")
            if pinned and pinned != page_id:
                raise ValueError("Use the Page ID already pinned to this NextHaul workspace.")
            page_token = discover_page(version, token, page_id)
            self._verify(version, page_id, page_token)

    def recheck(self, _data):
        with self.lock:
            saved = self.credentials.read(CREDENTIAL)
            if not all(saved.get(field) for field in ("page_id", "version", "token")):
                raise ValueError("Connect NextHaul with a Graph API Explorer user token first.")
            self._verify(saved["version"], saved["page_id"], validate_token(saved["token"]))

    def _verify(self, version, page_id, page_token):
        name = verified_page_name(version, page_id, page_token)
        self.credentials.save(CREDENTIAL, {
            "token": page_token, "version": version, "page_id": page_id, "page_name": name,
            "verified_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        })
