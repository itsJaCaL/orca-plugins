"""Upload & Print against a fake Creality Cloud: no network, no printer, no real waiting.

Run:            python tests/test_cloud_send.py
Older version:  python tests/test_cloud_send.py "dev/old_v1.8.2.py"
                (the tests named BUG must FAIL there; that proves they can see the bug)

Every cloud reply used here was seen on the real cloud on 2026-12-19, except where a test says otherwise.
"""
import contextlib
import importlib.util
import io
import json
import os
import re
import sys
import tempfile
import threading
import types
import unittest
from pathlib import Path

HERE = os.path.dirname(os.path.abspath(__file__))
SOURCE = os.path.join(HERE, "..", "creality_cloud_direct_uploader_any_any.py")
if len(sys.argv) > 1 and sys.argv[1].endswith(".py"):
    SOURCE = sys.argv.pop(1)

sys.dont_write_bytecode = True
sys.modules["orca"] = types.SimpleNamespace(
    base=object, plugin=lambda c: c, host=types.SimpleNamespace(),
    pages=types.SimpleNamespace(PagesPluginCapabilityBase=object))
spec = importlib.util.spec_from_file_location("uploader", SOURCE)
u = importlib.util.module_from_spec(spec)
spec.loader.exec_module(u)

PRINTER, GCODE_ID, LINK = "printer-1", "gcode-1", "https://file2-cdn.creality.com/model/slice/X.gcode.gz"
RATE_LIMIT = "Please do not repeat the same operation many times. Take a rest and try it later."


class Clock:
    """Stands in for the time module, so a 10 minute wait takes no time."""

    def __init__(self):
        self.now = 1_000_000.0

    def time(self):
        return self.now

    monotonic = time

    def sleep(self, secs):
        self.now += secs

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
            self.clock.sleep(secs or 0)
        return self.flag


class Cloud:
    """Answers the calls the plugin makes and counts the prints that reached the printer."""

    def __init__(self, clock):
        self.clock, self.t0 = clock, clock.now
        self.prints, self.commits = [], 0
        self.payloads = []
        self.rate_limited = 0                          # refuse this many saves with code 1088
        self.parse = lambda secs: 3                    # parseState by seconds since start
        self.printer = lambda secs, prints: (1 if prints else 0, self.file_name if prints else "")
        self.file_name = "Cube.gcode"
        self.status_error = lambda secs: False
        self.multicolour = False
        self.cfs_types = ["PLA"] * 4                   # "" = no filament type set
        self.cfs_colours = ["#FFFFFFFF"] * 4
        self.answers_prepare = True
        self.prepared_at = self.ready_at = None
        self.dispatch_error = None                     # raised after the print was taken

    def secs(self):
        return self.clock.now - self.t0

    def post(self, base, path, payload, uid, token, duid):
        if path.endswith("getOssInfo"):
            return {"code": 0, "result": {"info": {"endpoint": "oss.example", "file": {
                "bucket": "b", "prefixPath": "model", "cdnHost": "https://file2-cdn.creality.com"}}}}
        if path.endswith("getAliyunInfo"):
            return {"code": 0, "result": {"aliyunInfo": {"accessKeyId": "a", "secretAccessKey": "b", "sessionToken": "c"}}}
        if path.endswith("uploadGcode"):
            self.commits += 1
            if self.rate_limited:
                self.rate_limited -= 1
                body = {"code": 1088, "msg": RATE_LIMIT}
                raise RuntimeError(f"API Error on {path} -> Code 1088: {RATE_LIMIT} | Full: {json.dumps(body)}")
            self.file_name = payload["list"][0]["name"]
            return {"code": 0, "result": {"list": [{"id": GCODE_ID}]}}
        if path.endswith("gcodev2/detail"):
            return {"code": 0, "result": {"parseState": self.parse(self.secs()), "downloadLink": LINK}}
        if path.endswith("addSingleTask"):
            self.prints.append(self.secs())
            self.payloads.append(payload)
            if self.dispatch_error:
                err, self.dispatch_error = self.dispatch_error, None
                raise err
            return {"code": 0, "result": {}}
        if path.endswith("pollState"):
            if self.status_error(self.secs()):
                raise TimeoutError("timed out")
            state, name = self.printer(self.secs(), self.prints)
            attrs = [{"key": "state", "value": state, "lastUpdateTs": 1}]
            if name:
                attrs.append({"key": "printFileName", "value": name, "lastUpdateTs": 1})
            return {"code": 0, "result": [{"deviceName": PRINTER, "connect": 1, "iotAttr": attrs}]}
        if path.endswith("getAvailableDevices"):
            return {"code": 0, "result": {"list": [{"deviceName": PRINTER, "tbId": "tb", "model": "Hi",
                                                     "deviceType": {"multicolor": self.multicolour}}]}}
        if "/rpc/twoway/" in path:
            params = payload["params"]
            if "cfsList" in params:
                return {"code": 0, "result": {"cfsList": [{"portList": [
                    {"cId": f"T1{c}", "filamentType": t, "filamentsColor": col}
                    for c, t, col in zip("ABCD", self.cfs_types, self.cfs_colours)]}]}}
            if "parseGCode" in params:
                self.prepared_at = self.secs()
                self.prepare_params = params
            if "queryParseGCode" in params and self.answers_prepare:
                done = min(100, (self.secs() - self.prepared_at) * 5)
                if done >= 100 and self.ready_at is None:
                    self.ready_at = self.secs()
                return {"code": 0, "result": {"progress": done, "state": 2 if done >= 100 else 1}}
        return {"code": 0, "result": {}}


class SendTest(unittest.TestCase):
    def setUp(self):
        self.clock = Clock()
        self.cloud = Cloud(self.clock)
        self.saved = {k: getattr(u, k) for k in (
            "time", "threading", "cxy_post_json", "cxy_get_json", "upload_to_alibaba_oss", "find_session_gcodes",
            "run_active_pipeline_post_processing", "ensure_hosts_approved_on_ui_thread", "orca_notify",
            "_build_formatted_gcode_name")}
        self.tmp = tempfile.TemporaryDirectory()
        self.gcode = os.path.join(self.tmp.name, "plate.gcode")
        with open(self.gcode, "w") as f:
            f.write("G28\n")
        self.workers = []
        test = self

        class Thread:
            def __init__(self, target, daemon=None, args=()):
                self.target = target

            def start(self):
                test.workers.append(self.target)

        u.time = self.clock
        u.threading = types.SimpleNamespace(Event=lambda: FakeEvent(self.clock), Thread=Thread, Lock=threading.Lock)
        u.cxy_post_json = self.cloud.post
        u.cxy_get_json = lambda *a: {"result": []}
        u.upload_to_alibaba_oss = lambda *a: 200
        u.find_session_gcodes = lambda: [self.gcode]
        u.run_active_pipeline_post_processing = lambda p: p
        u.ensure_hosts_approved_on_ui_thread = lambda h: None
        u.orca_notify = lambda *a: None
        u._build_formatted_gcode_name = lambda *a: "Cube.gcode"
        self.page = u.CrealityCloudUploaderPage()
        self.messages = []
        self.page.post_message = self.messages.append
        self.page.get_config = lambda: "{}"
        self.page.save_config = lambda s: True

    def tearDown(self):
        for k, v in self.saved.items():
            setattr(u, k, v)
        self.tmp.cleanup()

    def press(self, **extra):
        self.page.on_message({"action": "upload", "uid": "1", "token": "t", "device_id": PRINTER,
                              "gcode_path": self.gcode, **extra})

    def run_workers(self):
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            while self.workers:
                self.workers.pop(0)()

    def send(self, **extra):
        self.press(**extra)
        self.run_workers()
        return [m for m in self.messages if m.get("type") == "upload_result"][-1]

    # --- CFS slot mapping ---------------------------------------------------------------------
    # Shape read from Creality Print 7.2's send page: cId = CFS slot, filamentId = G-code tool (T0 = T1A, T1 = T1B).
    PINK_1_RED_3 = [{"index": 0, "slot": "T1A", "cId": "T1A", "type": "PLA", "color": "#FF80C0"},
                    {"index": 1, "slot": "T1C", "cId": "T1C", "type": "PLA", "color": "#FF0000"}]

    def sent_mapping(self, rows):
        self.send(use_cfs=True, cfs_map=rows)
        return [(f["filamentId"], f["cId"]) for f in self.cloud.payloads[-1]["filamentsList"]]

    def test_BUG_second_filament_goes_to_the_slot_that_was_picked(self):
        """Lenon's Hi: pink in slot 1, red in slot 3. Tool 1 must be sent to T1C, not left on the empty slot 2."""
        self.assertEqual(self.sent_mapping(self.PINK_1_RED_3), [("T1A", "T1A"), ("T1B", "T1C")])
        self.assertEqual(self.cloud.payloads[-1]["enableCfs"], 1)

    def test_BUG_unused_filament_does_not_shift_the_tools(self):
        rows = [dict(self.PINK_1_RED_3[0], index=0), dict(self.PINK_1_RED_3[1], index=2, slot="T1B", cId="T1B")]
        self.assertEqual(self.sent_mapping(rows), [("T1A", "T1A"), ("T1C", "T1B")])

    def test_BUG_fifth_filament_is_the_second_box(self):
        self.assertEqual(self.sent_mapping([dict(self.PINK_1_RED_3[0], index=4)]), [("T2A", "T1A")])

    def test_BUG_mapping_is_the_same_when_the_print_is_sent_again(self):
        self.cloud.printer = lambda secs, prints: (1, "Cube.gcode") if len(prints) > 1 else (0, "")
        self.sent_mapping(self.PINK_1_RED_3)
        self.assertEqual(len(self.cloud.payloads), 2)
        for p in self.cloud.payloads:
            self.assertEqual([f["filamentId"] for f in p["filamentsList"]], ["T1A", "T1B"])

    def test_BUG_log_shows_the_mapping_but_no_account_details(self):
        lines, real = [], u.log
        u.log = lines.append
        try:
            self.send(use_cfs=True, cfs_map=self.PINK_1_RED_3, token="SECRET-TOKEN")
        finally:
            u.log = real
        line = [x for x in lines if "filamentsList" in x][0]
        self.assertEqual(json.loads(line.split("filamentsList: ")[1]), self.cloud.payloads[-1]["filamentsList"])
        self.assertNotIn("SECRET-TOKEN", "".join(lines))

    # --- normal sends -------------------------------------------------------------------------
    def test_normal_print_is_sent_once(self):
        r = self.send()
        self.assertTrue(r["success"])
        self.assertEqual(len(self.cloud.prints), 1)

    def test_dropped_job_is_sent_again_once_the_check_is_done(self):
        """The Creality Hi case (@lenonmoreschi): the first job is dropped, the second one starts."""
        self.cloud.parse = lambda s: 3 if s > 120 else 0
        self.cloud.printer = lambda s, p: (1, "Cube.gcode") if len(p) > 1 else (0, "")
        r = self.send()
        self.assertTrue(r["success"])
        self.assertEqual(len(self.cloud.prints), 2)

    def test_save_to_cloud_never_prints(self):
        self.send(upload_only=True)
        self.assertEqual(self.cloud.prints, [])

    def test_add_to_workbench_queue_never_prints_and_queues_the_cloud_file(self):
        real = u.wb_data_dir
        u.wb_data_dir = lambda storage=None: Path(self.tmp.name) / "creality_workbench_data"
        try:
            r = self.send(queue_only=True)
            r2 = self.send(queue_only=True)
        finally:
            u.wb_data_dir = real
        self.assertTrue(r["success"], r)
        self.assertIn("number 1", r["headline"])
        self.assertIn("number 2", r2["headline"])
        self.assertEqual(self.cloud.prints, [])
        q = json.loads((Path(self.tmp.name) / "creality_workbench_data" / "queue.json").read_text(encoding="utf-8"))
        item = q[PRINTER][0]
        self.assertEqual((item["kind"], item["name"], item["from"]), ("cloud", "Cube.gcode", "uploader"))
        self.assertTrue(item["gcodeId"])

    def test_add_to_workbench_queue_needs_a_printer(self):
        self.page.on_message({"action": "upload", "uid": "1", "token": "t", "device_id": "", "gcode_path": self.gcode,
                              "queue_only": True})
        self.run_workers()
        self.assertEqual(self.cloud.prints, [])

    # --- multi-colour printers (CFS): the order Creality Print 7.2 uses ---------------------------
    def test_BUG_cfs_printer_gets_the_file_before_the_print(self):
        """Read from Creality Print's code. The fake printer, like the theory for @lenonmoreschi's Hi, drops any
        job it isn't ready for; whether the real Hi does that is NOT proven here."""
        c = self.cloud
        c.multicolour, c.parse = True, lambda s: 0   # and the cloud check is stalled
        c.printer = lambda s, p: (1, "Cube.gcode") if c.ready_at is not None and any(t >= c.ready_at for t in p) else (0, "")
        r = self.send()
        self.assertIn("has started", r.get("headline", ""), r)
        self.assertEqual(len(c.prints), 1)
        self.assertNotIn("isOnlySend", c.prepare_params)

    def test_BUG_cfs_with_one_loaded_spool_still_gets_that_step(self):
        """Creality Print counts every slot that reports a colour, even with no filament type. The colour list on
        the page must still leave those out. Whether a real empty slot reports a colour is NOT known."""
        self.cloud.multicolour, self.cloud.cfs_types = True, ["PLA", "", "", ""]
        r = self.send()
        self.assertIn("has started", r["headline"])
        self.assertIsNotNone(self.cloud.prepared_at)
        self.assertEqual([s["slot"] for s in u.fetch_cfs_slots("1", "t", "d", "tb")], ["T1A"])

    def test_slots_without_a_colour_are_not_counted(self):
        self.cloud.multicolour = True
        self.cloud.cfs_types, self.cloud.cfs_colours = ["PLA", "", "", ""], ["#FFFFFFFF", "", "", ""]
        self.assertIn("has started", self.send()["headline"])
        self.assertIsNone(self.cloud.prepared_at)

    def test_single_colour_printer_skips_that_step(self):
        self.send()
        self.assertIsNone(self.cloud.prepared_at)

    def test_cfs_printer_that_does_not_know_the_step_still_prints(self):
        self.cloud.multicolour, self.cloud.answers_prepare = True, False
        r = self.send()
        self.assertIn("has started", r["headline"])
        self.assertEqual(len(self.cloud.prints), 1)
        self.assertLess(self.cloud.prints[0], 40)

    def test_cancel_while_the_printer_downloads_prints_nothing(self):
        self.cloud.multicolour = True
        real = self.page.post_message

        def post(m):
            real(m)
            if "downloading" in str(m.get("text")):
                self.page._upload_cancel.set()
        self.page.post_message = post
        r = self.send()
        self.assertTrue(r.get("cancelled"), r)
        self.assertEqual(self.cloud.prints, [])

    def test_BUG_stalled_cloud_check_does_not_stop_the_second_send(self):
        """6 of 11 real uploads were still at state 0 after up to 18 minutes (2026-12-19)."""
        self.cloud.parse = lambda s: 0
        self.cloud.printer = lambda s, p: (1, "Cube.gcode") if len(p) > 1 else (0, "")
        r = self.send()
        self.assertTrue(r["success"], r)
        self.assertEqual(len(self.cloud.prints), 2)

    # --- "refused last time, passes this time" ------------------------------------------------
    def test_BUG_state_4_file_is_still_printed(self):
        """State 4 = no slicer details found. The link works and printers print it (36 of 38 real jobs)."""
        self.cloud.parse = lambda s: 4
        r = self.send()
        self.assertTrue(r["success"], r)
        self.assertEqual(len(self.cloud.prints), 1)

    def test_BUG_result_does_not_depend_on_when_the_check_is_read(self):
        """Same file, read just before and just after the cloud settles on state 4: same answer."""
        got = []
        for state in (0, 4):
            self.cloud.prints.clear()
            self.cloud.parse = lambda s, v=state: v
            got.append((self.send()["success"], len(self.cloud.prints)))
        self.assertEqual(got[0], got[1])

    def test_BUG_state_4_does_not_block_the_second_send(self):
        self.cloud.parse = lambda s: 4 if s > 45 else 0
        self.cloud.printer = lambda s, p: (1, "Cube.gcode") if len(p) > 1 else (0, "")
        r = self.send()
        self.assertTrue(r["success"], r)
        self.assertEqual(len(self.cloud.prints), 2)

    # --- the cloud's "take a rest" limit --------------------------------------------------------
    def test_BUG_rate_limited_save_waits_and_goes_through(self):
        self.cloud.rate_limited = 3
        r = self.send()
        self.assertTrue(r["success"], r)
        self.assertEqual(len(self.cloud.prints), 1)

    def test_BUG_endless_rate_limit_gives_a_plain_message(self):
        self.cloud.rate_limited = 10_000
        r = self.send()
        self.assertFalse(r["success"])
        self.assertNotIn("Full:", r["error"])
        self.assertEqual(self.cloud.prints, [])
        self.assertLess(self.cloud.commits, 40)

    # --- "paid twice": one press, one print -----------------------------------------------------
    def test_BUG_two_presses_make_one_print(self):
        self.press()
        self.press()
        self.run_workers()
        self.assertEqual(len(self.cloud.prints), 1)

    def test_BUG_failing_to_prepare_the_plate_unlocks_the_buttons(self):
        """Anything that failed between "upload started" and the upload itself left every button greyed out."""
        def broken(*a):
            raise OSError("disk full")
        u._build_formatted_gcode_name = broken
        self.press()
        self.assertEqual(self.messages[-1]["type"], "upload_result")
        self.assertIn("disk full", self.messages[-1]["error"])
        u._build_formatted_gcode_name = lambda *a: "Cube.gcode"
        self.assertTrue(self.send()["success"])

    def test_BUG_cancel_with_nothing_running_unlocks_the_buttons(self):
        self.page.on_message({"action": "cancel_upload"})
        self.assertEqual([m["type"] for m in self.messages], ["upload_result"])

    def test_cancel_while_running_leaves_the_buttons_locked(self):
        self.press()
        self.page.on_message({"action": "cancel_upload"})
        self.assertEqual(self.messages[-1]["type"], "upload_progress")

    def test_can_send_again_after_the_first_finished(self):
        self.send()
        self.send()
        self.assertEqual(len(self.cloud.prints), 2)

    def test_BUG_short_print_already_finished_is_not_sent_again(self):
        """It started and finished while the status couldn't be read: state 2 (complete), our file."""
        self.cloud.status_error = lambda s: 3 < s < 80
        self.cloud.printer = lambda s, p: (2, "Cube.gcode") if p and s > 5 else (0, "")
        self.send()
        self.assertEqual(len(self.cloud.prints), 1)

    def test_BUG_unreadable_status_is_not_sent_again(self):
        """Idle was seen once, then the status went dark: we can't tell, so don't risk a second print."""
        self.cloud.status_error = lambda s: s > 3
        self.cloud.printer = lambda s, p: (0, "")
        r = self.send()
        self.assertEqual(len(self.cloud.prints), 1)
        self.assertTrue(r.get("warning"), r)   # 1.8.2 only said "timed out"

    def test_BUG_start_watch_says_unknown_when_status_goes_dark(self):
        self.cloud.status_error = lambda s: s > 3
        self.cloud.printer = lambda s, p: (0, "")
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            self.assertIsNone(u.wait_for_printer_start("1", "t", "d", PRINTER, "Cube.gcode"))

    def test_BUG_lost_reply_still_sees_the_print_start(self):
        """Reply lost after the cloud took the print (made-up case, not seen live)."""
        self.cloud.dispatch_error = TimeoutError("timed out")
        r = self.send()
        self.assertEqual(len(self.cloud.prints), 1)
        self.assertTrue(r["success"], r)        # 1.8.2 said it failed, which invites a second press

    def test_BUG_server_error_still_sees_the_print_start(self):
        """HTTP 5xx after the cloud took the print (made-up case, not seen live)."""
        self.cloud.dispatch_error = RuntimeError("HTTP 504 on /api/rest/print/cluster/addSingleTask: gateway")
        r = self.send()
        self.assertEqual(len(self.cloud.prints), 1)
        self.assertIn("has started", r.get("headline", ""), r)

    def test_BUG_server_error_is_never_sent_again(self):
        self.cloud.dispatch_error = RuntimeError("HTTP 502 on /api/rest/print/cluster/addSingleTask: gateway")
        self.cloud.printer = lambda s, p: (0, "")
        r = self.send()
        self.assertEqual(len(self.cloud.prints), 1)
        self.assertTrue(r.get("warning"), r)

    def test_BUG_server_error_on_the_second_send_still_sees_the_start(self):
        def printer(s, p):
            if len(p) == 1:
                self.cloud.dispatch_error = RuntimeError("HTTP 500 on /api/rest/print/cluster/addSingleTask: oops")
            return (1, "Cube.gcode") if len(p) > 1 else (0, "")
        self.cloud.printer = printer
        r = self.send()
        self.assertEqual(len(self.cloud.prints), 2)
        self.assertIn("has started", r.get("headline", ""), r)

    def test_a_real_refusal_still_says_it_failed(self):
        for text in ("HTTP 401 on /x: sign in", "API Error on /x -> Code 500: no | Full: {}"):
            self.cloud.prints.clear()
            self.cloud.dispatch_error = RuntimeError(text)
            self.assertFalse(self.send()["success"], text)
            self.assertEqual(len(self.cloud.prints), 1)

    def test_lost_reply_is_never_sent_again(self):
        self.cloud.dispatch_error = TimeoutError("timed out")
        self.cloud.printer = lambda s, p: (0, "")
        self.send()
        self.assertEqual(len(self.cloud.prints), 1)

    def test_BUG_started_another_job_while_waiting_is_not_our_start(self):
        self.cloud.parse = lambda s: 3 if s > 200 else 0     # the other job starts during this wait
        self.cloud.printer = lambda s, p: (1, "Other.gcode") if s > 120 else (0, "")
        r = self.send()
        self.assertNotIn("has started", r.get("headline", ""))
        self.assertEqual(len(self.cloud.prints), 1)

    def test_same_file_printed_before_still_gets_its_second_send(self):
        """The last print was this same file (state 2). A dropped job must still be noticed."""
        self.cloud.printer = lambda s, p: (1, "Cube.gcode") if len(p) > 1 else (2, "Cube.gcode")
        r = self.send()
        self.assertTrue(r["success"])
        self.assertEqual(len(self.cloud.prints), 2)

    def test_BUG_old_finished_print_is_not_our_start(self):
        """Status unreadable before sending, then the last run of the same file shows as complete. It could be the
        old print or a very short new one: don't claim it started, and don't risk a second print."""
        self.cloud.status_error = lambda s: not self.cloud.prints
        self.cloud.printer = lambda s, p: (2, "Cube.gcode")
        r = self.send()
        self.assertNotIn("has started", r["headline"])
        self.assertTrue(r.get("warning"), r)
        self.assertEqual(len(self.cloud.prints), 1)

    def test_BUG_old_finished_print_seen_late_is_not_our_start(self):
        """The same, but the finished print only shows up during the wait before the second send."""
        self.cloud.parse = lambda s: 3 if s > 200 else 0
        self.cloud.status_error = lambda s: not self.cloud.prints
        self.cloud.printer = lambda s, p: (2, "Cube.gcode") if s > 120 else (0, "")
        r = self.send()
        self.assertNotIn("has started", r["headline"])
        self.assertEqual(len(self.cloud.prints), 1)

    def test_start_watch_says_unknown_for_an_old_finished_print(self):
        self.cloud.printer = lambda s, p: (2, "Cube.gcode")
        self.assertIsNone(u.wait_for_printer_start("1", "t", "d", PRINTER, "Cube.gcode"))

    def test_print_still_starts_when_status_was_unreadable_before(self):
        self.cloud.status_error = lambda s: not self.cloud.prints
        self.assertIn("has started", self.send()["headline"])

    def test_unknown_check_state_still_stops(self):
        self.cloud.parse = lambda s: 9
        self.assertFalse(self.send()["success"])
        self.assertEqual(self.cloud.prints, [])

    # --- "success" when nothing started -----------------------------------------------------------
    def test_BUG_printer_busy_with_another_job_is_not_our_start(self):
        """Printing with no file name given, and it was already printing before we sent."""
        self.cloud.printer = lambda s, p: (1, "")
        r = self.send()
        self.assertNotIn("has started", r.get("headline", ""))
        self.assertEqual(len(self.cloud.prints), 1)

    # --- printers that rename the file ------------------------------------------------------------
    def watch(self, reported, file_name, before=(0, "")):
        self.cloud.printer = lambda s, p: (1, reported)
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            return u.wait_for_printer_start("1", "t", "d", PRINTER, file_name, before=before)

    def test_BUG_start_is_seen_when_the_printer_renames_the_file(self):
        """CrealityBridge saves spaces and symbols as "_" (both printers, 2026-12-20)."""
        self.assertIs(self.watch("Lid_v3_3h19m12s_0.20mm_PLA.gcode",
                                 "Lid v3_3h19m12s_0.20mm_PLA.gcode"), True)
        self.assertIs(self.watch("Cube__50___2_.gcode", "Cube (50%)(2).gcode"), True)

    def test_names_the_printer_keeps_still_match(self):
        self.assertIs(self.watch("Lid v3 (2).gcode", "Lid v3 (2).gcode"), True)
        self.assertIs(self.watch("Lid%20v3%20%282%29.gcode", "Lid v3 (2).gcode"), True)

    def test_renamed_file_is_not_mistaken_for_another_print(self):
        self.assertIsNone(self.watch("Some_Other_Part.gcode", "Lid v3.gcode"))
        # the same file was already printing before we sent it
        self.assertIsNone(self.watch("Lid_v3.gcode", "Lid v3.gcode", before=(1, "Lid_v3.gcode")))

    # --- other messages and the log ---------------------------------------------------------------
    def test_BUG_saving_settings_does_not_unlock_the_buttons(self):
        self.press()
        self.messages.clear()
        self.page.on_message({"action": "save_template", "uid": "1", "token": "t", "device_id": PRINTER})
        self.assertFalse([m for m in self.messages if m.get("type") == "upload_result" and not m.get("not_upload")])
        self.assertIn("if (!msg.not_upload)", u.PAGE_HTML)   # and the page honours it

    def test_BUG_log_lines_reach_orcas_python_log(self):
        """Orca's python_*.log only ever held stderr lines. print() to stdout never arrived."""
        out, err = io.StringIO(), io.StringIO()
        self.press()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            self.workers.pop(0)()
        self.assertIn("Cloud file check reply", err.getvalue())
        self.assertEqual(out.getvalue(), "")

    # --- file names -------------------------------------------------------------------------------
    def names(self, template, **cfg):
        """(name in the preview, name uploaded) for the chosen printer."""
        u._build_formatted_gcode_name = self.saved["_build_formatted_gcode_name"]
        with open(self.gcode, "w") as f:
            f.write("; printing object Cube.stl id:0 copy 0\nG28\n; printer_model = Creality Ender-5 Plus\n")
        u.list_sliced_plates, real = (lambda: [{"path": self.gcode}]), u.list_sliced_plates
        u.plates_for_page, real2 = (lambda p: p), u.plates_for_page
        try:
            page = {"uid": "1", "token": "t", "filename_format": template, "gcode_path": self.gcode,
                    "device_id": PRINTER, "printer_presets": json.dumps({"Big Chris": PRINTER, "Larry": "other"}), **cfg}
            self.page.on_message({"action": "ready", **page})
            self.page.on_message({"action": "upload", **page})
        finally:
            u.list_sliced_plates, u.plates_for_page = real, real2
        preview = [m for m in self.messages if m["type"] == "init_data"][-1]["preview_name"]
        self.workers[:] = self.workers[-1:]    # the upload, not the profile check
        self.run_workers()
        return preview, self.cloud.file_name

    def test_printer_name_in_the_file_name(self):
        self.assertEqual(self.names("{input_filename_base}_{printer_name}"), ("Cube_Big_Chris.gcode",) * 2)

    def test_printer_name_also_when_only_saving_to_the_cloud(self):
        self.assertEqual(self.names("{input_filename_base}_{printer_name}", upload_only=True), ("Cube_Big_Chris.gcode",) * 2)

    def test_printer_name_without_a_printer_is_the_sliced_model(self):
        self.assertEqual(self.names("{input_filename_base}_{printer_name}", device_id=""),
                         ("Cube_Creality_Ender-5_Plus.gcode",) * 2)

    def test_existing_templates_do_not_change(self):
        self.assertEqual(self.names("{input_filename_base}_{printer_model}"), ("Cube_Creality_Ender-5_Plus.gcode",) * 2)

    def test_log_leaves_out_account_details(self):
        text = u._cloud_reply_for_log({"result": {"parseState": 0, "authorId": 123456, "authorInfo": {"nickName": "Someone"}}})
        self.assertIn("parseState", text)
        self.assertNotIn("Someone", text)
        self.assertNotIn("123456", text)

    def test_log_never_contains_the_sign_in_token(self):
        err = io.StringIO()
        self.press(token="SECRET-TOKEN")
        with contextlib.redirect_stdout(err), contextlib.redirect_stderr(err):
            self.workers.pop(0)()
        self.assertFalse(re.search("SECRET-TOKEN", err.getvalue()))


class OrcaLeftOpenTest(unittest.TestCase):
    """Orca names a project's temp folder once, by the day it was made (Model::get_backup_path), and keeps writing
    slices there. Up to 1.10.0 only today's and yesterday's folders were read, so with Orca left open for
    longer every slice was invisible until it was restarted (BoriSRT, 2026-12-25)."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = os.path.join(self.tmp.name, "orcaslicer_model")
        self.real = tempfile.gettempdir
        tempfile.gettempdir = lambda: self.tmp.name

    def tearDown(self):
        tempfile.gettempdir = self.real
        self.tmp.cleanup()

    def session(self, days_ago, pid):
        import datetime
        d = datetime.date.today() - datetime.timedelta(days=days_ago)
        day = f"{u._DAYS[d.weekday()]}_{u._MONTHS[d.month - 1]}_{d.day:02d}"
        meta = os.path.join(self.root, day, f"10_00_00#{pid}#7", "Metadata")
        os.makedirs(meta)
        path = os.path.join(meta, f".{pid}.0.gcode")
        with open(path, "w") as f:
            f.write("G28\n")
        return path

    def test_BUG_slices_are_found_when_orca_has_been_open_for_days(self):
        for days in (2, 5, 20):
            with self.subTest(days=days):
                path = self.session(days, os.getpid())
                self.assertEqual(u.find_session_gcodes(), [path])
                os.remove(path)

    def test_BUG_another_windows_plate_is_not_offered_instead(self):
        mine = self.session(5, os.getpid())
        self.session(0, 999999)
        self.assertEqual(u.find_session_gcodes(), [mine])

    def test_old_sessions_of_other_windows_stay_hidden(self):
        self.session(5, 999999)
        self.assertEqual(u.find_session_gcodes(), [])

    def test_todays_slice_still_comes_first(self):
        self.session(5, os.getpid())
        today = self.session(0, os.getpid())
        self.assertEqual(u.find_session_gcodes(), [today])


if __name__ == "__main__":
    unittest.main(verbosity=2)
