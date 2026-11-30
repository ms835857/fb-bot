from unittest import TestCase
from unittest.mock import patch

from playwright.sync_api import sync_playwright

from src.dashboard.friend_schedule import FriendVerificationError, remove_friend
from src.steps.cleanup_common import SafetyStop


PROFILE = "https://www.facebook.com/test.person/"
NAME = "Test Person"
FRIENDS_LIST = "https://www.facebook.com/friends/list"


class FriendVerificationTest(TestCase):
    def check_removal(self, outcome):
        confirmations = []
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch()
            context = browser.new_context()
            context.add_cookies([{"name": "c_user", "value": "123", "url": "https://www.facebook.com/"}])
            page = context.new_page()

            def fulfill(route):
                url = route.request.url
                if url == PROFILE:
                    controls = "" if confirmations else """
                        <button id="friends">Friends</button>
                        <div id="menu" role="menuitem" hidden>Unfriend</div>
                        <div id="confirm" role="dialog" hidden>Unfriend
                          <button id="submit">Confirm</button></div>
                        <script>
                          friends.onclick = () => menu.hidden = false;
                          menu.onclick = () => document.querySelector("#confirm").hidden = false;
                          submit.onclick = () => fetch("/test-confirm", {method:"POST"}).then(r => r.text())
                            .then(message => { document.querySelector("#confirm").hidden = true; document.body.append(message); });
                        </script>"""
                    if outcome == "list_menu" and not confirmations:
                        controls = '<button>Friends</button>'
                    profile_name = f'<h1><a href="{PROFILE}">{NAME}</a><span> Profile</span></h1>'
                    if confirmations and outcome == "name_outside_heading":
                        profile_name = f'<div role="button"><span>{NAME}</span></div><h2>Intro</h2>'
                    html = f'<main>{profile_name}{controls}</main>'
                elif url == "https://www.facebook.com/test-confirm":
                    confirmations.append(url)
                    route.fulfill(body="Action blocked" if outcome == "blocked" else "")
                    return
                elif url == FRIENDS_LIST:
                    results = ("No friends to show" if outcome in ("removed", "name_outside_heading", "list_menu")
                               else f'<a href="{PROFILE}">{NAME}</a>')
                    if outcome == "list_menu" and not confirmations:
                        results = f"""<section><a href="{PROFILE}">{NAME}</a>
                            <button aria-label="More options" onclick="document.querySelector('#unfriend').hidden=false">•••</button>
                            </section>"""
                    html = f"""
                        <button role="menuitem" id="unfriend" hidden onclick="document.querySelector('#dialog').hidden=false">Unfriend Test</button>
                        <div id="dialog" role="dialog" hidden>Unfriend
                            <button onclick="fetch('/test-confirm', {{method:'POST'}}).then(() => document.querySelector('#dialog').hidden=true)">Confirm</button>
                        </div>
                        <main><input aria-label="Search through your friends list"><div id="results"></div></main>
                        <template id="response">{results}</template>
                        <script>
                          document.querySelector("input").oninput = event =>
                            results.replaceChildren(response.content.cloneNode(true));
                        </script>"""
                else:
                    route.abort()
                    return
                route.fulfill(content_type="text/html", body=html)

            page.route("**/*", fulfill)
            with patch("src.dashboard.friend_schedule.PROFILE_UPDATE_TIMEOUT", 350), \
                    patch("src.dashboard.friend_schedule.FRIEND_SEARCH_TIMEOUT", 500):
                if outcome in ("removed", "name_outside_heading", "list_menu"):
                    self.assertEqual(remove_friend(page, PROFILE, NAME), "removed")
                elif outcome == "blocked":
                    with self.assertRaises(SafetyStop):
                        remove_friend(page, PROFILE, NAME)
                else:
                    with self.assertRaises(FriendVerificationError):
                        remove_friend(page, PROFILE, NAME)
            self.assertEqual(len(confirmations), 1)
            browser.close()

    def test_missing_add_button_can_be_verified_from_friends_list(self):
        self.check_removal("removed")

    def test_profile_name_outside_heading_can_be_verified(self):
        self.check_removal("name_outside_heading")

    def test_profile_menu_missing_uses_the_exact_friend_list_row(self):
        self.check_removal("list_menu")

    def test_facebook_checkpoints_still_stop_the_run(self):
        self.check_removal("blocked")

    def test_friend_still_in_list_stops_without_retrying_removal(self):
        self.check_removal("still_listed")
