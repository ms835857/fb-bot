"""Store one reusable Page token for NextHaul's verified publishing destination."""

import re
import time
from datetime import datetime, timezone

from .next_haul_meta import (
    ALLOWED_SCOPES, PUBLISH_SCOPE, READ_SCOPES, discover_page, exchange_user_token,
    graph_get, validate_token, verified_page_name,
)

CREDENTIAL = "facebook-page-publishing"
REQUIRED_SCOPES = READ_SCOPES | {PUBLISH_SCOPE}


def submitted_text(data, field):
    value = data.get(field)
    return value.strip() if isinstance(value, str) else ""


def validate_page_grant(details, app_id, page_id):
    if (not isinstance(details, dict) or details.get("is_valid") is not True
            or details.get("type") != "PAGE" or str(details.get("app_id")) != app_id):
        raise ValueError("Meta did not verify a valid Page token from the selected app.")
    if details.get("profile_id") is not None and str(details["profile_id"]) != page_id:
        raise ValueError("Meta returned a token for a different Page.")
    scopes = details.get("scopes")
    if not isinstance(scopes, list) or not all(isinstance(scope, str) for scope in scopes):
        raise ValueError("Meta did not return the Page token's permissions.")
    if not REQUIRED_SCOPES <= set(scopes) <= ALLOWED_SCOPES | {PUBLISH_SCOPE}:
        raise ValueError("The Page token must have the two Page read permissions and pages_manage_posts.")
    granular = details.get("granular_scopes", [])
    if not isinstance(granular, list) or not all(isinstance(grant, dict) for grant in granular):
        raise ValueError("Meta returned invalid Page authorization details.")
    for grant in granular:
        targets = grant.get("target_ids")
        if grant.get("scope") in REQUIRED_SCOPES and targets is not None:
            if not isinstance(targets, list) or page_id not in map(str, targets):
                raise ValueError("The publishing permissions do not cover the verified NextHaul Page.")
    expiry = details.get("expires_at")
    data_expiry = details.get("data_access_expires_at", 0)
    for value in (expiry, data_expiry):
        if type(value) is not int or not 0 <= value <= 253402300799 or (value and value <= time.time()):
            raise ValueError("Meta did not confirm a usable Page token expiration.")
    return expiry, data_expiry


class PublishingConnection:
    def __init__(self, meta):
        self.meta = meta
        self.credentials = meta.credentials

    def status(self):
        saved = self.credentials.read(CREDENTIAL)
        if not saved or saved.get("page_id") != self.meta.status()["page_id"]:
            return None
        return {field: saved.get(field, "") for field in
                ("page_id", "page_name", "app_id", "verified_at", "expires_at", "data_access_expires_at")}

    def connect(self, data):
        app_id = submitted_text(data, "app_id")
        secret = submitted_text(data, "app_secret")
        if not re.fullmatch(r"[0-9]{1,30}", app_id) or not re.fullmatch(r"[A-Za-z0-9_-]{16,128}", secret):
            raise ValueError("Enter the App ID and App Secret from Meta App settings → Basic.")
        token = validate_token(submitted_text(data, "token"))
        with self.meta.lock:
            meta = self.meta.status()
            page_id, version = meta["page_id"], meta["version"]
            if not page_id or not meta["verified_at"]:
                raise ValueError("Verify the read-only NextHaul Page connection first.")
            existing = self.status()
            if existing and existing["app_id"] != app_id:
                raise ValueError("Use the Meta app already recorded for this publishing connection.")
            long_user = exchange_user_token(version, app_id, secret, token)
            page_token = discover_page(version, long_user, page_id, publishing=True)
            details = graph_get(version, "debug_token", long_user, input_token=page_token).get("data")
            expiry, data_expiry = validate_page_grant(details, app_id, page_id)
            name = verified_page_name(version, page_id, page_token)
            self.credentials.save(CREDENTIAL, {
                "token": page_token, "page_id": page_id, "page_name": name, "app_id": app_id,
                "verified_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                "expires_at": str(expiry), "data_access_expires_at": str(data_expiry),
            })

    def token_for(self, page_id):
        saved = self.credentials.read(CREDENTIAL)
        if not saved or saved.get("page_id") != page_id:
            raise ValueError("Connect publishing once or enter a fresh Explorer user token for this test.")
        for field in ("expires_at", "data_access_expires_at"):
            expiry = saved.get(field, "")
            if not re.fullmatch(r"[0-9]{1,12}", expiry) or (int(expiry) and int(expiry) <= time.time()):
                raise ValueError("The saved publishing credential needs reauthorization in Publishing connection.")
        return validate_token(saved.get("token"))
