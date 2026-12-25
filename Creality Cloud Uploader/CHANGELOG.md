# Changelog: Cloud Uploader for Creality (was Creality Cloud Uploader & Dispatcher)

Versions: `X.0.0` public release · `x.Y.0` feature · `x.x.Z` fix · `0.x.x` internal testing.
Paste the top entry into the Orca Cloud **Changelog** box when you publish.

## 1.10.1 (published 2026-12-25 via GitHub)

- **Fixed: sliced plates went missing until you restarted OrcaSlicer.** If OrcaSlicer (or the same project) stayed open for more than a day or two, the plugin said "No active temp G-code found" or didn't list your new slices, and only closing and reopening OrcaSlicer helped. The plugin only looked in today's and yesterday's folders, but OrcaSlicer keeps using the folder from the day it was opened. It now finds this window's slices however long it's been open (up to a month). Thanks @BoriSRT.
- **Fixed: buttons could stay greyed out.** If something went wrong while the plate was being prepared, the upload buttons stayed locked and Cancel did nothing. You now get the error and the buttons back.

## 1.10.0 (published 2026-12-22 via GitHub)

- **📋 Add to Workbench queue.** A new button that saves the plate to your Creality Cloud files and lines it up in Creality Cloud Workbench's queue for the chosen printer. Nothing goes to the printer: start it from Workbench when the bed is clear. Needs Workbench 1.8.0 or newer.
- CFS slot matching and the browser sign-in now use the same shared code as Workbench and the Model Browser, so all three pick slots the same way. Slots with nothing loaded are no longer picked.
- Asks for one more folder: `orca_plugins\creality_workbench_data`, where Workbench keeps its queue.

## 1.9.0 (not published separately, included in 1.10.0)

- **Em português.** The tab, its messages and the plugin's OrcaSlicer pop-ups are now in Portuguese (Brazil) as well as English. The plugin picks the language by itself from OrcaSlicer's or your computer's language. To choose it yourself, use the new language box next to your account name (Auto, English or Português). Technical names like CFS and G-code stay as they are. Thanks @lenonmoreschi, who offered to check the wording.
- Nothing else changes: uploads, prints and the log work exactly as in 1.8.5, and the log stays in English.

## 1.8.5 (published 2026-12-20 via GitHub)

- **Fixed: multi-colour (CFS) prints could pull filament from the wrong slot.** With pink in slot 1, red in slot 3 and slot 2 empty, the plugin showed the right slots, but at the colour change the printer went to slot 2 and stopped with "no filament". The plugin sent the slot you picked without saying which filament in the file it was for, so the printer used the slots in order. It now sends both, the same way Creality Print does. Thanks @lenonmoreschi.
- **The log shows the slot mapping.** The exact filament list sent with each print is now in OrcaSlicer's log, so a wrong slot can be traced. Your account details are left out.

## 1.8.4 (published 2026-12-20 via GitHub)

- **Fixed: the plugin said it couldn't confirm a print that had already started.** This happened on printers connected through CrealityBridge when the file name had spaces or symbols like brackets. CrealityBridge saves those as underscores, so the plugin didn't recognise its own file. Both spellings now match.

## 1.8.3 (published 2026-12-19 via GitHub)

- **Multi-colour (CFS) printers: the file goes to the printer first.** On printers with more than one CFS slot, Creality Print has the printer download and read the file, waits until it's ready, and only then sends the print. The plugin sent the print straight away. It now follows the same order, and you can cancel during the download.
- **Fixed: the same file could be refused one time and accepted the next.** Creality Cloud marks G-code it can't read slicer details from as "state 4". The plugin treated that as a rejection, but only if the cloud had already finished checking. These files print normally, so they're no longer refused.
- **Fixed: several uploads in a row failed.** Creality Cloud refuses files saved within seconds of each other ("Take a rest and try it later"). The plugin now waits and tries again for up to 2 minutes.
- **Fixed: giving up when Creality Cloud's file check stalls.** The check can sit unfinished for a long time. If the printer hasn't started, the plugin now waits up to 5 minutes for the check, then sends the print a second time anyway.
- **Safer against printing twice.** Only one upload runs at a time, and a print is never sent again if the printer is busy, can't be read, or has already finished the file. If Creality Cloud doesn't answer the print command, or its server has an error, the plugin now watches the printer instead of saying the send failed.
- **No more false "The printer has started".** A printer that was already busy with another job, or still showing an older finished print of the same file, no longer counts. If the plugin can't tell, it says so.
- **Your own printer names in file names.** Put `{printer_name}` in the file name template to use the name you gave the printer, like `Chris`. `{printer_model}` is still the printer you sliced for, and existing templates don't change.
- **The log works.** The plugin's messages now reach OrcaSlicer's `log/python_*.log`. Before, they never arrived. Your account details are left out.

## 1.8.2 (published 2026-12-18 via GitHub)

- 🔐 **One approval, and no more prompts per upload.** OrcaSlicer asks about everything the plugin needs once, when it loads: Creality Cloud's addresses and OrcaSlicer's sliced-plate folder with everything inside it. Before, the plugin deleted its previous upload copy before making a new one, and OrcaSlicer asks about every delete outside its own folder, every time. It now just overwrites the copy.
- 🔒 **Narrower file access.** The plugin used to ask for your whole temp folder and every plugin's data folder. It now asks only for OrcaSlicer's sliced-plate folder.

## 1.8.1 (published 2026-12-18 via GitHub)

- **Fixed: no way to cancel while it waits for the printer.** If the printer doesn't start after the print is sent, the plugin waits for Creality Cloud to finish checking the file, then sends the print once more. That wait can take up to 10 minutes, and the Cancel button was hidden the whole time. There is now a **Stop waiting** button. It stops the plugin waiting and sending the print again; a print that was already sent can't be called back from here, so check the printer's screen. Thanks @lenonmoreschi.
- **Clearer messages.** If that second wait timed out or Creality Cloud rejected the file, the plugin said "Nothing was sent to the printer", even though the print had already been sent once. It now says so.

## 1.8.0 (published 2026-12-13, Orca Cloud review: Low risk)

- **Orca pop-ups when a send finishes.** Upload & Print and Send to Printer now show an OrcaSlicer pop-up on the Prepare and Preview tabs, so you know how it went without going back to the plugin's tab. It starts with your printer's name, like "Chris: print started (Benchy.gcode)". You get a warning if the print was sent twice and the printer still hasn't started, or if the printer didn't confirm it got the file, and an error if the send failed. Save to Cloud doesn't show one. Older OrcaSlicer versions without pop-ups write the message to the log instead.

## 1.7.0 (published 2026-12-12, Orca Cloud review: Low risk)

- **Fixed: the plate picker could send the wrong plate.** Each plate is now listed once, from its newest slice. Before, an older copy of a plate (from an earlier slice or export) could show up and be picked by mistake.
- **Fixed: plate numbers were wrong when plates were sliced out of order.** Orca numbers its sliced files in the order you slice them, so slicing plate 10 first made it show as Plate 1. The plugin now listens for Orca's slice events and shows Orca's own plate numbers. Plates sliced before the tab was loaded show without a number (objects, time and weight still show) until they're sliced again.
- **The plate list updates by itself.** Plates you slice after opening the tab (like a 6th plate) appear within a few seconds, and the chosen plate stays chosen when you re-slice it. No Refresh needed.
- **See the plate before you send.** The plate's preview picture is shown next to the drop-down, and the picker shows even with one plate. Thanks @orca_c2c2b45f4c.
- **Upload & Print checks the printer actually started.** The print is still sent straight away, so most printers start within seconds. The plugin then watches the printer for up to 90 seconds. If it hasn't started (seen on a Creality Hi, which can drop a job sent before Creality Cloud finishes checking the file), the plugin waits for the check and sends the print once more. If it still doesn't start, it tells you, instead of saying success. Thanks @lenonmoreschi.

## 1.6.2 (published 2026-12-08, Orca Cloud review: Low risk)
- **Uploads no longer wait minutes before printing.** The plugin was waiting for Creality Cloud to finish its file check, which can sit for several minutes or time out, even on a small cube. Creality Print doesn't wait for it, and the file can be downloaded straight away, so the plugin now sends the print as soon as the file is saved, usually within a couple of seconds. Send to Printer is faster the same way. If Creality Cloud rejects a file, the plugin still stops and tells you.

## 1.6.1 (published 2026-12-06, Orca Cloud review: Low risk)
- **No more endless "checking the file".** If Creality Cloud rejects the uploaded file, the plugin now stops straight away and says so, with the check state and any reason Creality Cloud gives. Before, it kept the timer running for 10 minutes and nothing reached the printer (reported on a Creality Hi).
- The timer now shows the check state, for example "0:40 (state 1)", so you can tell us where it's stuck.
- Creality Cloud's full check reply is written to the OrcaSlicer log, so you can send it to us if something goes wrong.

## 1.6.0 (published 2026-12-04, Orca Cloud review: Low risk)
- **Light theme and contrast themes.** The tab now follows OrcaSlicer's light or dark theme, and switches straight away when you change it. Before, parts of it stayed dark in light mode. Windows contrast themes are supported too: your CFS filament colours still show, and the selected filament row and slots in use stay marked.
- The blue **Save to Cloud** and **Send to Printer** buttons are a deeper blue, so their white text is easier to read.

## 1.5.1 (published 2026-12-03, Orca Cloud review: Low risk)
- **Prints that cancelled on the printer.** Upload & Print now waits for Creality Cloud to finish checking the file before telling the printer to print it, the way Creality Print and Send to Printer already do. Before, a printer could ask for the file too early and drop the job without an error (reported on a Creality Hi). The check usually takes seconds but can take a few minutes when Creality Cloud is busy, so a timer shows how long it's been, and the plugin waits up to 10 minutes (Send to Printer too).
- **See your CFS colours before you pick.** The CFS box now shows what's loaded in each slot as colour swatches, with material and metres left. Click a filament row, then click a colour to use that slot. Slots in use are outlined.
- **Cancel button.** Shown while an upload is running. It stops before anything reaches the printer. If the file was already saved to your Creality Cloud files, it stays there. Once the print has been sent, it can't be called back from the plugin.
- The upload buttons are greyed out while an upload is running, so the same plate can't be sent twice by mistake.

## 1.5.0 (published 2026-11-30, Orca Cloud review: Low risk)
- **Send to Printer (don't print).** New button under Upload & Print, the same as the **Send** button in Creality Print. The file goes into the printer's own file list without starting, so it's safe while another print is running. Shows the printer's download progress. Works on Creality printers and on printers running CrealityBridge (needs the latest bridge). If the printer doesn't confirm, the file is still in your Cloud Files.
- **Timelapse tickbox.** Records a timelapse of the print, like the Timelapse option in Creality Print. Only sent to printers that report timelapse support; the plugin remembers your choice.
- **Not-enough-filament warning.** Like Creality Print: if a CFS spool read by RFID has less filament left than the print needs, the plugin warns you and says how much is left vs needed. It updates when you change a slot.
- **Print jobs now match Creality Print exactly.** The print command now carries the file's cloud address, the way Creality Print sends it. Before it was sent empty, which may be what caused "G-code download exception" (XD0114) on K-series printers.

## 1.4.2 (published 2026-11-29, Orca Cloud review: Low risk)
- **Calibrate before printing.** New tickbox above Upload & Print, the same as the calibrate option on the Creality Cloud website. Creality printers run their own pre-print checks (levelling and more). CrealityBridge printers run the bridge's `self_test_gcode` (needs the latest bridge). The plugin remembers your choice.
- **Printers with the same name.** Auto-Fetch kept only one of several printers sharing a name (e.g. "Raspberrypi"). They are now listed with their model, like "Raspberrypi (K2 Pro)".

## 1.4.1 (published 2026-11-29)
- **New name: Cloud Uploader for Creality.** Same plugin, same settings. Unofficial, not affiliated with Creality.
- **Right plate after "Slice all".** Plates are now labelled "Plate 1, 2, 3…" and listed in plate order, with Plate 1 picked by default. Before, the last plate sliced was picked, and plates holding the same model looked identical.
- **Several Orca windows open.** Each window now lists only its own sliced plates. Before, the plates of whichever window sliced last showed up in every window.
- **"Upload Only" is now "Save to Cloud"** and sits next to Sign Out, since it saves to your account, not a printer. Print it later from Cloud Files.
- **New look.** Three numbered steps (Sign in → Printer → Plate & send), a bigger Upload & Print button, and the file name template folded away at the bottom.
- **Tidier window.** After you sign in, the sign-in boxes are hidden (Sign Out brings them back). The printer name and Device ID boxes are folded under "Add or remove a printer by hand", since Auto-Fetch fills them in.
- **Missing preview warning.** If the G-code has no preview picture (the printer screen would show a blank icon), the plugin says how to turn on G-code thumbnails in Orca.

## 1.4.0 (published 2026-11-25, Orca Cloud review: Low risk)
- **CFS colour mapping.** For multi-colour printers (K2 series, Creality Hi, SPARKX i7) the plugin reads what's loaded in the CFS and matches each filament of the plate to a slot (same material first, then closest colour). Change any slot by hand. The job is sent exactly like Creality Print sends it, so multi-colour prints sync.
- **Pick the plate to upload.** A drop-down lists every sliced plate with its objects, print time and weight. Before, the most recently sliced plate was always sent.
- **Upload Only** and **Upload & Print** buttons. Upload Only puts the file in your cloud library without touching the printer, so it's safe while a print is running.
- Files are stored on Creality Cloud the same way Creality Print stores them, with a proper download file name. This may fix "G-code download exception" (XD0114) on K-series printers.
- The upload name uses the first object on the chosen plate.

## 1.3.0 (published 2026-11-23, Orca Cloud review: Low risk)
- New **Sign in with Google, Apple, Facebook, X or email** button. It opens Creality's own login page in your web browser, and after you sign in there the plugin is signed in automatically. No token copying.
- Works for accounts that were made with Google or Apple and have no Creality password.
- If the browser doesn't open, the page shows the link to copy. The email & password boxes and the UID/token override still work as before.
- The plugin briefly listens on this PC only (127.0.0.1, port 18765 or nearby) to receive the sign-in, then stops. OrcaSlicer may ask you to allow "Network sockets" for 127.0.0.1.

## 1.2.3 (published 2026-11-22, Orca Cloud review: Low risk)
- File names keep their accents and special letters (é, ñ, ü, 日本語 …) and spaces. Before, every character outside A–Z, 0–9 was replaced with `_`, so "impresión" became "impresi_n".
- Only characters no file system allows (`< > : " / \ | ? *`) are still replaced.
- The download file name sent to Creality Cloud is now encoded correctly for non-English names.

## 1.2.2 (published 2026-11-20, Orca Cloud review: Low risk)
- Privacy fix: the Creality UID input showed a real account ID as its example. It now shows `1234567890`.
- New logo and tab icon, matching the rest of the 3D Royal Lab plugins.
- Clearer one-line description in OrcaSlicer's Plugins window.
- Rewritten Orca Cloud description.

## 1.2.1 (published)
- Current public release.

## 1.2.0
- Previous public release.
