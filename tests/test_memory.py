import unittest
from importlib.util import find_spec
from pathlib import Path
from tempfile import TemporaryDirectory

from server.memory import DIMENSIONS, Memory, MemoryChange, MemoryDraft
from server.storage import Store
from server.tools import ToolError, Toolbox


def vector(index: int) -> list[float]:
    result = [0.0] * DIMENSIONS
    result[index] = 1.0
    return result


@unittest.skipUnless(find_spec("sqlite_vec"), "Install requirements-memory.txt")
class MemoryTests(unittest.TestCase):
    def test_search_and_reviewed_edit_then_delete(self):
        with TemporaryDirectory() as temporary:
            store = Store(Path(temporary) / "memory.sqlite3")
            memory = Memory(store)
            toolbox = Toolbox(store)
            toolbox.tools["memory_change"] = memory.approval_tool()
            favorite = memory.add(MemoryDraft(kind="preference", text="I like jazz"), vector(0))
            memory.add(MemoryDraft(kind="fact", text="The MacBook is portable"), vector(1))
            self.assertEqual(memory.search(vector(0))[0]["id"], favorite)
            self.assertNotIn("memory_change", [tool["function"]["name"] for tool in toolbox.definitions()])
            draft = MemoryDraft(kind="preference", text="I like blues")
            edit = memory.propose("mac", favorite, MemoryChange(replacement=draft), vector(2))
            stale_delete = memory.propose("mac", favorite, MemoryChange(), None)
            self.assertIn("I like jazz", edit["summary"])
            self.assertEqual(memory.search(vector(0))[0]["text"], "I like jazz")
            self.assertEqual(toolbox.decide("mac", edit["id"], True), "Memory updated.")
            self.assertEqual(memory.search(vector(2))[0]["text"], "I like blues")
            with self.assertRaisesRegex(ToolError, "memory changed"):
                toolbox.decide("mac", stale_delete["id"], True)
            delete = memory.propose("mac", favorite, MemoryChange(), None)
            toolbox.decide("mac", delete["id"], True)
            self.assertEqual(len(memory.records()), 1)
            self.assertNotIn("I like blues", str(store.audit()))
