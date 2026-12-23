"""Kiểm thử chỉ mục ngữ cảnh trên dữ liệu giả."""
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from projects_mcp import context  # noqa: E402
from projects_mcp.hub import Hub  # noqa: E402
from projects_mcp.server import TOOLS, handle  # noqa: E402

TOKEN = "ghp_" + "a1B2" * 10


def call(hub, name, **arguments):
    result = handle(hub, {"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                          "params": {"name": name, "arguments": arguments}})["result"]
    return result["content"][0]["text"], result["isError"]


class ChunkTest(unittest.TestCase):
    def test_chunks_follow_headings_and_keep_code_blocks_whole(self):
        code = "```\n" + "\n\n".join(f"dòng {number}" for number in range(40)) + "\n```"
        pieces = context.chunk(f"# Một\n\nđoạn đầu\n\n## Hai\n\n{code}\n\n# Không phải tiêu đề trong mã\n\ncuối")
        self.assertEqual([heading for heading, _ in pieces], ["Một", "Hai", "Không phải tiêu đề trong mã"])
        self.assertIn(code, pieces[1][1])

    def test_no_chunk_is_larger_than_the_limit(self):
        text = "# Dài\n\n" + "\n\n".join("đoạn văn tiếng Việt " * 30 for _ in range(60)) + "\n\n" + "x" * 20000
        pieces = context.chunk(text)
        self.assertGreater(len(pieces), 5)
        self.assertTrue(all(context.size(body) <= context.MAX_CHUNK_BYTES for _, body in pieces))
        self.assertEqual(sum(len(body) for _, body in pieces if set(body) == {"x"}), 20000)

    def test_fold_keeps_length(self):
        self.assertEqual(context.fold("Đăng nhập"), "dang nhap")


class ContextTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.base = Path(self.temp.name).resolve()
        self.root = self.base / "root"
        (self.root / "alpha").mkdir(parents=True)
        (self.root / "beta").mkdir()
        (self.root / "alpha" / "CLAUDE.md").write_text(
            "# Alpha\n\n## Đăng nhập\n\nNgười dùng đăng nhập bằng mã OTP qua hàm verifyOtpToken.\n\n"
            "## Triển khai\n\nChạy make deploy sau khi kiểm thử xong.\n", encoding="utf-8")
        (self.root / "beta" / "AGENTS.md").write_text("# Beta\n\nBáo cáo doanh thu theo quý.\n", encoding="utf-8")
        self.hub = Hub(self.root, self.base / "data", self.base / "hub.json", self.base / "claude", self.base / "codex")

    def tearDown(self):
        self.temp.cleanup()

    def hits(self, query, project=None):
        return self.hub.search(query, project)[0]["hits"]

    def test_backup_fills_the_index_and_search_ignores_marks(self):
        self.assertTrue(self.hub.backup("cli", push=False)["ok"])
        for query in ("đăng nhập", "dang nhap", "DANG NHAP otp"):
            hit = self.hits(query)[0]
            self.assertEqual((hit["project"], hit["label"], hit["heading"]), ("alpha", "alpha/context/CLAUDE.md", "Đăng nhập"))
            self.assertIn("mã OTP", hit["snippet"])
        self.assertLessEqual(context.size(self.hits("otp")[0]["snippet"]), context.SNIPPET_MAX_BYTES + 8)

    def test_search_finds_part_of_a_name_and_stays_in_one_project(self):
        self.hub.backup("cli", push=False)
        self.assertEqual(self.hits("OtpTok")[0]["heading"], "Đăng nhập")
        self.assertEqual(self.hits("doanh thu", "alpha"), [])
        self.assertEqual(self.hits("doanh thu", "beta")[0]["project"], "beta")
        self.assertEqual(self.hits("đăng nhập bằng mã passkey")[0]["heading"], "Đăng nhập")  # one word may be missing
        self.assertEqual(self.hits("doanh thu vân tay"), [])
        self.assertEqual(self.hits('"; DROP TABLE sources; -- AND OR NOT ('), [])
        with self.assertRaises(ValueError):
            self.hub.search("otp", "khong-co")
        with self.assertRaises(ValueError):
            self.hub.search(["  "])

    def test_index_follows_the_backup(self):
        self.hub.backup("cli", push=False)
        (self.root / "alpha" / "CLAUDE.md").write_text("# Alpha\n\nĐổi sang đăng nhập bằng passkey.\n", encoding="utf-8")
        (self.root / "beta" / "AGENTS.md").unlink()
        self.hub.backup("cli", push=False)
        self.assertEqual(self.hits("otp"), [])
        self.assertTrue(self.hits("passkey"))
        self.assertEqual(self.hits("doanh thu"), [])
        self.assertEqual(self.hub.reindex(), {"indexed": 0, "removed": 0})
        self.hub.purge_index()
        self.assertEqual(self.hub.context_stats()["sources"], 0)
        self.assertGreater(self.hub.reindex()["indexed"], 0)
        self.assertTrue(self.hits("passkey"))

    def test_manual_text_survives_reindex_and_secrets_are_masked(self):
        done = self.hub.index_text("alpha", "nhật ký", f"# Log\n\nkết nối thất bại, token {TOKEN}\n")
        self.assertEqual(done["masked"], 1)
        self.hub.backup("cli", push=False)
        hit = self.hits("that bai", "alpha")[0]
        self.assertEqual(hit["label"], "manual/nhật ký")
        self.assertNotIn(TOKEN, hit["snippet"])
        self.assertEqual(self.hub.purge_index("alpha", "manual/nhật ký"), {"removed": 1})
        self.assertEqual(self.hits("that bai"), [])

    def test_index_file_must_be_inside_the_project(self):
        (self.base / "ngoai.md").write_text("bí mật bên ngoài", encoding="utf-8")
        with self.assertRaises(ValueError):
            self.hub.index_text("alpha", "ngoài", path="../../ngoai.md")
        self.assertEqual(self.hub.index_text("alpha", "trong", path="CLAUDE.md")["chunks"], 3)

    def test_execute_returns_small_output_whole_and_large_output_as_matches(self):
        text, failed = call(self.hub, "ctx_execute", project="alpha", code="echo xin chào; pwd")
        self.assertFalse(failed)
        self.assertIn("xin chào", text)
        self.assertIn(str(self.root / "alpha"), text)
        script = "for n in range(3000):\n    print('# Mục', n)\n    print('dòng thường', n)\nprint('# Kết quả')\nprint('LỖI: thiếu cột ngày_tạo')"
        text, failed = call(self.hub, "ctx_execute", project="alpha", language="python", code=script,
                            intent="lỗi thiếu cột")
        self.assertFalse(failed)
        self.assertLess(context.size(text), context.OUTPUT_CAP)
        self.assertIn("thiếu cột ngày_tạo", text)
        self.assertIn("ctx_search", text)
        self.assertTrue(self.hits("ngay_tao", "alpha"))
        stats = self.hub.context_stats()
        self.assertEqual(stats["runs"], 2)
        self.assertGreater(stats["keptOut"], 50)
        self.assertEqual(stats["recent"][0]["kind"], "output")

    def test_execute_masks_secrets_stops_on_timeout_and_refuses_disabled_projects(self):
        text, _ = call(self.hub, "ctx_execute", project="alpha", code=f"echo {TOKEN}")
        self.assertNotIn(TOKEN, text)
        text, failed = call(self.hub, "ctx_execute", project="alpha", code="echo trước; sleep 30", timeout=1)
        self.assertFalse(failed)
        self.assertIn("dừng sau 1 giây", text)
        self.assertIn("trước", text)
        self.hub.update_project({"name": "alpha", "enabled": False})
        text, failed = call(self.hub, "ctx_execute", project="alpha", code="echo x")
        self.assertTrue(failed)
        self.assertIn("vô hiệu hóa", text)
        _, failed = call(self.hub, "ctx_execute", project="../root", code="echo x")
        self.assertTrue(failed)

    def test_resume_is_bounded_and_names_the_project_state(self):
        self.hub.update_project({"name": "alpha", "notes": "Ưu tiên sửa luồng OTP. " * 200})
        self.hub.backup("cli", push=False)
        text = self.hub.resume("alpha")
        self.assertLessEqual(context.size(text), context.STATE_BUDGET)
        self.assertIn("# alpha", text)
        self.assertIn("Ưu tiên sửa luồng OTP", text)
        with self.assertRaises(ValueError):
            self.hub.resume("khong-co")

    def test_doctor_and_mcp_tools(self):
        checks = {check["name"]: check for check in self.hub.doctor()}
        self.assertEqual(checks["SQLite FTS5"]["state"], "pass")
        self.assertEqual(checks["Chỉ mục ngữ cảnh"]["state"], "warn")
        self.assertEqual(checks["Remote sao lưu"]["state"], "warn")
        self.hub.backup("cli", push=False)
        self.assertEqual({check["name"]: check for check in self.hub.doctor()}["Chỉ mục ngữ cảnh"]["state"], "pass")
        names = {tool["name"] for tool in TOOLS}
        self.assertTrue({"ctx_search", "ctx_resume", "ctx_execute", "ctx_batch", "ctx_index", "ctx_stats", "ctx_doctor",
                         "ctx_reindex", "ctx_purge"} <= names)
        text, failed = call(self.hub, "ctx_search", queries=["dang nhap", "doanh thu"])
        self.assertFalse(failed)
        self.assertIn("alpha › alpha/context/CLAUDE.md › Đăng nhập", text)
        self.assertIn("## doanh thu", text)
        text, _ = call(self.hub, "ctx_batch", project="alpha", commands=[{"code": "echo một"}, {"code": "echo hai"}],
                       queries=["otp"])
        self.assertIn("## Lệnh 2", text)
        self.assertIn("mã OTP", text)
        self.assertIn("[x] SQLite FTS5", call(self.hub, "ctx_doctor")[0])
        self.assertIn("giữ ngoài ngữ cảnh", call(self.hub, "ctx_stats")[0])
        self.assertTrue(call(self.hub, "ctx_purge", project="alpha")[1])
        self.assertFalse(call(self.hub, "ctx_purge", project="alpha", confirm=True)[1])
        self.assertEqual(self.hits("otp"), [])


if __name__ == "__main__":
    unittest.main()
