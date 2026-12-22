> **Every Creality Cloud printer you own, in one OrcaSlicer tab.**
> Live status, CFS colours, files on each printer and print history, plus controls, your own macro buttons and sending prints to one or many printers.
>
> *Unofficial, not affiliated with Creality.*

---

## ✨ Features

* **All your printers at a glance:** each card shows its state (Printing, Paused, Idle, Error, Offline), nozzle, bed and chamber temps, progress, layer and time left. Finish time and a 📹 mark when a camera is set up. It refreshes every 3 seconds while printing (faster right after you press a control) and shows the printers you saw last time the moment you open the tab.
* **🔔 Optional Orca pop-ups when a printer needs you:** turn on 🔔 Alerts above the cards and OrcaSlicer shows a pop-up like "Chris: print finished (Benchy.gcode)" when a print finishes, pauses or a printer reports an error, even when you're on the Prepare tab. Its Show printer link opens that printer. Off until you turn it on.
* **📋 Print queue:** line up prints for each printer. When one finishes, press "✓ Bed is clear: start next" on the card. Nothing starts by itself, and the queue survives an OrcaSlicer restart.
* **Filters for big print farms:** All, Printing, Ready, Problem and Offline, with a count on each.
* **🎮 Control mode:** puts controls on every online printer's card:
  * Pause / Resume.
  * Cancel (it asks first).
  * Light on/off.
  * Home All / XY / Z.
  * A jog pad for X, Y and Z (1, 10 or 50 mm).

  Moving and homing are switched off while a print is running.
* **Printer details:** click a printer: camera and status on the left, tabs for controls, temps, files, macros and network on the right, and a bar with temps, progress, Pause and Cancel always on top. Full status, the same controls, nozzle and bed temps with one-click presets, part, case and side fan sliders, print speed, flow, chamber heater (if your printer has one), ❄ Cool down, every CFS slot (material, colour, % left, humidity) and the files stored on the printer.
* **Skip an object mid-print:** the details list the objects in the running print; skip one that failed and the rest carry on.
* **📹 Camera, Klipper messages and bed mesh (optional):** type a printer's address on your home network and its card shows a small live camera, while the details window shows the camera full size, Klipper's messages and your bed mesh profiles as a colour grid. K1, K1C and K1 Max cameras work too. Scroll to zoom, drag to move, and 📸 Snapshot saves a picture. This goes straight to the printer, not through the cloud.
* **🗔 Printers panel:** a small printers list with one camera, docked beside the slicer or in its own window, so you can watch while you slice.
* **Print what's already on a printer:** every file stored on the printer has a ▶ Print button (it asks first).
* **📤 Send a sliced plate to one or many printers:** pick a plate you sliced in OrcaSlicer, tick one or several printers and press Print, or add it to each one's queue. It's uploaded to Creality Cloud once and started on every printer you ticked. Printers with a CFS get slots picked automatically (same material, closest colour). Printers that don't match the model or nozzle size the plate was sliced for are flagged before you send. Save a preset set for each printer model and switch OrcaSlicer to it in one click.
* **Macros & G-code:**
  * Save your own buttons (`CLEAN_NOZZLE`, `G28`, anything) for one printer or for all of them.
  * Send any G-code from the details window.
  * During a print, macros and G-code ask before sending.
* **Print history:** what you printed, on which printer, when, how long it took and whether it finished. Filter by printer and result. **↻ Print again** starts the same cloud file again, on the same printer or another.
* **📊 Stats:** prints, success rate and hours for the last 7, 30 and 90 days, per printer, plus your most-printed files.
* **🧵 Filament and cost:** grams, metres and cost per printer and per month, priced from your OrcaSlicer filament presets or your own prices.
* **🎞 Time-lapses:** watch and save the time-lapses from Klipper printers on your network.
* **Your account:** sign in through your browser with Google, Apple, Facebook, X or email, or with your email and password.

Commands go through Creality Cloud, the same way Creality's own app sends them. Works with Creality cloud printers and with Klipper printers connected through CrealityBridge.
* **Em português:** in English or Portuguese (Brazil), picked from OrcaSlicer's or your computer's language, or chosen in the language box.

## 🚀 Getting Started

1. Subscribe to the plugin, then in OrcaSlicer open **Plugins**, click **Refresh** and tick **Activate**.
2. Open the new **Creality Cloud Workbench** tab at the top of OrcaSlicer.
3. Click **Sign In** and use the same Creality Cloud account as the Creality app.
4. Turn on **🎮 Control** to drive your printers, or click any printer for the details.

![Every printer in one tab](https://raw.githubusercontent.com/itsJaCaL/orca-plugins/main/Workbench%20for%20Creality%20Cloud/branding/howto-1-printers.png)

![Send one plate to many printers](https://raw.githubusercontent.com/itsJaCaL/orca-plugins/main/Workbench%20for%20Creality%20Cloud/branding/howto-2-send-to-many.png)

## 🔐 What it asks for

One approval when OrcaSlicer loads the plugin, then no prompt per plate:

* **Read OrcaSlicer's sliced-plate folder**: to send a sliced plate to your printers. Nothing else on your PC.
* **Creality Cloud's web addresses**: to show your printers and send the controls you click.
* **Your printer's address on your home network (only if you type one)**: for the camera, Klipper messages and bed mesh. OrcaSlicer asks once.
* **A local-only address (127.0.0.1)**: for the browser sign-in. Only this PC can reach it.
* **Its own storage folder, and a `creality_workbench_data` folder next to the plugins**: to remember your printers and camera addresses, and to keep your queue when you reinstall.
* **Your Pictures\Workbench snapshots folder**: only for 📸 snapshots you save.
* **Background threads**: so the printer cards refresh without freezing OrcaSlicer.

---

## 🧩 More from 3D Royal Lab

| Plugin | What it does |
| :--- | :--- |
| **[Cloud Uploader for Creality](https://cloud.orcaslicer.com/app/plugins/shared-plugins/56485060-8704-482c-bc19-b7a6ab3368df)** | Send sliced G-code to Creality Cloud and start the print, with CFS colour mapping and calibrate before printing. |
| **[Model Browser for Creality Cloud](https://cloud.orcaslicer.com/app/plugins/shared-plugins/58125aac-0db4-4f11-891a-692891cb2708)** | Search Creality Cloud and put models on your plate in one click. |
| **[Profile Bridge for Creality Print](https://cloud.orcaslicer.com/app/plugins/shared-plugins/52f6c3bb-a15e-40a9-9d78-bc07eaa9778f)** | Bring your Creality Print profiles into OrcaSlicer. |
| **[Local Model Library](https://cloud.orcaslicer.com/app/plugins/shared-plugins/547349b5-7598-40ba-80dc-bc7ed65e0aad)** | Every 3D model on your PC, grouped by folder, one click from the plate. |
| **[Dynamic Flow Temp](https://cloud.orcaslicer.com/app/plugins/shared-plugins/5e8d3425-234e-488e-8a09-c62d048597db)** | Nozzle temperature that follows your volumetric flow. |
| **[MagForge](https://cloud.orcaslicer.com/app/plugins/shared-plugins/55759785-848b-4abe-8942-3d4d456f3f01)** | Find magnet holes, match magnets to your printer and add the pauses to seal them in. |
| **[Orca Mega Debugger](https://cloud.orcaslicer.com/app/plugins/shared-plugins/58199527-b821-47ba-abe8-401b34c98155)** | Developer toolkit: explore the orca API, events, slicing steps and Orca's log. |
| **[Listing Exporter](https://cloud.orcaslicer.com/app/plugins/shared-plugins/56775fdc-ead0-45b8-84ab-c7bf9d11f8e8)** | Write your model listing from the sliced plate, post it to Thingiverse and fill the forms on the other sites. |
| **[CrealityBridge](https://github.com/itsJaCaL/crealitybridge)** | Open-source bridge that connects any Klipper printer to Creality Cloud: app control, live video, Happy Hare gates as CFS slots and calibrate before printing. |

☕ **Saved you some time?** These plugins are free. If you'd like to say thanks, you can **[buy me a spool on Ko-fi](https://ko-fi.com/itsjacal)**. It helps me test on real printers. ❤️

💬 **Need help or have an idea?** Join **[Creality Helpful Tips and Tricks](https://discord.gg/ydeFctQzee)** on Discord.
