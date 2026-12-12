import importlib.util
import os
import pathlib
import unittest

spec = importlib.util.spec_from_file_location("telegram", pathlib.Path(__file__).resolve().parent.parent / "telegram.py")
tg = importlib.util.module_from_spec(spec)
spec.loader.exec_module(tg)


class Settings(unittest.TestCase):
    def setUp(self):
        self.saved = dict(os.environ)
        for k in list(os.environ):
            if k.startswith("TELEGRAM_"):
                del os.environ[k]

    def tearDown(self):
        os.environ.clear()
        os.environ.update(self.saved)

    def test_env_key(self):
        self.assertEqual(tg.env_key("@Example_Notice_bot"), "TELEGRAM_BOT_TOKEN_EXAMPLE_NOTICE_BOT")

    def test_own_bots_lists_only_set_tokens(self):
        os.environ["TELEGRAM_BOT_TOKEN_ALPHA_BOT"] = "0:example"
        os.environ["TELEGRAM_BOT_TOKEN_EMPTY_BOT"] = " "
        self.assertEqual(tg.own_bots(), ["ALPHA_BOT"])

    def test_unknown_bot_stops(self):
        with self.assertRaises(SystemExit):
            tg.own_bot("missing_bot")

    def test_missing_setting_stops(self):
        with self.assertRaises(SystemExit):
            tg.owner_id()


class Helpers(unittest.TestCase):
    def test_parse_commands(self):
        self.assertEqual(tg.parse_commands("start - Begin; help - Show help;"),
                         [{"command": "start", "description": "Begin"}, {"command": "help", "description": "Show help"}])

    def test_form_fields_encode_structures_as_json(self):
        self.assertEqual(tg.form_fields({"a": 1, "b": True, "c": [1]}), {"a": "1", "b": "true", "c": "[1]"})

    def test_parser_accepts_every_command(self):
        p = tg.build_parser()
        self.assertEqual(p.parse_args(["send", "hello", "--bot", "x_bot"]).cmd, "send")
        self.assertEqual(p.parse_args(["bot", "create", "x_bot", "Example"]).display_name, "Example")


if __name__ == "__main__":
    unittest.main()
