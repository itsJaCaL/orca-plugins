# Roadmap: Cloud Uploader for Creality

Live: **1.10.0** (published 2026-12-22 via GitHub release).

## 1.9.0: published 2026-12-22 (inside 1.10.0)

Portuguese (Brazil) for @lenonmoreschi, who offered to correct the wording. English stays in the code; Portuguese is two tables: `PT_BR` in the Python (messages from the plugin, translated on the way to the tab, so the upload code is untouched) and `PT` in the page's script. Language: the setting (Auto / English / Português, saved as `LANGUAGE`); Auto takes OrcaSlicer's language if `orca.host.app_info()` gives one, else the tab's (browser/system) language, else the system locale. `tests/test_language.py` fails if a text on the page has no Portuguese line. Spanish would be one more table.

## 1.8.5: published 2026-12-20

CFS slot mapping (@lenonmoreschi, Hi with CFS): `filamentId` in `filamentsList` is the G-code tool (T0 = T1A, T1 = T1B), not the slot. `cId` is the slot. Read from Creality Print 7.2's send page (`resources/web/sendToPrinterPage`). Tested against the fake cloud, and needs Lenon to confirm on the Hi.

Sent to Chris through the real cloud on 2026-12-20 with two swapped filaments (T0 to slot 3, T1 to slot 2). The cloud passed the list on unchanged and the updated CrealityBridge set T0 to gate 2 and T1 to gate 1. Happy Hare paused at its gate check before heating and the job was cancelled, so no colour change has been printed yet.

Happy Hare users need the CrealityBridge update first (gate from `cId`, on its main since 2026-12-20). Workbench 1.3.4 and Model Browser 1.4.1 have the same fix.

## 1.8.4: published 2026-12-20

Start check compares file names the way CrealityBridge saves them (spaces and symbols as "_"). Seen on both printers on 2026-12-20. Tested against the fake cloud and the two real file names; not yet seen confirming a real print.

## 1.8.3: published 2026-12-19

Tests: `python tests/test_cloud_send.py` (fake cloud). Point it at `dev/old_v1.8.2.py` to see the old version fail.

What the real cloud did on 2026-12-19 (uploads only, nothing printed):
- Check state: 11 uploads, 6 still at state 0 after 6 to 19 minutes, the others settled in 2 to 110 seconds. Not linked to file type or size.
- State 4 = no slicer details, not a rejection. All 52 such files in the account were hand-made, and 36 of their 38 print jobs finished.
- Saving again within about 3 seconds gives code 1088. It worked again after 10 to 21 seconds.
- `downloadLink` worked within a second of saving, at state 0.

Still unproven: that the missing `parseGCode` step is why Lenon's Hi drops jobs. Needs Lenon to test 1.8.3.

## 1.8.1: published 2026-12-18

1. No way to cancel during the second file check (@lenonmoreschi, 2026-12-16): Stop waiting button. Done, tested against a fake cloud only.
2. Still open from the same report: Upload & Print on 1.8.0 does nothing on Lenon's printer, the file isn't in the cloud uploads, and the check stays at state 0. Cause unknown. Needs the "Cloud file check reply" lines from Lenon's Orca log.

## 1.7.0: published 2026-12-12 (from Orca Cloud comments of 2026-12-12)

1. Plate picker sent the wrong plate / old file, 6th plate missing (@orca_c2c2b45f4c): one entry per plate (newest file), auto-refresh every 4 s, preview picture. Done.
2. Hi Combo: "success" but nothing prints on 1.6.2 (@lenonmoreschi): quick send, watch pollState up to 90 s, then wait for parseState 3 and send once more. Done; needs Lenon to confirm. Unknown: whether his Hi is a real Hi or a Pi bridge.
3. Still open from Lenon: choosing filament in the phone app (not ours).

## 1.5.1: published 2026-12-03, Low risk (quick fixes from Orca Cloud comments)

Items 1–3 are done. Item 1 still needs confirming on a real Creality Hi: Lenon was asked to retest (reply posted 2026-12-03).
Found while testing: Creality Cloud's file check took ~3 minutes on a busy day, so the plugin now waits up to 10 minutes and shows a timer.

| # | Item | Asked by | Effort | Notes |
|---|---|---|---|---|
| 1 | **Creality Hi cancels the print** right after Upload & Print (plugin says success, printer shows no error) | @lenonmoreschi | Small, if the guess is right | Upload & Print sends `addSingleTask` straight after the commit. It does **not** wait for Creality Cloud to finish checking the file (`parseState 3`), which Send to Printer and Creality Print both do. A printer that tries to download too early may drop the job without an error. Fix: call `wait_for_cloud_download_link()` before dispatch and use the cloud's `downloadLink`. Ask Lenon which printer profile he sliced with and whether Send to Printer (don't print) works on the Hi. |
| 2 | **Show the CFS colours before picking a slot** | @lenonmoreschi | Small (UI only) | The slot drop-down is text only (`T1A · PLA · name`). A drop-down can't show colour swatches. Add a "Loaded in your CFS" strip of swatches above the mapping: slot, colour, material, metres left. Clicking a swatch could set the slot for the selected filament. |
| 3 | **Cancel button** while uploading | @orca_c2c2b45f4c | Small to medium | Add a cancel flag checked between steps (post-processing → compress → upload → commit → cloud check → dispatch / send). The upload is one request, so a cancel mid-upload stops right after it. The main win is stopping **before the print starts**. After the commit the file stays in Cloud Files (deleting it needs a cloud call we haven't found yet). Cancelling Send to Printer only stops watching; the printer may still download the file. |

## Later

| # | Item | Asked by | Effort | Notes |
|---|---|---|---|---|
| 4 | ✅ Done in **Creality Cloud Workbench 1.1.0** (2026-12-03). **Browse the printer's own files** and print one that's already on it | @orca_c2c2b45f4c | Large | Needs the printer's file-list and print-local-file commands. We haven't captured those yet: capture Creality Print's printer file page first. Fits the "Workbench for Creality Cloud" idea better than the uploader. |
| 5 | Translations (Spanish + Portuguese first, English fallback, browser language) | (planned) | Medium | Portuguese done in 1.9.0. Spanish: add a table like `PT_BR`/`PT`. |
| 6 | ✅ Done in **Creality Cloud Workbench 1.1.0** (Send tab, 2026-12-03). Print farm: send to several printers | (planned), @lenonmoreschi offered to help | Large | Lenon runs a farm (Creality Hi with CFS, Anycubic). |

Items 1–3 need only plugin changes: no new cloud calls.
