> **Move your Creality Print profiles into OrcaSlicer, no copy-pasting.**
> It finds your machine, filament and process profiles, translates them and imports them as normal OrcaSlicer presets, and you check every setting first.
>
> *Unofficial, not affiliated with Creality.*

---

## ✨ Features

* **Finds your profiles:** scans Creality Print's folders (`7.0`, `7.3` and others) and picks up your user profiles automatically.
* **Smart mapping:** converts Creality-only settings (flush volumes, auxiliary fan, infill patterns and more) into their OrcaSlicer equivalents.
* **Inheritance sorted out:** pulls in values from the parent base profiles, so nothing goes missing.
* **Edit safely:** change anything across the Machine, Filament and Process tabs. Nothing is written until you click **Save & Import**.
* **See where each value came from:** 🟢 **Creality green** = from your Creality profile, 🔵 **Orca aqua** = mapped or inherited.
* **Migration report:** lists every setting that was converted, kept or skipped.
* **Em português:** in English or Portuguese (Brazil), picked from OrcaSlicer's or your computer's language, or chosen in the language box.

## 🚀 Getting Started

1. Subscribe to the plugin, then in OrcaSlicer open **Plugins**, click **Refresh** and tick **Activate**.
2. Open the **Profile Bridge** tab. It finds Creality Print by itself. *(Installed somewhere else? Click **Select Creality Print Folder**.)*
3. Go through your Machine, Filament and Process profiles and change anything you like.
4. Click **Save & Import Selected** or **Save & Import All in Category**.

![Review your Creality Print profiles and import them](https://raw.githubusercontent.com/itsJaCaL/orca-plugins/main/Creality%20Print%20Profile%20Bridge/branding/howto-1-review-and-import.png)

![The migration report](https://raw.githubusercontent.com/itsJaCaL/orca-plugins/main/Creality%20Print%20Profile%20Bridge/branding/howto-2-migration-report.png)

## 🔐 What it asks for

One approval when OrcaSlicer loads the plugin: **read** your Creality Print folder, so it can find and import your profiles. It never changes Creality Print's files. Imported presets go into OrcaSlicer's own folder, which needs no permission. A different folder you pick with **Browse** is asked about when you pick it.

---

## 🧩 More from 3D Royal Lab

| Plugin | What it does |
| :--- | :--- |
| **[Cloud Uploader for Creality](https://cloud.orcaslicer.com/app/plugins/shared-plugins/56485060-8704-482c-bc19-b7a6ab3368df)** | Send sliced G-code to Creality Cloud and start the print, with CFS colour mapping and calibrate before printing. |
| **[Model Browser for Creality Cloud](https://cloud.orcaslicer.com/app/plugins/shared-plugins/58125aac-0db4-4f11-891a-692891cb2708)** | Search Creality Cloud and put models on your plate in one click. |
| **[Local Model Library](https://cloud.orcaslicer.com/app/plugins/shared-plugins/547349b5-7598-40ba-80dc-bc7ed65e0aad)** | Every 3D model on your PC, grouped by folder, one click from the plate. |
| **[Dynamic Flow Temp](https://cloud.orcaslicer.com/app/plugins/shared-plugins/5e8d3425-234e-488e-8a09-c62d048597db)** | Nozzle temperature that follows your volumetric flow. |
| **[MagForge](https://cloud.orcaslicer.com/app/plugins/shared-plugins/55759785-848b-4abe-8942-3d4d456f3f01)** | Find magnet holes, match magnets to your printer and add the pauses to seal them in. |
| **[Orca Mega Debugger](https://cloud.orcaslicer.com/app/plugins/shared-plugins/58199527-b821-47ba-abe8-401b34c98155)** | Developer toolkit: explore the orca API, events, slicing steps and Orca's log. |
| **[Listing Exporter](https://cloud.orcaslicer.com/app/plugins/shared-plugins/56775fdc-ead0-45b8-84ab-c7bf9d11f8e8)** | Write your model listing from the sliced plate, post it to Thingiverse and fill the forms on the other sites. |
| **[Creality Cloud Workbench](https://cloud.orcaslicer.com/app/plugins/shared-plugins/5f958c86-6a2e-4998-b31f-57b3d1ced411)** | Every Creality Cloud printer in one tab: live status, controls, macros, CFS, printer files and history. |
| **[CrealityBridge](https://github.com/itsJaCaL/crealitybridge)** | Open-source bridge that connects any Klipper printer to Creality Cloud: app control, live video, Happy Hare gates as CFS slots and calibrate before printing. |

☕ **Saved you some time?** These plugins are free. If you'd like to say thanks, you can **[buy me a spool on Ko-fi](https://ko-fi.com/itsjacal)**. It helps me test on real printers. ❤️

💬 **Need help or have an idea?** Join **[Creality Helpful Tips and Tricks](https://discord.gg/ydeFctQzee)** on Discord.
