import os, unittest
from unittest import mock
import hwbot, tools

class Tests(unittest.TestCase):
    def setUp(self):
        tools.SAMPLES = os.path.join(os.path.dirname(os.path.abspath(__file__)), "samples")

    def test_memory(self):
        m = tools.call("get_memory")
        self.assertEqual((m["installed_gb"], m["slots_used"], m["slots_total"], m["board_max_gb"],
                          m["estimated_max_per_slot_gb"]), (16, 1, 2, 64, 32))

    def test_nvme_and_gpu(self):
        self.assertTrue(tools.call("get_disks")["disks"][0]["is_nvme"])
        self.assertEqual(len(tools.call("get_gpu")["gpus"]), 2)

    def test_unknown_tool_refused(self):
        self.assertIn("error", tools.call("rm -rf /"))

    def test_missing_data_is_reported(self):
        tools.SAMPLES = "/nonexistent"
        self.assertIn("error", tools.call("get_disks"))
        self.assertIn("slot_info_error", tools.call("get_memory"))

    def test_tool_loop_and_number_check(self):
        replies = [{"role": "assistant", "content": "", "tool_calls": [{"function": {"name": "get_memory", "arguments": {}}}]},
                   {"role": "assistant", "content": "You have 16 GB; the board supports 128 GB."}]
        with mock.patch.object(hwbot, "chat", side_effect=replies):
            a = hwbot.ask_llm("x", [], "How much RAM?")
        self.assertIn("not in the system data: 128", a)

    def test_answer_without_tool_is_blocked(self):
        with mock.patch.object(hwbot, "chat", return_value={"role": "assistant", "content": "8 GB"}):
            self.assertIn("don't know", hwbot.ask_llm("x", [], "RAM?"))

if __name__ == "__main__":
    unittest.main()
