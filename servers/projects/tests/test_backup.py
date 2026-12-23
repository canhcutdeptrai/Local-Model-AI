"""Kiểm thử sao lưu ngữ cảnh và lịch sử chat trên dữ liệu giả. Không đọc ~/.claude hay ~/.codex thật."""
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from projects_mcp import backup  # noqa: E402
from projects_mcp import config as hub_config  # noqa: E402
from projects_mcp.hub import Hub  # noqa: E402
from projects_mcp.server import handle  # noqa: E402

TOKEN = "ghp_" + "a1B2" * 10


def git(path, *args):
    return subprocess.run(["git", "-C", str(path), *args], check=True, capture_output=True, text=True).stdout


def lines(path, records):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(json.dumps(record, ensure_ascii=False) for record in records) + "\n", encoding="utf-8")


class BackupTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.base = Path(self.temp.name).resolve()
        self.root, self.claude, self.codex = self.base / "root", self.base / "claude", self.base / "codex"
        (self.root / "alpha").mkdir(parents=True)
        (self.root / "beta").mkdir()
        (self.root / "alpha" / "CLAUDE.md").write_text("# Alpha\nQuy ước của dự án.\n", encoding="utf-8")
        self.config = self.base / "hub.json"
        self.hub = Hub(self.root, self.base / "data", self.config, self.claude, self.codex)
        self.machine = self.hub.backup_status()["machine"]
        self.target = self.hub.backup_repo() / self.machine
        self.folder = self.claude / "projects" / backup.claude_folder(self.root / "alpha")
        (self.folder / "memory").mkdir(parents=True)
        (self.folder / "memory" / "MEMORY.md").write_text("- ghi nhớ\n", encoding="utf-8")
        self.claude_chat([("user", "Xin chào, sửa giúp lỗi đăng nhập"), ("assistant", "Đã sửa xong.")])

    def tearDown(self):
        self.temp.cleanup()

    def claude_chat(self, turns, session="11111111-aaaa-bbbb-cccc-000000000000", cwd=None):
        records = [{"type": "ai-title", "aiTitle": "Sửa lỗi đăng nhập"}]
        for role, text in turns:
            content = [{"type": "text", "text": text}]
            if role == "assistant":
                content = [{"type": "thinking", "thinking": "suy nghĩ riêng"}, *content,
                           {"type": "tool_use", "name": "Bash", "input": {"command": "cat .env"}}]
            records.append({"type": role, "cwd": str(cwd or self.root / "alpha"), "timestamp": "2026-12-20T03:00:00.000Z",
                            "message": {"role": role, "content": content}})
        records.append({"type": "user", "cwd": str(cwd or self.root / "alpha"), "timestamp": "2026-12-20T03:01:00.000Z",
                        "message": {"role": "user", "content": [
                            {"type": "tool_result", "content": "NOI_DUNG_TEP_BI_MAT"},
                            {"type": "text", "text": "<system-reminder>ghi chú của hệ thống</system-reminder>"}]}})
        lines(self.folder.parent / self.folder.name / f"{session}.jsonl", records)

    def read(self, rel):
        return (self.target / rel).read_text(encoding="utf-8")

    def test_context_and_chats_are_copied_per_project(self):
        lines(self.codex / "sessions" / "2026" / "12" / "21" / "rollout-2026-12-21T10-00-00-22222222-aaaa-bbbb-cccc-000000000000.jsonl", [
            {"type": "session_meta", "timestamp": "2026-12-21T03:00:00.000Z",
             "payload": {"id": "22222222-aaaa-bbbb-cccc-000000000000", "cwd": str(self.root / "beta" / "src"),
                         "timestamp": "2026-12-21T03:00:00.000Z"}},
            {"type": "response_item", "payload": {"type": "message", "role": "user",
                                                  "content": [{"type": "input_text", "text": "<environment_context>x</environment_context>"}]}},
            {"type": "response_item", "payload": {"type": "message", "role": "user",
                                                  "content": [{"type": "input_text", "text": "Thêm trang cài đặt"}]}},
            {"type": "response_item", "payload": {"type": "function_call", "name": "shell", "arguments": "{}"}},
            {"type": "response_item", "payload": {"type": "message", "role": "assistant",
                                                  "content": [{"type": "output_text", "text": "Đã thêm."}]}},
        ])
        self.hub.update_project({"name": "beta", "notes": "Ghi chú beta", "refs": ["https://example.com"]})
        run = self.hub.backup("cli")
        self.assertTrue(run["ok"], run)
        self.assertEqual(self.read("alpha/context/CLAUDE.md"), "# Alpha\nQuy ước của dự án.\n")
        self.assertEqual(self.read("alpha/context/memory/MEMORY.md"), "- ghi nhớ\n")
        chat = self.read("alpha/chats/claude/2026-12-20-11111111.md")
        self.assertIn("# Sửa lỗi đăng nhập", chat)
        self.assertIn("Xin chào, sửa giúp lỗi đăng nhập", chat)
        self.assertIn("Đã sửa xong.", chat)
        self.assertIn("_Công cụ đã dùng: Bash_", chat)
        for hidden in ("suy nghĩ riêng", "NOI_DUNG_TEP_BI_MAT", "ghi chú của hệ thống", "cat .env"):
            self.assertNotIn(hidden, chat)
        codex = self.read("beta/chats/codex/2026-12-21-22222222.md")
        self.assertIn("Thêm trang cài đặt", codex)
        self.assertIn("shell", codex)
        self.assertNotIn("environment_context", codex)
        self.assertIn("Ghi chú beta", self.read("beta/context/hub-notes.md"))
        self.assertIn("| alpha | 2 | 1 |", self.read("index.md"))
        self.assertEqual(self.hub.backup_status()["projects"]["beta"], {"context": 1, "chats": 1})
        self.assertEqual(run["git"], "đã commit")
        self.assertIn("sao lưu ngữ cảnh", git(self.hub.backup_repo(), "log", "--oneline"))
        self.assertIn(" OK cli ", (self.base / "data" / "backup-run.log").read_text(encoding="utf-8"))

    def test_secrets_are_masked_in_chats_and_block_context_files(self):
        self.claude_chat([("user", f"token của tôi là {TOKEN}, dùng nó nhé"), ("assistant", "Vâng.")])
        (self.root / "beta" / "AGENTS.md").write_text(f"Dùng {TOKEN} để đăng nhập\n", encoding="utf-8")
        run = self.hub.backup("cli")
        self.assertFalse(run["ok"])
        self.assertEqual(run["skipped"], ["beta/context/AGENTS.md"])
        self.assertFalse((self.target / "beta" / "context" / "AGENTS.md").exists())
        chat = self.read("alpha/chats/claude/2026-12-20-11111111.md")
        self.assertNotIn(TOKEN, chat)
        self.assertIn(backup.MASK, chat)
        self.assertGreaterEqual(run["masked"], 1)
        self.assertNotIn(TOKEN, subprocess.run(["git", "-C", str(self.hub.backup_repo()), "grep", "ghp_", "HEAD"],
                                               capture_output=True, text=True).stdout)

    def test_removed_sources_are_removed_and_unchanged_runs_commit_nothing(self):
        self.hub.backup("cli")
        again = self.hub.backup("cli")
        self.assertEqual((again["copied"], again["deleted"], again["git"]), (0, 0, "không có gì mới"))
        (self.folder / "memory" / "MEMORY.md").unlink()
        (self.root / "alpha" / "CLAUDE.md").write_text("# Alpha\nĐã đổi.\n", encoding="utf-8")
        third = self.hub.backup("cli")
        self.assertEqual((third["copied"], third["deleted"]), (3, 1))  # CLAUDE.md, index.md, shared-context.md
        self.assertFalse((self.target / "alpha" / "context" / "memory").exists())
        self.assertEqual(len(git(self.hub.backup_repo(), "log", "--oneline").splitlines()), 2)

    def test_dry_run_writes_nothing(self):
        run = self.hub.backup("cli", dry_run=True)
        self.assertGreater(run["copied"], 0)
        self.assertFalse(self.hub.backup_repo().exists())
        self.assertEqual(self.hub.store.read()["backups"], [])

    def test_sessions_outside_the_root_or_in_excluded_folders_are_left_out(self):
        self.claude_chat([("user", "việc riêng"), ("assistant", "ok")], "33333333-aaaa-bbbb-cccc-000000000000",
                         self.base / "noi-khac")
        self.claude_chat([("user", "dự án đã xóa"), ("assistant", "ok")], "44444444-aaaa-bbbb-cccc-000000000000",
                         self.root / "da-xoa")
        self.hub.backup("cli")
        files = sorted(path.relative_to(self.target).as_posix() for path in self.target.rglob("*.md"))
        self.assertNotIn("việc riêng", "".join(self.read(rel) for rel in files))
        self.assertIn("da-xoa/chats/claude/2026-12-20-44444444.md", files)

    def test_push_to_remote_and_merge_with_another_machine(self):
        remote = self.base / "remote.git"
        subprocess.run(["git", "init", "-q", "--bare", str(remote)], check=True)
        self.hub.config["backup"]["remote"] = str(remote)
        hub_config.write(self.hub.config, self.config)
        first = self.hub.backup("cli")
        self.assertTrue(first["ok"] and first["pushed"], first)
        self.assertIn(f"{self.machine}/alpha/context/CLAUDE.md", git(remote, "ls-tree", "-r", "--name-only", "main"))
        # Another machine pushes its own folder; this one must merge it instead of overwriting.
        other = self.base / "other"
        subprocess.run(["git", "clone", "-q", str(remote), str(other)], check=True, capture_output=True)
        (other / "may-khac").mkdir()
        (other / "may-khac" / "index.md").write_text("máy khác\n", encoding="utf-8")
        git(other, "add", "-A")
        subprocess.run(["git", "-C", str(other), "-c", "user.name=t", "-c", "user.email=t@example.com",
                        "commit", "-qm", "máy khác"], check=True)
        git(other, "push", "-q", "origin", "HEAD:main")
        (self.root / "alpha" / "CLAUDE.md").write_text("# Alpha\nBản mới.\n", encoding="utf-8")
        second = self.hub.backup("cli")
        self.assertTrue(second["ok"] and second["pushed"], second)
        tree = git(remote, "ls-tree", "-r", "--name-only", "main")
        self.assertIn("may-khac/index.md", tree)
        self.assertIn("Bản mới.", git(remote, "show", f"main:{self.machine}/alpha/context/CLAUDE.md"))
        no_push = self.hub.backup("cli", push=False)
        self.assertFalse(no_push["pushed"])

    def test_unreachable_remote_is_reported_and_backup_stays_local(self):
        self.hub.config["backup"]["remote"] = str(self.base / "khong-co.git")
        hub_config.write(self.hub.config, self.config)
        run = self.hub.backup("cli")
        self.assertFalse(run["ok"])
        self.assertIn("repo sao lưu", run["error"])
        self.assertTrue((self.target / "alpha" / "context" / "CLAUDE.md").is_file())
        self.assertEqual(len(git(self.hub.backup_repo(), "log", "--oneline").splitlines()), 1)

    def test_settings_are_validated_and_schedule_follows_them(self):
        self.assertTrue(self.hub.backup_due())
        self.hub.backup("schedule")
        self.assertFalse(self.hub.backup_due())
        self.hub.update_backup_settings({"enabled": True, "hours": 6, "remote": "https://github.com/ai-do/sao-luu.git"})
        self.assertEqual(json.loads(self.config.read_text(encoding="utf-8"))["backup"]["remote"],
                         "https://github.com/ai-do/sao-luu.git")
        for bad in ("https://ai:ghp_x@github.com/ai/repo.git", "ftp://x/y", "khong phai url"):
            with self.assertRaises(ValueError):
                self.hub.update_backup_settings({"enabled": True, "hours": 6, "remote": bad})
        with self.assertRaises(ValueError):
            self.hub.update_backup_settings({"enabled": True, "hours": 2, "remote": ""})
        self.hub.update_backup_settings({"enabled": False, "hours": 1, "remote": ""})
        self.assertFalse(self.hub.backup_due())

    def test_shared_context_points_at_every_project(self):
        self.hub.backup("cli")
        shared = self.read("shared-context.md")
        self.assertIn(f"- Thư mục dự án: `{self.root / 'alpha'}`", shared)
        self.assertIn(f"`{self.root / 'alpha' / 'CLAUDE.md'}`", shared)
        self.assertIn(str(self.target / "alpha" / "context" / "memory" / "MEMORY.md"), shared)
        self.assertIn("`chats/claude/2026-12-20-11111111.md`: Sửa lỗi đăng nhập", shared)
        self.assertIn("## beta", shared)
        self.assertEqual(self.hub.backup_files()["shared"], str(self.target / "shared-context.md"))

    def test_backed_up_files_can_be_listed_and_read_but_nothing_else(self):
        self.hub.backup("cli")
        files = {entry["path"]: entry for entry in self.hub.backup_files()["files"]}
        chat = files["alpha/chats/claude/2026-12-20-11111111.md"]
        self.assertEqual((chat["project"], chat["kind"], chat["title"]), ("alpha", "chat", "Sửa lỗi đăng nhập"))
        self.assertEqual(files["alpha/context/CLAUDE.md"]["kind"], "context")
        self.assertEqual(files["shared-context.md"]["kind"], "shared")
        self.assertIn("Đã sửa xong.", self.hub.backup_file("alpha/chats/claude/2026-12-20-11111111.md")["text"])
        (self.base / "ngoai.md").write_text("bí mật", encoding="utf-8")
        for bad in ("../../../ngoai.md", str(self.base / "ngoai.md"), "alpha/context/../../../../ngoai.md",
                    "../.git/config", "khong-co.md", "", None):
            with self.assertRaises(ValueError):
                self.hub.backup_file(bad)

    def test_changes_are_noticed_for_the_watch_mode(self):
        self.assertTrue(self.hub.changed())
        self.hub.backup("watch")
        self.assertFalse(self.hub.changed())
        self.claude_chat([("user", "câu mới"), ("assistant", "ok")], "55555555-aaaa-bbbb-cccc-000000000000")
        self.assertTrue(self.hub.changed())
        self.hub.backup("watch")
        self.assertFalse(self.hub.changed())
        (self.root / "beta" / "AGENTS.md").write_text("# Beta\n", encoding="utf-8")
        self.assertTrue(self.hub.changed())

    def test_project_with_backup_off_is_left_out_and_removed(self):
        self.hub.backup("cli")
        self.assertTrue((self.target / "alpha").is_dir())
        self.hub.update_project({"name": "alpha", "backup": False})
        run = self.hub.backup("cli")
        self.assertTrue(run["ok"], run)
        self.assertFalse((self.target / "alpha").exists())
        self.assertNotIn("alpha", self.read("shared-context.md"))
        self.assertNotIn("alpha", self.hub.backup_status()["projects"])
        self.claude_chat([("user", "câu mới"), ("assistant", "ok")], "66666666-aaaa-bbbb-cccc-000000000000")
        self.hub.backup("cli")
        self.assertFalse((self.target / "alpha").exists())
        self.hub.update_project({"name": "alpha", "backup": True})
        self.hub.backup("cli")
        self.assertTrue((self.target / "alpha" / "chats" / "claude" / "2026-12-20-66666666.md").is_file())

    def test_mcp_tools(self):
        def call(name):
            return handle(self.hub, {"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                                     "params": {"name": name, "arguments": {}}})["result"]
        done = call("backup_now")
        self.assertFalse(done["isError"], done)
        self.assertIn("Đã sao lưu 1 dự án", done["content"][0]["text"])
        self.assertIn("alpha: 2 tệp ngữ cảnh, 1 phiên chat", call("backup_status")["content"][0]["text"])


if __name__ == "__main__":
    unittest.main()
