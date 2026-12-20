"""Offline regression tests for v1.0.1. All credential files live in temp directories."""
import base64
import datetime
import json
import os
from pathlib import Path
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch, Mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
import server as srv
import main


class StoreTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)
        srv.set_data_dir(temp.name)
        self.store = srv.CREDS
        self.path = Path(self.store.file_path)
        srv.yt_clear_search_cache()

    def reload(self):
        return srv.CredentialStore(str(self.folder))

    def login(self):
        self.store.set_twitch_tokens("client", "old-access", "old-refresh", 3600, "viewer", "Viewer")

    def test_legacy_dpapi_and_portable(self):
        self.path.write_text(json.dumps({
            "youtube_api_key_enc": srv._dpapi_protect("dummy-key"),
            "youtube_poll_min_sec": 15, "youtube_quota_used": 101,
            "youtube_quota_day": srv._today_key(),
            "twitch_access_token_enc": srv._dpapi_protect("access"),
            "twitch_refresh_token_enc": srv._dpapi_protect("refresh"),
            "twitch_user_login": "viewer", "twitch_expires_at": 100,
        }))
        existing = self.reload()
        self.assertEqual(existing.get_youtube_config(), ("dummy-key", 15))
        self.assertTrue(existing.get_public_status()["twitchLoggedIn"])
        self.assertEqual(existing.get_twitch_auth()["refresh_token"], "refresh")
        self.assertEqual(existing.get_usage()["units"], 0)
        srv.set_data_dir(str(self.folder))
        srv.set_data_dir(str(self.folder / "portable"))
        srv.CREDS.set_youtube_config(None, 10)
        self.assertFalse(srv.CREDS.get_public_status()["twitchLoggedIn"])
        self.assertEqual(srv.CREDS.get_youtube_config(), ("", 10))
        self.assertEqual(self.reload().get_youtube_config(), ("dummy-key", 15))

    def test_no_fallback_to_unrelated_running_instance(self):
        with patch.object(main, "check_existing_server", return_value=True) as probe:
            self.assertIsNone(main.find_running_port(str(self.folder / "runtime.json")))
            probe.assert_not_called()

    def test_legacy_migration_preserves_on_failure(self):
        legacy = "plain:" + base64.b64encode(b"dummy").decode()
        self.path.write_text(json.dumps({"youtube_api_key_enc": legacy}))
        with patch.object(os, "replace", side_effect=PermissionError):
            store = self.reload()
        self.assertEqual(store.get_youtube_config()[0], "dummy")
        self.assertTrue(store.get_public_status()["credentialWarning"])
        store.retry_pending()
        self.assertNotIn("plain:", self.path.read_text())
        self.assertIn("dpapi:", self.path.read_text())
        self.assertEqual(self.reload().get_youtube_config()[0], "dummy")

    def test_failed_encryption_never_writes_plaintext(self):
        self.store.set_youtube_config("original", 0)
        before = self.path.read_bytes()
        with patch.object(srv.sys, "platform", "unsupported"):
            with self.assertRaises(srv.CredentialError):
                self.store.set_youtube_config("new-secret", 15)
        self.assertEqual(self.store.get_youtube_config(), ("original", 0))
        self.assertEqual(before, self.path.read_bytes())

    def test_corrupt_file_is_not_replaced(self):
        self.path.write_text("{broken")
        store = self.reload()
        self.assertTrue(store.get_public_status()["credentialWarning"])
        with self.assertRaises(srv.CredentialError):
            store.set_youtube_config(None, 15)
        store.add_youtube_quota(25)
        self.assertEqual(self.path.read_text(), "{broken")

    def test_unreadable_key_preserved_during_token_save(self):
        self.login()
        payload = json.loads(self.path.read_text())
        payload["youtube_api_key_enc"] = "dpapi:invalid"
        self.path.write_text(json.dumps(payload))
        store = self.reload()
        self.assertTrue(store.get_public_status()["credentialWarning"])
        store.set_twitch_tokens("client", "new", "rotated", 3600, "viewer", "Viewer")
        self.assertEqual(json.loads(self.path.read_text())["youtube_api_key_enc"], "dpapi:invalid")
        self.assertEqual(self.reload().get_twitch_auth()["refresh_token"], "rotated")
        with self.assertRaises(srv.CredentialError):
            store.set_youtube_config("", None)

    def test_failed_delete_does_not_report_success_or_revoke(self):
        self.login()
        self.store.set_youtube_config("keep", 15)
        with patch.object(os, "replace", side_effect=PermissionError), patch.object(srv, "_http_request_json") as request:
            with self.assertRaises(srv.CredentialError):
                self.store.set_youtube_config("", None)
            with self.assertRaises(srv.CredentialError):
                srv.twitch_revoke_current_token()
            request.assert_not_called()
        for store in (self.store, self.reload()):
            self.assertEqual(store.get_youtube_config(), ("keep", 15))
            self.assertTrue(store.get_public_status()["twitchLoggedIn"])
        self.assertEqual(list(self.folder.iterdir()), [self.path])

    def test_manual_delete_is_scoped(self):
        self.login()
        self.store.set_youtube_config("keep", 15)
        with patch.object(srv, "_http_request_json", return_value=(500, {})):
            self.assertFalse(srv.twitch_revoke_current_token())
        self.assertEqual(self.reload().get_youtube_config(), ("keep", 15))
        self.assertFalse(self.reload().get_public_status()["twitchLoggedIn"])
        self.login()
        self.store.set_youtube_config("", None)
        self.assertTrue(self.reload().get_public_status()["twitchLoggedIn"])
        self.assertEqual(self.reload().get_youtube_config(), ("", 15))

    def test_refresh_error_does_not_log_out(self):
        self.login()
        for response in [(400, {}), (401, {}), (503, {}), TimeoutError()]:
            srv.CREDS = self.reload()
            with patch.object(srv, "_http_request_json", side_effect=[response]) as request:
                srv.twitch_refresh_token_if_needed(force=True)
                srv.twitch_refresh_token_if_needed(force=True)
                request.assert_called_once()
            self.assertEqual(self.reload().get_twitch_auth()["refresh_token"], "old-refresh")
            self.assertTrue(srv.CREDS.get_public_status()["twitchLoggedIn"])

    def test_refresh_rotation_and_pending_retry(self):
        self.login()
        response = (200, {"access_token": "new", "refresh_token": "rotated"})
        with patch.object(srv, "_http_request_json", return_value=response) as http:
            with patch.object(os, "replace", side_effect=PermissionError):
                self.assertEqual(srv.twitch_refresh_token_if_needed(True, "old-access"), ("viewer", "new"))
            self.assertTrue(self.store.get_public_status()["credentialWarning"])
            self.assertEqual(srv.twitch_refresh_token_if_needed(True, "old-access"), ("viewer", "new"))
            http.assert_called_once()
        self.store.retry_pending()
        self.assertFalse(self.store.get_public_status()["credentialWarning"])
        self.assertEqual(self.reload().get_twitch_auth()["refresh_token"], "rotated")

    def test_late_refresh_is_discarded(self):
        self.login()
        def delayed_response(*args, **kwargs):
            self.store.clear_twitch_tokens()
            return 200, {"access_token": "late", "refresh_token": "late-refresh"}
        with patch.object(srv, "_http_request_json", side_effect=delayed_response):
            self.assertEqual(srv.twitch_refresh_token_if_needed(True), ("", ""))
        self.assertFalse(self.reload().get_public_status()["twitchLoggedIn"])

    def test_usage_is_separate_persistent_and_rolls_over(self):
        self.store.set_youtube_config("keep", 10)
        before = self.path.read_bytes()
        self.store.add_youtube_quota(0, searches=1)
        self.store.add_youtube_quota(25)
        self.assertEqual(before, self.path.read_bytes())
        self.assertEqual(self.reload().get_usage(), {"day": srv._today_key(), "units": 25, "search": 1})
        with patch.object(srv, "_today_key", return_value="2099-01-01"):
            self.assertEqual(self.store.get_usage(), {"day": "2099-01-01", "units": 0, "search": 0})
        for month, offset in ((1, -8), (7, -7)):
            local = datetime.datetime(2026, month, 1, tzinfo=srv.PACIFIC)
            self.assertEqual(local.utcoffset(), datetime.timedelta(hours=offset))

    def test_search_and_open_share_metadata(self):
        self.store.set_youtube_config("test", 0)
        vid = "abcdefghijk"
        responses = [(200, {"items": [{"id": {"videoId": vid}}]}),
                     (200, {"items": [{"id": vid, "snippet": {"liveBroadcastContent": "live"},
                                       "liveStreamingDetails": {"activeLiveChatId": "chat"}}]})]
        with patch.object(srv, "_http_request_json", side_effect=responses) as request:
            for _ in range(2):
                self.assertEqual(srv.yt_api_search_live("query")[0]["videoId"], vid)
            self.assertEqual(srv.yt_api_get_video_info(vid, "test")["activeLiveChatId"], "chat")
            self.assertEqual(request.call_count, 2)
        self.assertEqual(self.store.get_usage(), {"day": srv._today_key(), "units": 1, "search": 1})

    def test_last_subscriber_stops_chat_without_clearing_key(self):
        self.store.set_youtube_config("keep", 0)
        with patch.object(srv.ChatChannelWorker, "_run", return_value=None):
            one, q1 = srv.HUB.subscribe("youtube", "abc")
            two, q2 = srv.HUB.subscribe("youtube", "abc")
            self.assertIs(one, two)
            srv.HUB.unsubscribe(one, q1, explicit=True)
            self.assertFalse(one.stop_event.is_set())
            srv.HUB.unsubscribe(two, q2, explicit=True)
            self.assertTrue(one.stop_event.is_set())
        self.assertEqual(self.store.get_youtube_config(), ("keep", 0))

    def test_idle_backoff_and_end_stop(self):
        self.store.set_youtube_config("keep", 0)
        worker = Mock(target="abcdefghijk", key="youtube:abcdefghijk", lock=threading.Lock())
        worker.stop_event = threading.Event()
        def wait(seconds=None):
            if seconds is None:
                worker.stop_event.set()
        worker.wake_event.wait.side_effect = wait
        worker.wake_event.is_set.return_value = False
        with patch.object(srv, "yt_api_get_video_info", side_effect=[{}, {}, {}, {"ended": True}]) as meta:
            srv.ChatChannelWorker._run_youtube_official_api(worker)
        self.assertEqual([c.args for c in worker.wake_event.wait.call_args_list], [(30,), (60,), (120,), ()])
        self.assertFalse(meta.call_args_list[0].kwargs["force"])
        self.assertTrue(meta.call_args_list[1].kwargs["force"])

    def test_quota_error_waits_for_reset_and_retains_key(self):
        self.store.set_youtube_config("keep", 0)
        worker = Mock(target="abcdefghijk")
        worker.stop_event.is_set.side_effect = [False, True]
        worker.wake_event.is_set.return_value = False
        with patch.object(srv, "_http_request_json", return_value=(403, {"error": {"errors": [{"reason": "quotaExceeded"}]}})):
            srv.ChatChannelWorker._run_youtube_official_api(worker)
        worker.wake_event.wait.assert_called_once()
        self.assertGreater(worker.wake_event.wait.call_args.args[0], 0)
        self.assertEqual(self.reload().get_youtube_config(), ("keep", 0))


if __name__ == "__main__":
    unittest.main()
