import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from server.mac_actions import MESSAGE_SCRIPT, MacActions
from server.storage import Store
from server.tools import ToolError, Toolbox


class MacActionTests(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.toolbox = Toolbox(Store(Path(folder.name) / "state.db"))
        MacActions(messages=True, apps=("com.apple.Notes",),
                   shortcuts=("Start Focus",), home=("Living Room Lights Off",)).install(self.toolbox)

    def test_message_preview_and_exact_approved_arguments(self):
        with patch("server.mac_actions.run_mac") as command:
            args = {"recipient": "person@example.com", "body": 'A quote " and a newline\nSecond line'}
            proposal = self.toolbox.invoke("mac", "message_send", args)
            self.assertIn(args["body"], proposal["summary"])
            command.assert_not_called()
            self.toolbox.decide("mac", proposal["id"], True)
            self.assertEqual(command.call_args.args[0], [
                "/usr/bin/osascript", str(MESSAGE_SCRIPT), args["recipient"], args["body"],
            ])
            with self.assertRaises(ToolError):
                self.toolbox.decide("mac", proposal["id"], True)
            command.assert_called_once()

    def test_home_and_apps_require_distinct_approvals(self):
        with patch("server.mac_actions.run_mac") as command:
            home = self.toolbox.invoke("mac", "home_control", {"name": "Living Room Lights Off"})
            app = self.toolbox.invoke("mac", "app_open", {"name": "com.apple.Notes"})
            forbidden = self.toolbox.invoke("mac", "shortcut_run", {"name": "Unconfigured Shortcut"})
            self.assertNotIn("id", forbidden)
            command.assert_not_called()
            self.toolbox.decide("mac", app["id"], False)
            self.toolbox.decide("mac", home["id"], True)
            command.assert_called_once()
            self.assertEqual(command.call_args.args[0], ["/usr/bin/shortcuts", "run", "--", "Living Room Lights Off"])
