import importlib.util
import json
import os
import tempfile
import unittest
from pathlib import Path


def _load_register_module():
    script_path = Path(__file__).resolve().parents[1] / "deploy" / "register-plugin.py"
    spec = importlib.util.spec_from_file_location("register_plugin_mod", script_path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


register_mod = _load_register_module()


class RegisterPluginTest(unittest.TestCase):
    def _make_fixture(self, base: Path):
        root = base / "devicekeeper"
        ui = root / "ui"
        ui.mkdir(parents=True)
        (root / "INFO").write_text(
            json.dumps(
                {
                    "plugin": "devicekeeper",
                    "name": "设备管家",
                    "id": 9901,
                    "version": "1.0.3",
                },
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )
        (ui / "config").write_text(
            json.dumps({"title": "设备管家", "type": "url"}, ensure_ascii=False),
            encoding="utf-8",
        )
        (ui / "icon.png").write_bytes(b"\x89PNG\r\n\x1a\nfake-icon")

        plugin_data = base / "plugin"
        plugin_data.mkdir(parents=True)
        list_path = plugin_data / "u12345.list"
        list_path.write_text(
            json.dumps({"baidupan": {"status": "free"}}, ensure_ascii=False),
            encoding="utf-8",
        )
        home = base / "home"
        home.mkdir(parents=True)
        return root, plugin_data, home, list_path

    def test_ensure_restores_missing_entry_and_is_idempotent(self):
        with tempfile.TemporaryDirectory() as tmp:
            root, plugin_data, home, list_path = self._make_fixture(Path(tmp))

            first = register_mod.register_plugin(
                uid="u12345",
                root=root,
                plugin_data=plugin_data,
                home=home,
                ensure=True,
                no_backup=True,
                create_symlinks=False,
            )
            self.assertTrue(first["changed"])
            self.assertIsNone(first["backup"])
            data = json.loads(list_path.read_text(encoding="utf-8"))
            self.assertIn("baidupan", data)
            self.assertIn("devicekeeper", data)
            self.assertEqual(data["devicekeeper"]["status"], "running")

            mtime_before = list_path.stat().st_mtime_ns
            second = register_mod.register_plugin(
                uid="12345",
                root=root,
                plugin_data=plugin_data,
                home=home,
                ensure=True,
                no_backup=True,
                create_symlinks=False,
            )
            self.assertFalse(second["changed"])
            self.assertEqual(list_path.stat().st_mtime_ns, mtime_before)
            self.assertEqual(list(plugin_data.glob("u12345.list.bak-*")), [])

    def test_ensure_recovers_after_plugincenter_overwrite(self):
        with tempfile.TemporaryDirectory() as tmp:
            root, plugin_data, home, list_path = self._make_fixture(Path(tmp))

            res1 = register_mod.register_plugin(
                uid="12345",
                root=root,
                plugin_data=plugin_data,
                home=home,
                ensure=False,
                no_backup=False,
                create_symlinks=False,
            )
            self.assertTrue(res1["changed"])
            self.assertIsNotNone(res1["backup"])

            # Simulate plugincenter update overwriting u12345.list with official items only
            list_path.write_text(
                json.dumps({"baidupan": {"status": "free"}, "xunlei": {"status": "free"}}),
                encoding="utf-8",
            )

            res2 = register_mod.register_plugin(
                uid="12345",
                root=root,
                plugin_data=plugin_data,
                home=home,
                ensure=True,
                no_backup=True,
                create_symlinks=False,
            )
            self.assertTrue(res2["changed"])
            data = json.loads(list_path.read_text(encoding="utf-8"))
            self.assertEqual(sorted(data.keys()), ["baidupan", "devicekeeper", "xunlei"])

    def test_invalid_uid_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            root, plugin_data, home, _ = self._make_fixture(Path(tmp))
            with self.assertRaises(ValueError):
                register_mod.register_plugin(
                    uid="12345;rm -rf /",
                    root=root,
                    plugin_data=plugin_data,
                    home=home,
                    create_symlinks=False,
                )

    @unittest.skipIf(os.name == "nt", "POSIX symlink test")
    def test_symlinks_are_created_and_kept_idempotent(self):
        with tempfile.TemporaryDirectory() as tmp:
            root, plugin_data, home, _ = self._make_fixture(Path(tmp))
            first = register_mod.register_plugin(
                uid="12345",
                root=root,
                plugin_data=plugin_data,
                home=home,
                ensure=True,
                no_backup=True,
                create_symlinks=True,
            )
            self.assertTrue(first["links_changed"])
            self.assertTrue((plugin_data / "www" / "u12345" / "devicekeeper").is_symlink())
            self.assertTrue((home / "u12345" / "plugin" / "devicekeeper").is_symlink())

            second = register_mod.register_plugin(
                uid="12345",
                root=root,
                plugin_data=plugin_data,
                home=home,
                ensure=True,
                no_backup=True,
                create_symlinks=True,
            )
            self.assertFalse(second["changed"])
            self.assertFalse(second["links_changed"])
            self.assertFalse(second["icon_changed"])


if __name__ == "__main__":
    unittest.main()
