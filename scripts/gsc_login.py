#!/usr/bin/env python3
"""Log this machine into the Google Search Console API, once.

Run:  python scripts/gsc_login.py

Two ways in, tried in this order:

  1. SERVICE ACCOUNT  ~/.config/gsc/service_account.json
     No browser, no expiry, works unattended. Needs the service account's
     email added as a user inside Search Console itself -- Google Cloud IAM
     grants nothing in Search Console, the property owner does.

  2. OAUTH DESKTOP CLIENT  ~/.config/gsc/client_secret.json
     Opens a browser once; the refresh token lands in ~/.config/gsc/token.json.

Read-only scope either way: this can list properties and read performance
rows. It cannot change anything.
"""
import os
import sys
from pathlib import Path

SCOPES = ["https://www.googleapis.com/auth/webmasters.readonly"]
HOME = Path.home() / ".config" / "gsc"
SERVICE = HOME / "service_account.json"
CLIENT = HOME / "client_secret.json"
TOKEN = HOME / "token.json"

SETUP = f"""
No credential found. Put ONE of these in place:

=== A. Service account (recommended: no browser, never expires) ===

 1. Download its key:
    https://console.cloud.google.com/iam-admin/serviceaccounts
    -> click the service account -> Keys -> Add key -> Create new key
    -> JSON -> Create.  It downloads immediately.

 2. Move it here:
    mkdir -p {HOME}
    mv ~/Downloads/*.json {SERVICE}

 3. Grant it access INSIDE Search Console (this is the step people miss --
    a Cloud IAM role does nothing here):
    https://search.google.com/search-console/users
    -> Add user -> paste the service account's email -> Permission: Full

 4. Enable the API on the same Cloud project:
    https://console.cloud.google.com/apis/library/searchconsole.googleapis.com

=== B. OAuth desktop client (browser sign-in) ===

 1. Enable the API (link above).
 2. https://console.cloud.google.com/apis/credentials
    -> Create credentials -> OAuth client ID -> Desktop app -> Download JSON
 3. mv ~/Downloads/client_secret_*.json {CLIENT}

Then run this script again.
"""


def credentials():
    """Service account if present, else the browser flow."""
    if SERVICE.exists():
        from google.oauth2 import service_account
        return service_account.Credentials.from_service_account_file(
            str(SERVICE), scopes=SCOPES), "service account"

    if not CLIENT.exists():
        return None, None

    from google.auth.transport.requests import Request
    from google.oauth2.credentials import Credentials
    from google_auth_oauthlib.flow import InstalledAppFlow
    creds = None
    if TOKEN.exists():
        creds = Credentials.from_authorized_user_file(str(TOKEN), SCOPES)
    if creds and creds.expired and creds.refresh_token:
        creds.refresh(Request())
    if not creds or not creds.valid:
        flow = InstalledAppFlow.from_client_secrets_file(str(CLIENT), SCOPES)
        # A browser window opens. Approve there; this returns when it closes.
        creds = flow.run_local_server(port=0, prompt="consent",
                                      open_browser=True)
        TOKEN.write_text(creds.to_json())
        os.chmod(TOKEN, 0o600)
    return creds, "oauth"


def main() -> int:
    HOME.mkdir(parents=True, exist_ok=True)
    os.chmod(HOME, 0o700)
    creds, how = credentials()
    if creds is None:
        print(SETUP)
        return 1

    from googleapiclient.discovery import build
    svc = build("searchconsole", "v1", credentials=creds,
                cache_discovery=False)
    sites = svc.sites().list().execute().get("siteEntry", [])
    if not sites:
        who = getattr(creds, "service_account_email", "this account")
        print(f"Authenticated ({how}), but Search Console shows NO properties "
              f"for {who}.\n\n"
              f"If this is a service account, the missing step is almost "
              f"always the grant:\n"
              f"  https://search.google.com/search-console/users\n"
              f"  -> Add user -> {who} -> Full\n")
        return 1
    print(f"Logged in via {how}.\n\nProperties readable:")
    for s in sites:
        print(f"  {s['siteUrl']:<48} {s.get('permissionLevel', '')}")
    print("\nNext: python scripts/gsc_pull.py")
    return 0


if __name__ == "__main__":
    sys.exit(main())
