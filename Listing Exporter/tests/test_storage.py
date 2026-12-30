"""Where files are saved, 1.3.4: never the temp folder inside OrcaSlicer, and old files are copied out of it.
No OrcaSlicer needed: a stand-in `orca` refuses storage() the way Orca does before it has signed in.

Run:  python tests/test_storage.py
"""
import importlib.util
import os
import shutil
import sys
import tempfile
import types
import unittest
from pathlib import Path

PLUGIN = Path(__file__).resolve().parent.parent / "Listing_Exporter_any_any.py"


def fake_orca(storage=None):
    def get():
        if storage is None:
            raise RuntimeError("Cloud plugin storage is unavailable without a logged-in user")
        return str(storage)

    orca = types.ModuleType("orca")
    orca.perms, orca.pages_made = {}, []
    orca.base = object
    orca.plugin = lambda cls: setattr(orca, "plugin_class", cls) or cls
    orca.pages = types.SimpleNamespace(PagesPluginCapabilityBase=object)
    orca.host = types.SimpleNamespace(plugin=types.SimpleNamespace(storage=get))
    orca.request_permissions = lambda **kw: orca.perms.update(kw)
    orca.register_capability = orca.pages_made.append
    return orca


class Storage(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp()).resolve()
        self.addCleanup(shutil.rmtree, self.root, ignore_errors=True)
        self.temp = self.root / "temp"
        self.temp.mkdir()
        self.old = self.temp / "listing_exporter"
        saved_temp, saved_orca = tempfile.tempdir, sys.modules.get("orca")
        tempfile.tempdir = str(self.temp)

        def restore():
            tempfile.tempdir = saved_temp
            sys.modules.pop("orca", None)
            if saved_orca is not None:
                sys.modules["orca"] = saved_orca
        self.addCleanup(restore)

    def load(self, *install, storage=None):
        """Install the plugin under orca_plugins/<install>, import it there and register it like Orca does."""
        folder = self.root.joinpath("orca_plugins", *install)
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / "plugin_file.py"
        shutil.copyfile(PLUGIN, path)
        self.orca = sys.modules["orca"] = fake_orca(storage)
        spec = importlib.util.spec_from_file_location("listing_exporter_storage", path)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        self.orca.plugin_class().register_capabilities()
        return mod

    def cloud(self):
        return self.load("_subscribed", "user", "id")

    @property
    def cloud_data(self):
        return self.root / "orca_plugins" / "plugin_data" / "_subscribed" / "user" / "id"

    def put(self, rel, data=b"old"):
        path = self.old / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        return path

    def test_not_signed_in_cloud_install(self):
        self.assertEqual(self.cloud().storage_dir(), self.cloud_data)
        self.assertEqual(self.orca.perms["fs_readwrite"], [str(self.cloud_data)])

    def test_not_signed_in_local_install(self):
        le = self.load("Listing_Exporter_any_any.py")
        self.assertEqual(le.storage_dir(), self.root / "orca_plugins" / "plugin_data" / "Listing_Exporter_any_any")

    def test_orca_answer_is_used_when_there_is_one(self):
        self.assertEqual(self.load("_subscribed", "user", "id", storage=self.root / "given").storage_dir(),
                         self.root / "given")

    def test_real_load_copies_once_and_keeps_the_originals(self):
        pdf = self.put("quotes/Q-0001.pdf", b"%PDF")
        self.put("listings/Cube/Cube - Printables.md")
        self.put("listings/Cube/upload these/big.stl")
        le = self.cloud()
        self.assertIn(str(self.old) + os.sep + "*", self.orca.perms["fs_read"])
        self.orca.pages_made[0].on_load(None)
        self.assertEqual((self.cloud_data / "quotes/Q-0001.pdf").read_bytes(), b"%PDF")
        self.assertTrue((self.cloud_data / "listings/Cube/Cube - Printables.md").exists())
        self.assertFalse((self.cloud_data / "listings/Cube/upload these").exists())
        self.assertTrue(pdf.exists())
        (self.cloud_data / "quotes/Q-0001.pdf").unlink()    # deleted by the user: must not come back
        self.assertEqual(le.copy_temp_files(), 0)
        self.assertFalse((self.cloud_data / "quotes/Q-0001.pdf").exists())
        self.cloud()
        self.assertNotIn(str(self.old), self.orca.perms["fs_read"])

    def test_same_name_never_replaced(self):
        self.put("quotes/Q-0001.txt", b"from temp")
        self.put("quotes/Q-0002.txt", b"same")
        le = self.cloud()
        quotes = self.cloud_data / "quotes"
        quotes.mkdir(parents=True)
        (quotes / "Q-0001.txt").write_bytes(b"newer")
        (quotes / "Q-0002.txt").write_bytes(b"same")
        self.assertEqual(le.copy_temp_files(), 1)
        self.assertEqual((quotes / "Q-0001.txt").read_bytes(), b"newer")
        self.assertEqual((quotes / "Q-0001 (2).txt").read_bytes(), b"from temp")
        self.assertEqual(len(list(quotes.iterdir())), 3)

    def test_failed_copy_is_tried_again(self):
        self.put("quotes/Q-0001.pdf")
        le = self.cloud()
        real = le.os.replace

        def blocked(*a):
            raise PermissionError("blocked")
        le.os.replace = blocked
        try:
            self.orca.pages_made[0].on_load(None)          # must not raise into Orca
        finally:
            le.os.replace = real
        self.assertTrue(le.has_temp_files())
        self.assertEqual(le.copy_temp_files(), 1)

    def test_nothing_to_copy_asks_for_nothing(self):
        le = self.cloud()
        self.assertFalse(le.has_temp_files())
        self.assertNotIn(str(self.old), self.orca.perms["fs_read"])
        self.assertEqual(le.copy_temp_files(), 0)


if __name__ == "__main__":
    unittest.main()
