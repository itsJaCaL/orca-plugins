# Changelog: Creality Cloud Workbench

Versions: `X.0.0` public release · `x.Y.0` feature · `x.x.Z` fix · `0.x.x` internal testing.
Paste the top entry into the Orca Cloud **Changelog** box when you publish.

## 1.8.1 (published 2026-12-25 via GitHub)

- **Fixed: sliced plates went missing until you restarted OrcaSlicer.** If OrcaSlicer (or the same project) stayed open for more than a day or two, 📤 Send to printers couldn't find your new slices, and only closing and reopening OrcaSlicer helped. The plugin only looked in today's and yesterday's folders, but OrcaSlicer keeps using the folder from the day it was opened. It now finds this window's slices however long it's been open (up to a month).

## 1.8.0 (published 2026-12-22 via GitHub)

K1 cameras, a printers panel beside the slicer, camera zoom and snapshots, and preset sets.

- **📹 K1, K1C and K1 Max cameras.** These cameras only send WebRTC video, so earlier versions couldn't show them. Type the printer's address in Network & mesh and its camera now plays in the printer window and on its card. The camera serves one viewer at a time: if Creality Print or the app is watching it, Workbench tries again every few seconds and says so after 15 seconds.
- **🗔 Printers panel.** A small list of your printers with progress, time left, temps, queue count and one camera, docked on the right of OrcaSlicer's window or in its own window, so you can watch while you slice. Click a printer to pick it, click again to open it in Workbench. It can open by itself when OrcaSlicer starts. If OrcaSlicer ever closes while opening it, it won't try again by itself.
- **Pop-ups with a "Show printer" link.** With 🔔 Alerts on, the finished/failed/paused pop-ups now have a Show printer link that opens that printer. A paused print gets an orange pop-up. Older OrcaSlicer versions show the plain pop-up as before.
- **Camera zoom, pan and 📸 Snapshot.** In the printer window, scroll to zoom, drag to move, double-click to go back. Each printer remembers its zoom. 📸 Snapshot saves the picture in Pictures\Workbench snapshots.
- **Preset sets in 📤 Send to printers.** Save OrcaSlicer's printer, process and filament presets for each printer model, then switch to them in one click with Use in Orca. Workbench also warns when a plate was sliced for a different nozzle size than the printer has. The nozzle size comes from Klipper, or from the preset set.
- **Pictures of the files on Klipper printers.** In 📁 Files, printers on your network show each file's picture. These come from Moonraker or from CrealityBridge's picture server.
- **Your queue and print log survive a reinstall.** They now live in `orca_plugins\creality_workbench_data` next to the plugins, instead of inside the plugin's own folder. They're moved there the first time 1.8.0 starts. Creality Cloud Uploader can add prints to the same queue.
- Every new text has Portuguese too.

## 1.7.0 (not published separately, included in 1.8.0)

- **Em português.** The tab, its messages and the plugin's OrcaSlicer pop-ups are now in Portuguese (Brazil) as well as English. The plugin picks the language by itself from OrcaSlicer's or your computer's language. To choose it yourself, use the new language box in the top bar (Auto, English or Português). Technical names like G-code stay as they are. Thanks @lenonmoreschi for asking.
- Printer names, file names and G-code stay as they are.
- Nothing else changes: printing, the queue, controls and stats work exactly as in 1.6.0, and the log stays in English.

## 1.6.0 (not published separately, included in 1.8.0)

A print queue, filament costs, time-lapses and Print again.

- **📋 Print queue for each printer.** Line up prints from the printer's own files (＋ Queue in 📁 Files), from your history (＋ Queue) or from 📤 Send to printers ("Add to each printer's queue"). Nothing starts by itself: when a print is done, the card shows "✓ Bed is clear: start next" and asks once more before it starts. Move prints up and down or remove them in the printer window's new 📋 Queue tab. The queue is saved, so it's still there after OrcaSlicer restarts. Printers with a CFS get their slots picked when the print starts, the same way Send does.
- **↻ Print again from 🕘 History.** Uses the same file from your Creality Cloud files. Pick the printer (the one it printed on is picked for you), then start it or add it to that printer's queue. Prints that came from the printer's own files don't have a cloud file, so they say "from printer" instead.
- **🧵 Filament used and what it cost, in 📊 Stats.** Grams, metres and cost for 7, 30 and 90 days, per printer and per month, plus the newest prints. Klipper printers you've set up on your network give the filament really used (cancelled prints too). Prints sent from Workbench use the slicer's figure. Prices come from your OrcaSlicer filament presets, and you can type your own price per filament or per material ("Any PLA") and your currency sign.
- **🎞 Time-lapses tab in the printer window.** Lists the printer's time-lapses with a picture, plays them in Workbench and ⬇ Save opens them in your web browser. Works with moonraker-timelapse on Klipper printers you've set up on your network. Creality Cloud's own time-lapse list is tried too, but that hasn't been checked on a real printer yet.
- **🔔 Alerts are now off unless you turn them on.** The new Alerts button above the cards switches the OrcaSlicer pop-ups for finished, failed and paused prints (a JKS prompt or a filament runout pauses too). With alerts on and a print queued, the "finished" pop-up says what's next. With alerts off, Workbench no longer checks the printers in the background.
- **Sending to several printers is easier to find.** The tab is now "📤 Send to printers", there's a "📤 Send to several" button above the cards, and step 2 says you can tick one or several.

## 1.5.0 (not published separately, included in 1.8.0)

A camera on the dashboard and a tidier printer window.

- **Small live camera on each printer card** (printers with a camera address on your network). A new picture every 1.5 seconds. It pauses when the Printers tab isn't on screen or a printer window is open, and says "Camera offline" when it can't reach the camera. Click it to open the printer. Turn them off with the 📹 Cameras button above the cards.
- **New printer window layout.** On a wide window, the camera and status sit on the left and stay put while you scroll. Everything else is in tabs on the right: Controls, Temps/fans/speed, Files, Macros & G-code, and Network & mesh. On a narrow window it stacks.
- **A bar under the printer's name** always shows nozzle, bed and chamber temps, progress, time left and finish time, with Pause and Cancel, whichever tab you're on.
- **The camera fits its picture.** A camera turned 90° or 270° now gets a tall box instead of a small picture with big black bars either side. ⛶ Bigger makes the camera side wider.
- **More than 60 files:** "Show 60 more" carries on reading older files from where it stopped (up to 2000). There's a "Find a file" box when the list is long.
- **Clearer stats:** the per-printer table now shows failed and cancelled prints too. Prints Creality Cloud never got the end of count as "No result" instead of looking like failures, and a "Printing" record older than 4 days counts as "No result" too. Prints saved without a printer name show as "Raspberry Pi (CrealityBridge)", with a note explaining it. The History tab can filter on "No result".

## 1.4.0 (not published separately, included in 1.8.0)

More to see, more to control, and it feels quicker.

- **Faster.** Cards refresh every 1.5 seconds for a few seconds after you press a control, every 3 seconds while printing, 7 seconds when idle and 20 seconds when everything is offline. The printer list is fetched once every 90 seconds instead of on every refresh. When you open the tab, the printers you saw last time show straight away ("Last known… updating") while the live status loads.
- **More on each card:** finish time (like "done 14:35"), chamber target, and a 📹 mark when a camera is set up.
- **More in the printer details:** target temperatures (now also on printers connected through CrealityBridge), flow, part/case/side fan speeds, light state, when the print started and filament used.
- **New controls:** flow rate (50–150%), case and side fans, chamber heater (on printers that have one), and ❄ Cool down (nozzle and bed off). Light buttons show whether the light is on.
- **Skip an object mid-print:** while printing, the details window lists the objects in the print. Press Skip on one (it asks first) and the printer stops printing just that object.
- **All the files on a printer:** "⟳ Ask the printer" reads every page of the printer's file list, not just the first 5.
- **📊 Stats tab:** prints, success rate, failed and cancelled, and hours for the last 7, 30 and 90 days, per printer, plus your most-printed files.
- **History filters:** by printer, by result, and how many to show.
- **Camera and Klipper extras on your own network (optional):** in a printer's details, type its address on your home network (like `192.168.1.50`, or a camera link). Workbench finds Moonraker and the webcam, then shows a live camera picture in the details window, Klipper messages, your bed mesh profiles as a coloured grid, and lifetime totals. Only addresses on your own network are accepted, and OrcaSlicer asks you once before Workbench talks to it. Nothing goes through Creality Cloud.
- **📹 Creality Cloud ↗** opens Creality Cloud's own web workbench in your browser, for the camera on stock Creality printers.

## 1.3.4 (published 2026-12-20 via GitHub)

- **Fixed: multi-colour (CFS) prints from the 📤 Send tab could pull filament from the wrong slot.** If a colour wasn't in the slot matching its place in the file, the printer ignored the match and used the slots in order, even an empty one. Workbench now tells the printer which filament in the file each slot is for, the same way Creality Print does. Thanks @lenonmoreschi.
- **The log shows the slot mapping.** The exact filament list sent to each printer is now in OrcaSlicer's log. Your account details are left out.

## 1.3.3 (published 2026-12-20 via GitHub)

- **Fixed: the 📤 Send tab couldn't confirm some prints that had already started.** This happened on printers connected through CrealityBridge when the file name had spaces or symbols like brackets. CrealityBridge saves those as underscores, so Workbench didn't recognise its own file. Both spellings now match.

## 1.3.2 (published 2026-12-19 via GitHub)

Fixes for the 📤 Send tab:

- **Fixed: some files were refused even though they print fine.** Creality Cloud marks G-code it can't read slicer details from as "state 4". Workbench treated that as a rejection.
- **Fixed: giving up when Creality Cloud's file check stalls.** The check can sit unfinished for a long time. Workbench now sends the print as soon as the file can be downloaded, like Creality Print does.
- **Fixed: several uploads in a row failed.** Creality Cloud refuses files saved within seconds of each other ("Take a rest and try it later"). Workbench now waits and tries again for up to 2 minutes.
- **Multi-colour (CFS) printers: the file goes to the printer first.** On printers with more than one CFS slot, Creality Print has the printer download and read the file before it sends the print. Workbench now does the same, on all ticked printers at once.
- **"Print started" now means it started.** Workbench used to say so as soon as Creality Cloud took the print. It now watches the printers for up to 90 seconds and names any it couldn't confirm. An older finished print of the same file doesn't count.
- **Safer against printing twice.** Only one send runs at a time, each printer gets the print once, and a printer that got busy while you waited is skipped. If Creality Cloud doesn't answer, Workbench tells you to check the printer instead of saying it failed.
- **Better file names.** Files now get the same name as in Cloud Uploader, like `Cube_29m30s_0.19mm_PLA_Creality_Ender-5_Plus.gcode` instead of just `Cube.gcode`. With one printer ticked, the name ends with your own name for it, like `Chris`. With several, it's the printer you sliced for. You can still change the name before you send.
- **Cancel works until the last printer.** It also tells you which printers already have the print.
- **The log works.** Workbench's messages now reach OrcaSlicer's `log/python_*.log`. Before, they never arrived. Your account details are left out.
- The version number now shows next to the plugin's name.

## 1.3.1 (published 2026-12-18 via GitHub)

- 🔐 **No extra prompts when you send a sliced plate.** OrcaSlicer's sliced-plate folder is now asked for together with everything inside it, in the one approval when the plugin loads.

## 1.3.0 (published 2026-12-13, Orca Cloud review: Low risk)

- 🔔 **Orca pop-ups when a printer changes state.** When a print finishes, pauses or a printer reports an error, OrcaSlicer shows a pop-up starting with the printer's name, like "Chris: print finished (Benchy.gcode)", so you see it on the Prepare tab too. You get one pop-up per change, and none for what printers were already doing when Orca started. While the Workbench tab is refreshing, it uses those results (no extra requests). Otherwise it checks Creality Cloud once a minute, only while you're signed in. Older OrcaSlicer versions without pop-ups write the message to the log instead.

## 1.2.1 (published 2026-12-06, Orca Cloud review: Low risk)

- 🛑 If Creality Cloud rejects the uploaded file, Workbench stops straight away and says why, instead of waiting 10 minutes. The wait now shows the check state, and Creality Cloud's full reply goes to the OrcaSlicer log.

## 1.2.0 (published 2026-12-04, Orca Cloud review: Low risk)

- 🌗 Follows OrcaSlicer's light or dark theme, and switches live when you change it in Orca.
- ♿ Works with Windows contrast themes: selected items, buttons and focus stay visible.
- 🎨 Buttons use a deeper purple so their text is easier to read.

## 1.1.0 (published 2026-12-03, Orca Cloud review: Low risk)
- **Print a file that's already on the printer:** every file in the details window has a ▶ Print button (it asks "Start print?" first). Only when the printer is online and not printing. Sends `opGcodeFile` with the file's path, like Creality's app.
- **New 📤 Send tab:** pick a plate you sliced in OrcaSlicer, tick one or more printers and press Print. The file is uploaded to Creality Cloud once, checked by the cloud, then started on every ticked printer (`addSingleTask`, the same as Cloud Uploader).
  - Only online, ready printers can be ticked. If the plate's printer model doesn't match the printer (custom printer presets often have their own model name, like "cre e3s1p"), the row shows a warning and you can still tick it. "Tick every ready match" only picks matching models.
  - Printers with a CFS get slots picked automatically (same material, closest colour), and the result shows which slot each filament uses.
  - Up to 20 printers at a time. Cancel stops it before any printer starts.
  - It sends the G-code as Orca sliced it. Post-processing plugins aren't run: use Cloud Uploader for that.
- **Renamed to Creality Cloud Workbench.** An **Unofficial** tag sits next to the name in the tab, and the description still says it isn't made by or affiliated with Creality. Orca keeps settings under the tab name, so sign in once more after updating; the Control setting and saved macros start fresh.
- New permissions: read Orca's own sliced-plate folder (`orcaslicer_model` in temp), and Creality Cloud's file storage hosts for the upload.

## 1.0.0 (published 2026-12-03, first public release)
- **Every Creality Cloud printer in one tab:** live status, temps, progress, layer and time left, refreshed every 5 seconds. Filter by All, Printing, Ready, Problem or Offline.
- **🎮 Control:** pause/resume, cancel, light, home and a jog pad on every online printer's card.
- **Printer details:** status readouts, controls, nozzle and bed presets, part fan slider, print speed, CFS slots and the files on the printer.
- **Macros and G-code:** save your own buttons for one printer or all of them, or type any G-code.
- **Print history**, and sign-in with Google, Apple, Facebook, X or email.
- Unofficial, not affiliated with Creality.

## 0.3.0 (internal testing, not published)
- **Saved macros.** Add a button name and some G-code or a macro name (e.g. `CLEAN_NOZZLE`) for one printer or for all printers. They show as buttons on each card in Control and in the details window. Delete them in the details window.
- **G-code box** in the details window: send any G-code or macro, one command per line. Recent commands show as buttons to send again. Creality Cloud only confirms that the printer received the command; nothing comes back from the printer.
- While a printer is printing or paused, macros and G-code ask "…during print?" first.
- Control only adds controls to online printers. The All, Ready and Offline filters still show every printer they match.
- Fixed: browser sign-in failed with "module 'http' has no attribute 'server'" (two imports were missing).
- **Tidier layout.** Printer cards are all the same size, with controls lined up at the bottom. In the details window, nozzle, bed, chamber and speed are small readouts above the status, build volume is gone, and Temperature, fan and speed is a neat table with presets (200–260° nozzle, 50–80° bed, fan slider, 50–150% speed).
- Fixed: the whole tab stopped responding in OrcaSlicer because the page used the browser's local storage, which Orca's page can refuse. Control mode is now remembered in the plugin's own settings.

## 0.2.0 (internal testing, not published)
- **Printer controls.** A new **🎮 Control** button next to the filters puts controls on every online printer's card. The plugin remembers the setting.
  - Pause / Resume, and Cancel (asks "Really cancel?" first).
  - Light on/off.
  - Home All / XY / Z.
  - Jog X, Y and Z by 1, 10 or 50 mm.
- Moving and homing are turned off while a print is running or paused.
- **Details window** (click a printer) has the same controls, plus nozzle and bed target with Set and Off, part fan %, and print speed %.
- Commands use the same Creality Cloud calls as Creality's own Workbench: `pause`, `stop`, `led`, `nozzleTemp`, `bedTemp`, `modelFanPct`, `setFeedratePct`, and `gcodeCmd` for home (G28) and moves (relative G1). The page can only ask for named commands. The plugin builds the G-code and checks every value (temps up to 350/130°C, set step sizes), so no raw G-code comes from the page.

## 0.1.0 (internal testing, not published)
- First build. **Read-only**: it never sends a command to a printer.
- **Printers:** every printer on your Creality Cloud account in one tab, refreshed every 5 seconds while the tab is open. Shows online/offline, Idle, Printing, Paused, Complete, Error and Cancelled, nozzle, bed and chamber temps, progress, layer and time left. Filter by All, Printing, Ready, Problem or Offline.
- **CFS:** a colour swatch for every slot on the card. The details window shows each box's slots with material, name and % left, plus humidity.
- **Files on the printer:** count on the card. The details window lists name, size and date.
- **History:** past prints with thumbnail, printer, start time, duration and result, 20 at a time.
- Sign in with Google, Apple, Facebook, X or email (browser), or with email and password. Same sign-in code as the Model Browser.

Built from the 2026-12-03 capture. See CAPTURE.md.
