"""Kiểm thử lõi của hub trên các repo Git tạm. Chạy: python3 -m unittest discover -s servers/projects/tests"""
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from projects_mcp import config as hub_config  # noqa: E402
from projects_mcp.hub import Hub  # noqa: E402
from projects_mcp.server import handle  # noqa: E402


def git(path, *args):
    subprocess.run(["git", "-c", "user.name=Thử", "-c", "user.email=thu@example.com", "-c", "init.defaultBranch=main",
                    "-C", str(path), *args], check=True, capture_output=True)


class HubTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.base = Path(self.temp.name)
        self.root = self.base / "root"
        self.root.mkdir()
        self.config = self.base / "hub.json"
        self.hub = Hub(self.root, self.base / "data", self.config)

    def tearDown(self):
        self.temp.cleanup()

    def make_project(self, name):
        """A remote with one commit, a seed clone to push from, and the project clone the hub manages."""
        remote, seed = self.base / f"{name}.git", self.base / f"seed-{name}"
        self.base.joinpath(remote.name).mkdir()
        git(remote, "init", "--bare")
        subprocess.run(["git", "clone", "-q", str(remote), str(seed)], check=True, capture_output=True)
        (seed / "README.md").write_text("một\n", encoding="utf-8")
        git(seed, "add", "-A")
        git(seed, "commit", "-m", "Khởi tạo")
        git(seed, "push", "origin", "HEAD:main")
        subprocess.run(["git", "clone", "-q", str(remote), str(self.root / name)], check=True, capture_output=True)
        return seed

    def push_change(self, seed, file="README.md"):
        with open(seed / file, "a", encoding="utf-8") as handle_:
            handle_.write("thêm\n")
        git(seed, "add", "-A")
        git(seed, "commit", "-m", "Cập nhật")
        git(seed, "push", "origin", "HEAD:main")

    def commit_locally(self, name, file="rieng.txt"):
        (self.root / name / file).write_text("của tôi\n", encoding="utf-8")
        git(self.root / name, "add", "-A")
        git(self.root / name, "commit", "-m", "Commit trên máy")

    def test_disabled_project_is_never_pulled_or_pushed(self):
        seed_off, seed_on = self.make_project("tat"), self.make_project("bat")
        self.push_change(seed_off)
        self.push_change(seed_on)
        self.hub.update_project({"name": "tat", "enabled": False, "autoPush": True})
        run = self.hub.sync_all("schedule")
        self.assertEqual((run["projects"], run["updated"]), (1, 1))
        self.hub.cache.clear()
        project = self.hub.project("tat")
        self.assertEqual((project["enabled"], project["behind"], project["lastSync"]), (False, 0, None))  # never fetched
        for attempt in (lambda: self.hub.sync("tat", force=True), lambda: self.hub.start_sync("tat")):
            with self.assertRaises(ValueError):
                attempt()
        self.hub.update_project({"name": "tat", "enabled": True})
        self.assertEqual(self.hub.sync("tat")["state"], "updated")
        with self.assertRaises(ValueError):
            self.hub.update_project({"name": "tat", "enabled": "không"})

    def test_auto_push_sends_local_commits_only_when_it_is_on(self):
        self.make_project("day")
        self.commit_locally("day")
        self.assertEqual(self.hub.sync("day", force=True)["state"], "current")  # off by default, even by hand
        self.assertEqual(self.hub.project("day")["ahead"], 1)
        self.hub.update_project({"name": "day", "autoPush": True})
        run = self.hub.sync_all("schedule")
        self.assertEqual((run["pushed"], run["ok"]), (1, True))
        self.hub.cache.clear()
        self.assertEqual(self.hub.project("day")["ahead"], 0)
        log = subprocess.run(["git", "-C", str(self.base / "day.git"), "log", "--format=%s", "main"],
                             capture_output=True, text=True).stdout
        self.assertIn("Commit trên máy", log)
        self.assertEqual(self.hub.store.read()["log"][0]["state"], "pushed")

    def test_auto_push_never_forces_over_a_diverged_remote(self):
        seed = self.make_project("lech")
        self.commit_locally("lech")
        self.push_change(seed)
        self.hub.update_project({"name": "lech", "autoPush": True})
        self.assertEqual(self.hub.sync("lech", force=True)["state"], "diverged")
        log = subprocess.run(["git", "-C", str(self.base / "lech.git"), "log", "--format=%s", "main"],
                             capture_output=True, text=True).stdout
        self.assertNotIn("Commit trên máy", log)

    def test_clean_project_is_fast_forwarded(self):
        seed = self.make_project("sach")
        self.push_change(seed)
        result = self.hub.sync("sach")
        self.assertEqual(result["state"], "updated")
        self.assertEqual(self.hub.project("sach")["behind"], 0)
        self.assertEqual(self.hub.store.read()["log"][0]["project"], "sach")

    def test_dirty_project_is_left_alone_on_schedule(self):
        seed = self.make_project("do")
        self.push_change(seed)
        (self.root / "do" / "README.md").write_text("sửa trên máy\n", encoding="utf-8")
        self.assertEqual(self.hub.sync("do")["state"], "skipped")
        self.assertEqual((self.root / "do" / "README.md").read_text(encoding="utf-8"), "sửa trên máy\n")

    def test_manual_sync_never_overwrites_overlapping_changes(self):
        seed = self.make_project("trung")
        self.push_change(seed)
        (self.root / "trung" / "README.md").write_text("sửa trên máy\n", encoding="utf-8")
        self.assertEqual(self.hub.sync("trung", force=True)["state"], "skipped")
        self.assertEqual((self.root / "trung" / "README.md").read_text(encoding="utf-8"), "sửa trên máy\n")

    def test_manual_sync_updates_when_changes_do_not_overlap(self):
        seed = self.make_project("khac")
        self.push_change(seed)
        (self.root / "khac" / "ghi-chu.txt").write_text("tệp mới\n", encoding="utf-8")
        git(self.root / "khac", "add", "-A")
        self.assertEqual(self.hub.sync("khac", force=True)["state"], "updated")
        self.assertTrue((self.root / "khac" / "ghi-chu.txt").exists())

    def test_diverged_branch_is_reported_not_merged(self):
        seed = self.make_project("lech")
        self.push_change(seed)
        project = self.root / "lech"
        (project / "rieng.txt").write_text("riêng\n", encoding="utf-8")
        git(project, "add", "-A")
        git(project, "commit", "-m", "Commit riêng")
        self.assertEqual(self.hub.sync("lech")["state"], "diverged")

    def test_auto_update_off_only_fetches(self):
        seed = self.make_project("tat")
        self.push_change(seed)
        self.hub.update_project({"name": "tat", "autoUpdate": False})
        self.assertEqual(self.hub.sync("tat")["state"], "behind")
        self.assertEqual(self.hub.project("tat")["behind"], 1)

    def test_round_is_recorded_in_state_and_run_log(self):
        self.make_project("mot")
        (self.root / "thuong").mkdir()
        run = self.hub.sync_all("cli")
        self.assertTrue(run["ok"])
        self.assertEqual((run["projects"], run["current"]), (1, 1))
        self.assertEqual(self.hub.store.read()["runs"][0]["trigger"], "cli")
        self.assertIn(" OK cli ", self.hub.store.run_log.read_text(encoding="utf-8"))
        self.assertFalse(self.hub.due())

    def test_notes_and_refs_are_validated_and_shared_between_processes(self):
        (self.root / "thuong").mkdir()
        self.hub.update_project({"name": "thuong", "notes": "Ghi chú", "refs": ["https://example.com"]})
        other = Hub(self.root, self.base / "data", self.config)
        self.assertEqual(other.project("thuong")["notes"], "Ghi chú")
        with self.assertRaises(ValueError):
            self.hub.update_project({"name": "thuong", "refs": [""]})
        with self.assertRaises(ValueError):
            self.hub.update_project({"name": "../ngoai", "notes": "x"})

    def test_sync_settings_are_written_to_the_config_file(self):
        self.hub.update_sync_settings({"enabled": False, "minutes": 30})
        self.assertEqual(json.loads(self.config.read_text(encoding="utf-8"))["sync"], {"enabled": False, "minutes": 30})
        self.assertEqual(hub_config.load(self.config)["root"], "..")
        with self.assertRaises(ValueError):
            self.hub.update_sync_settings({"enabled": True, "minutes": 7})

    def test_excluded_and_hidden_folders_are_not_projects(self):
        for name in ("giu", "bo", ".an"):
            (self.root / name).mkdir()
        self.config.write_text(json.dumps({"exclude": ["bo"]}), encoding="utf-8")
        hub = Hub(self.root, self.base / "data", self.config)
        self.assertEqual([project["name"] for project in hub.projects()], ["giu"])

    def test_mcp_lists_tools_and_reports_tool_errors(self):
        self.make_project("mot")
        ready = handle(self.hub, {"jsonrpc": "2.0", "id": 1, "method": "initialize",
                                  "params": {"protocolVersion": "2025-06-18"}})
        self.assertEqual(ready["result"]["serverInfo"]["name"], "projects")
        self.assertIsNone(handle(self.hub, {"jsonrpc": "2.0", "method": "notifications/initialized"}))
        names = [tool["name"] for tool in handle(self.hub, {"id": 2, "method": "tools/list"})["result"]["tools"]]
        self.assertIn("sync_all", names)
        listed = handle(self.hub, {"id": 3, "method": "tools/call", "params": {"name": "list_projects"}})
        self.assertIn("mot: nhánh main, khớp với remote", listed["result"]["content"][0]["text"])
        missing = handle(self.hub, {"id": 4, "method": "tools/call",
                                    "params": {"name": "get_project", "arguments": {"name": "khong-co"}}})
        self.assertTrue(missing["result"]["isError"])
        self.assertIn("error", handle(self.hub, {"id": 5, "method": "khong/co"}))


if __name__ == "__main__":
    unittest.main()
