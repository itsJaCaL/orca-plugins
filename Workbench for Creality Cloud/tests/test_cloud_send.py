"""Workbench's Send tab against a fake Creality Cloud: no network, no printer, no real waiting.

Run:            python tests/test_cloud_send.py
Older version:  python tests/test_cloud_send.py "dev/old_v1.3.1.py"
                (the tests named BUG must FAIL there; that proves they can see the bug)

The check states, code 1088 and the parseGCode order come from the Cloud Uploader 1.8.3 work (2026-12-19).
Cases marked "made up" were not seen on the real cloud.
"""
import contextlib
import importlib.util
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import types
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
SOURCE = os.path.join(HERE, "..", "Workbench_for_Creality_Cloud_any_any.py")
if len(sys.argv) > 1 and sys.argv[1].endswith(".py"):
    SOURCE = sys.argv.pop(1)

sys.dont_write_bytecode = True
sys.modules["orca"] = types.SimpleNamespace(
    base=object, plugin=lambda c: c, host=types.SimpleNamespace(),
    pages=types.SimpleNamespace(PagesPluginCapabilityBase=object))
spec = importlib.util.spec_from_file_location("workbench", SOURCE)
w = importlib.util.module_from_spec(spec)
spec.loader.exec_module(w)

A, B = "printer-a", "printer-b"
LINK = "https://file2-cdn.creality.com/model/slice/X.gcode.gz"
RATE_LIMIT = "Please do not repeat the same operation many times. Take a rest and try it later."


class Clock:
    """Stands in for the time module, so a 10 minute wait takes no time."""

    def __init__(self):
        self.now = 1_000_000.0

    def time(self):
        return self.now

    def __getattr__(self, name):
        import time as real
        return getattr(real, name)


class FakeEvent:
    """threading.Event whose wait() moves the fake clock."""

    def __init__(self, clock):
        self.clock, self.flag = clock, False

    def is_set(self):
        return self.flag

    def set(self):
        self.flag = True

    def wait(self, secs=None):
        if not self.flag:
            self.clock.now += secs or 0
        return self.flag


class Cloud:
    """Answers the calls the plugin makes and counts the prints that were sent."""

    def __init__(self, clock):
        self.clock, self.t0 = clock, clock.now
        self.prints = []                               # (deviceName, seconds)
        self.calls = []                                # (path, seconds)
        self.commits = 0
        self.rate_limited = 0                          # refuse this many saves with code 1088
        self.commit_error = None
        self.parse = lambda secs: 3                    # parseState by seconds since start
        self.link = LINK
        self.detail_error = lambda secs: None
        self.devices = {A: {}, B: {}}                  # deviceName -> {multicolor, cfs_in_status}
        # (state, file name) of a printer; by default it starts as soon as it gets the print
        self.printer = lambda dn, secs, sent: (1, "Cube.gcode") if sent else (0, "")
        self.status_error = lambda secs: False
        self.dispatch_error = {}                       # deviceName -> raised after the print was taken
        self.refuse = {}                               # deviceName -> raised, print not taken
        self.answers_prepare = True
        self.slots = [("PLA", "#FFFFFF")] * 4          # (filament type, colour) of each CFS slot
        self.asked, self.ready_at, self.prepare_params = {}, {}, None

    def secs(self):
        return self.clock.now - self.t0

    def sent_to(self, dn):
        return [t for d, t in self.prints if d == dn]

    def post(self, path, payload, uid="", token="", duid=""):
        now = self.secs()
        self.calls.append((path, now))
        if path.endswith("getOssInfo"):
            return {"code": 0, "result": {"info": {"endpoint": "oss.example", "file": {
                "bucket": "b", "prefixPath": "model", "cdnHost": "https://file2-cdn.creality.com"}}}}
        if path.endswith("getAliyunInfo"):
            return {"code": 0, "result": {"aliyunInfo": {"accessKeyId": "a", "secretAccessKey": "b", "sessionToken": "c"}}}
        if path.endswith("uploadGcode"):
            self.commits += 1
            if self.commit_error:
                raise self.commit_error
            if self.rate_limited:
                self.rate_limited -= 1
                raise RuntimeError(f"Creality API error (1088): {RATE_LIMIT}")
            return {"code": 0, "result": {"list": [{"id": "gcode-1"}]}}
        if path.endswith("gcodev2/detail"):
            err = self.detail_error(now)
            if err:
                raise err
            return {"code": 0, "result": {"parseState": self.parse(now), "downloadLink": self.link, "authorId": 987654,
                                          "authorInfo": {"nickName": "Someone"}, "userInfo": {"nickName": "Someone"}}}
        if path.endswith("addSingleTask"):
            dn = payload["deviceName"]
            if dn in self.refuse:
                raise self.refuse[dn]
            self.prints.append((dn, now))
            self.payload = payload
            if dn in self.dispatch_error:
                raise self.dispatch_error[dn]
            return {"code": 0, "result": {}}
        if path.endswith("pollState"):
            if self.status_error(now):
                raise TimeoutError("timed out")
            out = []
            for dn in payload["dnList"]:
                state, name = self.printer(dn, now, self.sent_to(dn))
                attrs = [{"key": "state", "value": state, "lastUpdateTs": 1}]
                if name:
                    attrs.append({"key": "printFileName", "value": name, "lastUpdateTs": 1})
                if self.devices[dn].get("cfs_in_status"):
                    attrs += [{"key": "cfsConnect", "value": 1}, {"key": "boxsInfo", "value": {"materialBoxs": [
                        {"id": 1, "materials": [{"id": i, "type": t, "color": c[-7:]}
                        for i, (t, c) in enumerate(self.slots)]}]}}]
                out.append({"deviceName": dn, "connect": 1, "iotAttr": attrs})
            return {"code": 0, "result": out}
        if path.endswith("getAvailableDevices"):
            return {"code": 0, "result": {"list": [
                {"deviceName": dn, "tbId": "tb-" + dn, "model": "K2", "aliasName": dn.title(),
                 "deviceType": {"multicolor": bool(d.get("multicolor"))}} for dn, d in self.devices.items()]}}
        if "/rpc/twoway/" in path:
            dn, params = path.rsplit("/tb-", 1)[1], payload["params"]
            if "cfsList" in params:
                return {"code": 0, "result": {"cfsList": [{"portList": [
                    {"cId": f"T1{c}", "filamentType": t, "filamentsColor": col}
                    for c, (t, col) in zip("ABCD", self.slots)]}]}}
            if "parseGCode" in params:
                self.asked[dn], self.prepare_params = now, params
            if "queryParseGCode" in params and self.answers_prepare:
                done = min(100, (now - self.asked[dn]) * 5)
                if done >= 100:
                    self.ready_at.setdefault(dn, now)
                return {"code": 0, "result": {"progress": done, "state": 2 if done >= 100 else 1}}
        return {"code": 0, "result": {}}


class SendTest(unittest.TestCase):
    def setUp(self):
        self.clock = Clock()
        self.cloud = Cloud(self.clock)
        self.saved = {k: getattr(w, k) for k in ("time", "threading", "cxy_post_json", "upload_to_oss",
                                                 "find_session_gcodes", "ensure_hosts_approved_on_ui_thread")}
        self.tmp = tempfile.TemporaryDirectory()
        self.gcode = os.path.join(self.tmp.name, "plate.gcode")
        with open(self.gcode, "w") as f:
            f.write("G28\n; filament_type = PLA\n; filament_colour = #FFFFFF\n")
        self.workers = workers = []

        class Thread:
            def __init__(self, target, daemon=None, args=()):
                self.run = lambda: target(*args)

            def start(self):
                workers.append(self.run)

        w.time = self.clock
        w.threading = types.SimpleNamespace(Event=lambda: FakeEvent(self.clock), Thread=Thread, Lock=threading.Lock)
        w.cxy_post_json = self.cloud.post
        w.upload_to_oss = lambda *a: None
        w.find_session_gcodes = lambda: [self.gcode]
        w.ensure_hosts_approved_on_ui_thread = lambda h: None
        self.page = w.WorkbenchPage()
        self.messages = []
        self.on_post = lambda m: None

        def post(m):
            self.messages.append(m)
            self.on_post(m)
        self.page.post_message = post
        self.page.get_config = lambda: json.dumps({"CXY_UID": "1", "CXY_TOKEN": "SECRET-TOKEN", "CXY_DUID": "d"})
        self.page.save_config = lambda s: True
        self.out, self.err = io.StringIO(), io.StringIO()

    def tearDown(self):
        for k, v in self.saved.items():
            setattr(w, k, v)
        self.tmp.cleanup()

    def press(self, *dns):
        self.page.on_message({"action": "farm_print", "path": self.gcode, "dns": list(dns or [A]), "name": "Cube"})

    def run_workers(self):
        with contextlib.redirect_stdout(self.out), contextlib.redirect_stderr(self.err):
            while self.workers:
                self.workers.pop(0)()

    def send(self, *dns):
        self.press(*dns)
        self.run_workers()
        return [m for m in self.messages if m["type"] == "farm_done"][-1]

    def lines(self):
        return "\n".join(m["text"] for m in self.messages if m["type"] == "farm_line")

    def cancel_when(self, text):
        self.on_post = lambda m: text in str(m.get("text")) and self.page.on_message({"action": "farm_cancel"})

    # --- CFS slot mapping -----------------------------------------------------------------------
    def test_BUG_second_filament_goes_to_the_slot_it_was_matched_to(self):
        """Pink in slot 1, red in slot 3, slot 2 empty (Lenon's Hi). Shape read from Creality Print 7.2's send page:
        cId = CFS slot, filamentId = G-code tool."""
        self.cloud.devices[A] = {"multicolor": True, "cfs_in_status": True}
        self.cloud.slots = [("PLA", "#FFFF80C0"), ("", ""), ("PLA", "#FFFF0000"), ("", "")]
        with open(self.gcode, "w") as f:
            f.write("G28\n; filament_type = PLA;PLA\n; filament_colour = #FF80C0;#F00000\n")
        self.assertTrue(self.send()["ok"])
        self.assertEqual(self.cloud.payload["filamentsList"], [
            {"cId": "T1A", "filamentId": "T1A", "filamentType": "PLA", "filamentsColor": "#FFFF80C0"},
            {"cId": "T1C", "filamentId": "T1B", "filamentType": "PLA", "filamentsColor": "#FFF00000"}])
        self.assertIn('"filamentId": "T1B"', self.err.getvalue())

    # --- normal sends ---------------------------------------------------------------------------
    def test_normal_print_goes_to_each_printer_once(self):
        r = self.send(A, B)
        self.assertTrue(r["ok"], r)
        self.assertIn("Started on 2 of 2", r["text"])
        self.assertEqual(sorted(d for d, _ in self.cloud.prints), [A, B])
        self.assertEqual(self.cloud.commits, 1)

    def test_refused_printer_does_not_stop_the_other(self):
        self.cloud.refuse[A] = RuntimeError("Creality API error (2100804): x")
        r = self.send(A, B)
        self.assertIn("Started on 1 of 2", r["text"])
        self.assertIn("offline or busy", self.lines())

    # --- 1. the file check ------------------------------------------------------------------------
    def test_BUG_state_4_file_is_still_printed(self):
        self.cloud.parse = lambda s: 4
        self.assertTrue(self.send()["ok"])
        self.assertEqual(len(self.cloud.prints), 1)

    def test_BUG_stalled_check_prints_anyway(self):
        self.cloud.parse = lambda s: 0
        r = self.send()
        self.assertTrue(r["ok"], r)
        self.assertEqual(len(self.cloud.prints), 1)

    def test_BUG_print_does_not_wait_for_the_check(self):
        """Seen live 2026-12-19: a stalled check held a print back for 2 minutes. Creality Print doesn't wait."""
        self.cloud.parse = lambda s: 3 if s > 60 else 0
        self.assertIn("Started on 1 of 1", self.send()["text"])
        self.assertLess(self.cloud.prints[0][1], 5)

    def test_waits_for_a_download_link_that_comes_late(self):
        """Made up."""
        self.cloud.parse, self.cloud.link = lambda s: 0, ""
        self.on_post = lambda m: self.cloud.secs() > 20 and setattr(self.cloud, "link", LINK)
        self.assertTrue(self.send()["ok"])
        self.assertGreater(self.cloud.prints[0][1], 20)

    def test_BUG_one_lost_check_reply_is_not_the_end(self):
        """Made up."""
        self.cloud.detail_error = lambda s: TimeoutError("timed out") if s < 2 else None
        self.assertTrue(self.send()["ok"])

    def test_unknown_state_still_stops(self):
        self.cloud.parse = lambda s: 9
        r = self.send()
        self.assertIn("Nothing was started", r["text"])
        self.assertEqual(self.cloud.prints, [])

    def test_no_download_link_prints_nothing(self):
        for state in (0, 3):
            self.cloud.parse, self.cloud.link = lambda s, v=state: v, ""
            self.assertFalse(self.send()["ok"])
        self.assertEqual(self.cloud.prints, [])

    # --- 2. code 1088 -------------------------------------------------------------------------------
    def test_BUG_rate_limited_save_waits_and_goes_through(self):
        self.cloud.rate_limited = 3
        self.assertTrue(self.send()["ok"])
        saves = [t for p, t in self.cloud.calls if p.endswith("uploadGcode")]
        self.assertEqual([b - a for a, b in zip(saves, saves[1:])], [10, 10, 10])
        self.assertEqual(len(self.cloud.prints), 1)

    def test_BUG_endless_rate_limit_stops_after_2_minutes(self):
        self.cloud.rate_limited = 10_000
        r = self.send()
        self.assertIn("after 2 minutes", r["text"])
        self.assertEqual(self.cloud.commits, 13)
        self.assertEqual(self.cloud.prints, [])

    def test_BUG_cancel_during_the_rate_limit_wait(self):
        self.cloud.rate_limited = 10_000
        self.cancel_when("short break")
        self.assertIn("Cancelled before any printer started", self.send()["text"])
        self.assertEqual(self.cloud.commits, 1)

    def test_other_save_errors_are_not_retried(self):
        for err in (RuntimeError("Creality API error (4): bad 1088 file"), TimeoutError("timed out")):
            self.cloud.commits, self.cloud.commit_error = 0, err
            self.assertFalse(self.send()["ok"])
            self.assertEqual(self.cloud.commits, 1)

    # --- 3. printers with more than one CFS slot ------------------------------------------------------
    def check_prepared(self, dn):
        self.assertIn(dn, self.cloud.ready_at)
        self.assertGreaterEqual(self.cloud.sent_to(dn)[0], self.cloud.ready_at[dn])
        self.assertEqual(list(self.cloud.prepare_params), ["parseGCode"])    # so no isOnlySend
        self.assertRegex(self.cloud.prepare_params["parseGCode"],
                         r"^https://file2-cdn\.creality\.com/model/slice/[0-9A-F]{32}\.gcode\.gz$")

    def test_BUG_cfs_printer_gets_the_file_before_the_print(self):
        self.cloud.devices[A] = {"multicolor": True, "cfs_in_status": True}
        self.assertTrue(self.send()["ok"])
        self.check_prepared(A)

    def test_BUG_cfs_missing_from_the_status_is_asked_for(self):
        self.cloud.devices[A] = {"multicolor": True}
        self.assertTrue(self.send()["ok"])
        self.check_prepared(A)

    def test_BUG_several_cfs_printers_download_at_the_same_time(self):
        self.cloud.devices = {A: {"multicolor": True}, B: {"multicolor": True}}
        self.send(A, B)
        self.check_prepared(A)
        self.check_prepared(B)
        self.assertLess(self.cloud.prints[-1][1], 30)
        self.assertEqual(len(self.cloud.prints), 2)

    def test_BUG_cfs_with_one_filament_set_still_gets_that_step(self):
        """Creality Print counts every slot that reports a colour, even with no filament type.
        Whether a real empty slot reports a colour is NOT known."""
        self.cloud.slots = [("PLA", "#FFFFFF")] + [("", "#FFFFFF")] * 3
        self.cloud.devices = {A: {"multicolor": True}, B: {"multicolor": True, "cfs_in_status": True}}
        self.send(A, B)
        self.check_prepared(A)
        self.check_prepared(B)

    def test_slots_without_a_colour_are_not_counted(self):
        self.cloud.devices = {A: {"multicolor": True}, B: {"multicolor": True, "cfs_in_status": True}}
        for other in (("", ""), ("PLA", "")):
            self.cloud.slots = [("PLA", "#FFFFFF")] + [other] * 3
            self.cloud.prints.clear()
            self.assertIn("Started on 2 of 2", self.send(A, B)["text"])
            self.assertEqual(self.cloud.asked, {})

    def test_single_colour_printer_skips_that_step(self):
        self.send()
        self.assertEqual(self.cloud.asked, {})

    def test_cfs_printer_that_does_not_know_the_step_still_prints(self):
        self.cloud.devices[A], self.cloud.answers_prepare = {"multicolor": True}, False
        self.assertTrue(self.send()["ok"])
        self.assertEqual(len(self.cloud.prints), 1)
        self.assertLess(self.cloud.prints[0][1], 40)

    def test_BUG_cancel_while_downloading_prints_nothing(self):
        self.cloud.devices[A] = {"multicolor": True}
        self.cancel_when("Downloading to")
        self.assertIn("Cancelled", self.send()["text"])
        self.assertEqual(self.cloud.prints, [])

    # --- 4a. one press, one print per printer -----------------------------------------------------------
    def test_two_presses_make_one_print(self):
        self.press()
        self.press()
        self.run_workers()
        self.assertEqual(len(self.cloud.prints), 1)

    def test_BUG_press_during_the_approval_window_makes_one_print(self):
        """Made up: Orca's approval window lets a second press through."""
        def approve(hosts):
            w.ensure_hosts_approved_on_ui_thread = lambda h: None
            self.press()
        w.ensure_hosts_approved_on_ui_thread = approve
        self.press()
        self.assertEqual(len(self.workers), 1)   # two would run side by side and both print
        self.run_workers()
        self.assertEqual(len(self.cloud.prints), 1)

    def test_declined_approval_does_not_lock_the_button(self):
        def decline(hosts):
            raise PermissionError("no")
        w.ensure_hosts_approved_on_ui_thread = decline
        self.press()
        w.ensure_hosts_approved_on_ui_thread = lambda h: None
        self.assertTrue(self.send()["ok"])

    def test_can_send_again_after_the_first_finished(self):
        self.send()
        self.cloud.printer = lambda dn, s, sent: (1, "Cube.gcode") if len(sent) > 1 else (2, "Cube.gcode")
        self.assertIn("Started on 1 of 1", self.send()["text"])
        self.assertEqual(len(self.cloud.prints), 2)

    def test_BUG_same_printer_listed_twice_prints_once(self):
        self.send(A, A)
        self.assertEqual(len(self.cloud.prints), 1)

    def test_BUG_printer_that_got_busy_meanwhile_is_skipped(self):
        self.cloud.devices[A] = {"multicolor": True}      # it gets busy while the file downloads
        self.cloud.printer = lambda dn, s, sent: (1, "Other.gcode") if s > 5 else (0, "")
        r = self.send()
        self.assertEqual(self.cloud.prints, [])
        self.assertIn("Started on 0 of 1", r["text"])

    def test_BUG_lost_reply_still_sees_the_print_start(self):
        """Made up: the reply was lost after the cloud took the print."""
        for err in (TimeoutError("timed out"), RuntimeError("HTTP 504 on /x: gateway")):
            self.cloud.prints.clear()
            self.cloud.dispatch_error[A] = err
            r = self.send()
            self.assertIn("Started on 1 of 1", r["text"])
            self.assertEqual(len(self.cloud.prints), 1)

    def test_BUG_lost_reply_and_no_start_says_check_the_printer(self):
        self.cloud.dispatch_error[A] = TimeoutError("timed out")
        self.cloud.printer = lambda dn, s, sent: (0, "")
        r = self.send()
        self.assertIn("before sending again", r["text"])
        self.assertTrue(r["ok"])     # ok clears the ticks, so a second press needs a fresh choice
        self.assertEqual(len(self.cloud.prints), 1)

    # --- 4b. "started" only when it did -------------------------------------------------------------------
    def test_BUG_dropped_print_is_not_called_started(self):
        self.cloud.printer = lambda dn, s, sent: (0, "")
        r = self.send()
        self.assertIn("Started on 0 of 1", r["text"])
        self.assertNotIn("print started", self.lines())
        self.assertEqual(len(self.cloud.prints), 1)

    def test_BUG_another_job_is_not_our_start(self):
        self.cloud.printer = lambda dn, s, sent: (1, "Other.gcode") if sent else (0, "")
        self.assertIn("Started on 0 of 1", self.send()["text"])

    def test_BUG_unreadable_status_is_not_called_started(self):
        self.cloud.status_error = lambda s: bool(self.cloud.prints)
        self.assertIn("Started on 0 of 1", self.send()["text"])
        self.assertIn("couldn't confirm", self.lines())

    def test_short_print_already_finished_counts_as_started(self):
        self.cloud.printer = lambda dn, s, sent: (2, "Cube.gcode") if sent else (0, "")
        self.assertIn("Started on 1 of 1", self.send()["text"])

    def test_BUG_old_finished_print_is_not_our_start(self):
        """Status unreadable before sending, then the last run of the same file shows as complete."""
        self.cloud.printer = lambda dn, s, sent: (2, "Cube.gcode")
        self.cloud.status_error = lambda s: self.cloud.commits and not self.cloud.prints
        self.assertIn("Started on 0 of 1", self.send()["text"])
        self.assertIn("couldn't confirm", self.lines())
        self.assertEqual(len(self.cloud.prints), 1)

    def test_BUG_cancel_between_printers_names_the_one_already_sent(self):
        self.cancel_when("Printer-A: print")
        r = self.send(A, B)
        self.assertEqual([d for d, _ in self.cloud.prints], [A])
        self.assertIn("Already sent to Printer-A", r["text"])

    def test_BUG_stop_waiting_does_not_claim_a_start(self):
        self.cloud.printer = lambda dn, s, sent: (0, "")
        self.cancel_when("Waiting for the printers")
        r = self.send()
        self.assertIn("Started on 0 of 1", r["text"])
        self.assertIn("couldn't confirm", self.lines())

    # --- printers that rename the file ------------------------------------------------------------
    def test_BUG_start_is_seen_when_the_printer_renames_the_file(self):
        """CrealityBridge saves spaces and symbols as "_" (both printers, 2026-12-20)."""
        ours = lambda now, name, before=(0, ""): w.is_our_print(now, before, name)
        self.assertTrue(ours((1, "Lid_v3_3h19m12s_0.20mm_PLA.gcode"), "Lid v3_3h19m12s_0.20mm_PLA.gcode"))
        self.assertTrue(ours((1, "Cube__50___2_.gcode"), "Cube (50%)(2).gcode"))

    def test_names_the_printer_keeps_still_match(self):
        self.assertTrue(w.is_our_print((1, "Lid v3 (2).gcode"), (0, ""), "Lid v3 (2).gcode"))
        self.assertTrue(w.is_our_print((1, "Lid%20v3%20%282%29.gcode"), (0, ""), "Lid v3 (2).gcode"))

    def test_renamed_file_is_not_mistaken_for_another_print(self):
        self.assertFalse(w.is_our_print((1, "Some_Other_Part.gcode"), (0, ""), "Lid v3.gcode"))
        # the same file was already printing, or already finished, before we sent it
        self.assertFalse(w.is_our_print((1, "Lid_v3.gcode"), (1, "Lid_v3.gcode"), "Lid v3.gcode"))
        self.assertFalse(w.is_our_print((2, "Lid_v3.gcode"), (2, "Lid_v3.gcode"), "Lid v3.gcode"))

    # --- file names: the same as the Cloud Uploader ------------------------------------------------------
    def plate_name(self, text):
        with open(self.gcode, "w") as f:
            f.write(text)
        return w.describe_plate(self.gcode)["file_name"]

    def test_file_name_matches_the_uploader(self):
        self.assertEqual(self.plate_name(
            "; printing object Cube.stl id:0 copy 0\n; printing object Ball.stl id:1 copy 0\nG28\n"
            "; estimated printing time (normal mode) = 29m 30s\n; layer_height = 0.19\n"
            "; filament_type = PLA;PETG\n; printer_model = Creality Ender-5 Plus\n"),
            "Cube_29m30s_0.19mm_PLA_Creality_Ender-5_Plus.gcode")
        self.assertEqual(w.describe_plate(self.gcode)["file_base"], "Cube_29m30s_0.19mm_PLA")

    def test_page_puts_the_ticked_printers_name_in(self):
        js = re.search(r"^function autoName.*$", w.PAGE_HTML, re.M).group(0)
        js += """
            const pl={file_name:"Cube_PLA_Ender.gcode", file_base:"Cube_PLA"}, c={name:" Big  Chris "}, l={name:"Larry"};
            console.log([autoName(pl,[]), autoName(pl,[c]), autoName(pl,[c,l])].join("|"));"""
        if not shutil.which("node"):
            self.skipTest("needs Node.js")
        out = subprocess.run(["node", "-e", js], capture_output=True, text=True)
        self.assertEqual(out.stdout.strip(), "Cube_PLA_Ender.gcode|Cube_PLA_Big_Chris.gcode|Cube_PLA_Ender.gcode", out.stderr)

    def test_file_name_without_any_details(self):
        self.assertEqual(self.plate_name("G28\n"), "Print.gcode")

    # --- 5. the log ---------------------------------------------------------------------------------------
    def test_BUG_log_lines_reach_orcas_python_log(self):
        self.send()
        self.assertIn("Cloud file check reply", self.err.getvalue())
        self.assertEqual(self.out.getvalue(), "")

    def test_BUG_log_leaves_out_account_details(self):
        self.cloud.parse = lambda s: 9      # logs the reply on the failure path too
        self.send()
        text = self.out.getvalue() + self.err.getvalue()
        self.assertIn("parseState", text)
        for secret in ("Someone", "987654", "SECRET-TOKEN"):
            self.assertNotIn(secret, text)

    def test_BUG_no_plain_print_left_in_the_source(self):
        with open(SOURCE, encoding="utf-8") as f:
            calls = re.findall(r"(?<![\w.])print\([^\n]*", f.read())
        self.assertEqual([c for c in calls if "sys.stderr" not in c], [])


if __name__ == "__main__":
    unittest.main(verbosity=2)
