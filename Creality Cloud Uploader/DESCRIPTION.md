> **Slice in OrcaSlicer, print on Creality Cloud.**
> Upload your finished G-code and start the print on your Creality printer, without leaving the slicer.
>
> *Unofficial, not affiliated with Creality.*

---

## ✨ Features

* **One click to print:** upload the G-code and start printing on the printer you pick. The plugin waits until the printer says it has started (and sends again if it doesn't). Or use **Save to Cloud** to keep it in your cloud files while the printer's busy.
* **Send to Printer (don't print):** put the file in the printer's own file list without starting it, like the **Send** button in Creality Print. It's safe while another print is running, and shows the download progress.
* **📋 Add to Workbench queue:** line the plate up in Creality Cloud Workbench's print queue for that printer, to start when the bed is clear.
* **Orca pop-ups:** when a print starts, a file is sent or something goes wrong, OrcaSlicer shows a pop-up with your printer's name, so you don't have to sit on the plugin's tab.
* **Cancel:** sent the wrong plate? Press **Cancel** while it uploads and it stops before anything reaches the printer. After the print is sent the button becomes **Stop waiting**, which stops the plugin waiting for the printer to start and sending the print again.
* **CFS colour mapping:** on multi-colour printers (K2 series, Creality Hi, SPARKX i7) each filament is matched to a CFS slot by material and colour. You see what's loaded as colour swatches, and you can click one to change any slot.
* **Not-enough-filament warning:** if a CFS spool read by RFID has less left than the print needs, it tells you how much is left and how much you need before you send.
* **Calibrate before printing:** tick it and the printer runs its pre-print checks and levelling first, like the calibrate option on the Creality Cloud website.
* **Timelapse:** tick it to record a timelapse of the print, on printers that support it.
* **Choose the plate:** pick which sliced plate to upload, with its preview picture beside it so you can check before you send. Each plate is listed once, from its latest slice, and the list updates by itself when you slice.
* **Finds your printers:** after you sign in, your bound Creality Cloud printers fill the printer list automatically.
* **Works with your other plugins:** it uploads the *final* G-code, after every post-processing plugin has finished.
* **Smart file names:** build names from slicer data with tags like `{input_filename_base}_{print_time}_{layer_height}mm.gcode`. Add `{printer_name}` for your own name for the printer.
* **Slicer details:** print time, layer height, filament, infill and temperatures are read from the G-code automatically.
* **Safe when offline:** if a printer is offline or busy, the file is still saved to your Creality Cloud library.
* **Light, dark and contrast themes:** the tab follows OrcaSlicer's light or dark theme, and Windows contrast themes too.
* **Em português:** in English or Portuguese (Brazil), picked from OrcaSlicer's or your computer's language, or chosen in the language box next to your account name.

## 🚀 Getting Started

1. Subscribe to the plugin, then in OrcaSlicer open **Plugins**, click **Refresh** and tick **Activate**.
2. Open the **Cloud Uploader for Creality** tab and click **Sign in with Google, Apple, Facebook, X or email**. Creality's login page opens in your browser; sign in there and come back. (You can also type your email and password in the plugin.)
3. Click **Auto-Fetch Cloud Printers** (or add a printer under **Add or remove a printer by hand**).
4. Slice, pick the plate (and the CFS slots, if they're shown), choose a naming template and click **Upload & Print**, or **Send to Printer (don't print)** to start it later from the printer.

![First time: sign in and add your printers](https://raw.githubusercontent.com/itsJaCaL/orca-plugins/main/Creality%20Cloud%20Uploader/branding/howto-1-sign-in.png)

![Pick the plate, printer and CFS slots, then print](https://raw.githubusercontent.com/itsJaCaL/orca-plugins/main/Creality%20Cloud%20Uploader/branding/howto-2-upload-and-print.png)

## 🔐 What it asks for

One approval when OrcaSlicer loads the plugin, then no more prompts while you upload:

* **OrcaSlicer's sliced-plate folder** (read and write): to read the sliced G-code and save the copy that's uploaded. Nothing else on your PC.
* **Creality Cloud's web addresses**: to sign in, upload and start the print.
* **A local-only address (127.0.0.1)**: for the browser sign-in. Only this PC can reach it.
* **The `creality_workbench_data` folder next to the plugins**: only for 📋 Add to Workbench queue.
* **Background threads**: so OrcaSlicer stays responsive while it uploads.

---

## 🧩 More from 3D Royal Lab

| Plugin | What it does |
| :--- | :--- |
| **[Model Browser for Creality Cloud](https://cloud.orcaslicer.com/app/plugins/shared-plugins/58125aac-0db4-4f11-891a-692891cb2708)** | Search Creality Cloud and put models on your plate in one click. |
| **[Profile Bridge for Creality Print](https://cloud.orcaslicer.com/app/plugins/shared-plugins/52f6c3bb-a15e-40a9-9d78-bc07eaa9778f)** | Bring your Creality Print profiles into OrcaSlicer. |
| **[Local Model Library](https://cloud.orcaslicer.com/app/plugins/shared-plugins/547349b5-7598-40ba-80dc-bc7ed65e0aad)** | Every 3D model on your PC, grouped by folder, one click from the plate. |
| **[Dynamic Flow Temp](https://cloud.orcaslicer.com/app/plugins/shared-plugins/5e8d3425-234e-488e-8a09-c62d048597db)** | Nozzle temperature that follows your volumetric flow. |
| **[MagForge](https://cloud.orcaslicer.com/app/plugins/shared-plugins/55759785-848b-4abe-8942-3d4d456f3f01)** | Find magnet holes, match magnets to your printer and add the pauses to seal them in. |
| **[Orca Mega Debugger](https://cloud.orcaslicer.com/app/plugins/shared-plugins/58199527-b821-47ba-abe8-401b34c98155)** | Developer toolkit: explore the orca API, events, slicing steps and Orca's log. |
| **[Listing Exporter](https://cloud.orcaslicer.com/app/plugins/shared-plugins/56775fdc-ead0-45b8-84ab-c7bf9d11f8e8)** | Write your model listing from the sliced plate, post it to Thingiverse and fill the forms on the other sites. |
| **[Creality Cloud Workbench](https://cloud.orcaslicer.com/app/plugins/shared-plugins/5f958c86-6a2e-4998-b31f-57b3d1ced411)** | Every Creality Cloud printer in one tab: live status, controls, macros, CFS, printer files and history. |
| **[CrealityBridge](https://github.com/itsJaCaL/crealitybridge)** | Open-source bridge that connects any Klipper printer to Creality Cloud: app control, live video, Happy Hare gates as CFS slots and calibrate before printing. |

☕ **Saved you some time?** These plugins are free. If you'd like to say thanks, you can **[buy me a spool on Ko-fi](https://ko-fi.com/itsjacal)**. It helps me test on real printers. ❤️

💬 **Need help or have an idea?** Join **[Creality Helpful Tips and Tricks](https://discord.gg/ydeFctQzee)** on Discord.
