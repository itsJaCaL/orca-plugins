> **Print fast without under-extrusion. Print slow without stringing.**
> Dynamic Flow Temp turns your nozzle temperature up and down by itself to suit how much plastic each move is pushing (its volumetric flow).

---

## ✨ Features

* **Temperature that follows the flow:** it works out the volumetric flow of every move and adds `M104` temperature commands ahead of time.
* **Cooler for slow printing (new in 1.4.1):** overhangs, bridges, small layers and other slow sections can print below your base temperature. Set a Maximum drop (or a Minimum temperature in Fixed mode). Travel moves don't count as slow. Off by default.
* **First layer left alone:** the first layer of every object isn't touched, so your first-layer temperature and bed adhesion stay exactly as set.
* **Proportional lookahead:** small changes get a short pre-heat and big jumps get the full lookahead time.
* **Smart peak hold:** looks ahead (10 s by default, adjustable, 0 = off). If another fast section is coming, it skips the cool-down, so the temperature doesn't yo-yo and the heater wears less.
* **Follows your filament:** takes the nozzle temperature, diameter and max volumetric speed from the filament you sliced with, so switching filament needs no plugin changes. Works with multi-material (AMS / CFS) prints.
* **Its own tab:** every setting in one place, shared by all your process presets, with a card at the top that tells you if it's switched on.
* **Last export card:** after each export the tab shows how many temperature changes were made, the temperature range, which material row was used and how long it took.
* **Your own materials:** add any material or brand (PLA Silk, PETG-CF, PPS…) with its own boost, flow limits and peak hold. The right row is picked automatically from the filament you slice with.
* **Check before printing:** **Check current slice** runs the plugin on the plate you just sliced and opens the result in a separate OrcaSlicer viewer window. No export needed, and the preview copy is deleted when you close it. Untick **Single instance** in OrcaSlicer Preferences so it can open its own window.
* **Safe with any G-code:** UTF-8 text (Cyrillic, Chinese…) is kept intact, the slicer's own temperature commands and end-of-print cool-down are respected, and MD5 checksums are updated so the printer accepts the file (`.md5` files, and the `; MD5:` first line Forge-X adds on the Flashforge Adventurer 5M).
* **Fast on huge models:** it reads the G-code as a stream, so even big statues are done in seconds.

**Example output:**
```gcode
G1 X158.973 Y172.52 F36000
M104 S221.7 ; FlowTemp: 221.7C (Lookahead: 1.4s)
G1 F3000
G1 X182.646 Y171.08 E1.02992
```

> **Good to know:** the changes are made to the exported file, so OrcaSlicer's preview colours won't show them. They are in the G-code your printer receives.
* **Em português:** in English or Portuguese (Brazil), picked from OrcaSlicer's or your computer's language, or chosen in the language box.

## 🚀 Getting Started

**1. Open the Flow Temp tab** at the top of OrcaSlicer. It shows whether the plugin is on for your current process: click **Turn on for this process** (then save the process preset), or add it by hand:
Process settings → **Others** tab → **Add plugin** under Slicing Pipeline → **Dynamic Flow Temp Adjuster**.

**2. Set your limits** in the tab (see the table below), and add rows for your materials. Settings are shared by every process preset.

**3. Slice & print:** that's it. It runs by itself every time you **Export G-code** or press **Print**. To see the changes first, click **Check current slice** in the tab: no export needed.

![The Flow Temp tab: turn it on, set your limits and check the slice](https://raw.githubusercontent.com/itsJaCaL/orca-plugins/main/Dynamic%20Flow%20Temp/branding/howto-1-flow-temp-tab.png)

## ⚙️ Settings

| Setting | What it does | Example |
| :--- | :--- | :---: |
| **Temperature source** | **Follow filament preset** (base = the filament's nozzle temperature) or **Fixed values**. | `Follow filament` |
| **Maximum boost** | How far above the base temperature it may go (both modes). | `40 °C` |
| **Maximum drop** | Filament mode: how far below the filament temperature it may go when printing slowly. `0` = never below. | `10 °C` |
| **Base temperature** | Fixed mode: your normal temperature. Blank = the filament preset's nozzle temperature (no built-in default). | `220 °C` |
| **Minimum temperature** | Fixed mode: the coolest it will ever go. Below the base it cools slow sections; above the base, the base is raised to it. `0` = off. Never goes below the filament preset's lowest nozzle temperature. | `210 °C` |
| **Base volumetric flow** | At this flow the nozzle is at the base temperature. Above it heats up; below it cools down if a drop or minimum is set. | `15 mm³/s` |
| **Minimum flow rate** | At or below this flow the nozzle reaches the minimum temperature. Only used when cooling is on. | `2 mm³/s` |
| **Maximum temperature** | The hottest the nozzle may get, in both modes. Blank = no cap: base + Maximum boost. | `260 °C` |
| **Maximum flow rate** | Your hotend's flow limit. At this flow the nozzle reaches the maximum temperature. `0` = use the filament's Max volumetric speed. | `60 mm³/s` |
| **Temperature deadband** | Only adds a new command when the target changes by at least this much. | `1.0 °C` |
| **Heating lookahead** | Starts heating this long before a fast section. | `2.0 s` |
| **Cooling lookahead** | Starts cooling this long before a slow section. | `4.5 s` |
| **Flow averaging window** | Smooths flow over this time so short speed spikes are ignored. | `0.5 s` |
| **Peak hold window** | Before cooling, looks this far ahead and stays hot if another fast section is coming. `0` = off. | `10 s` |
| **Materials** | Your own rows (any name) with their own boost, drop, min/max temperature, min/base/max flow and peak hold. A row matches the filament preset name ("Silk" → "Bambu PLA Silk") or its type (PLA-CF → PLA). Blank = main setting. | `Silk: boost 15` |

---

## 🧩 More from 3D Royal Lab

| Plugin | What it does |
| :--- | :--- |
| **[Cloud Uploader for Creality](https://cloud.orcaslicer.com/app/plugins/shared-plugins/56485060-8704-482c-bc19-b7a6ab3368df)** | Send sliced G-code to Creality Cloud and start the print, with CFS colour mapping and calibrate before printing. |
| **[Model Browser for Creality Cloud](https://cloud.orcaslicer.com/app/plugins/shared-plugins/58125aac-0db4-4f11-891a-692891cb2708)** | Search Creality Cloud and put models on your plate in one click. |
| **[Profile Bridge for Creality Print](https://cloud.orcaslicer.com/app/plugins/shared-plugins/52f6c3bb-a15e-40a9-9d78-bc07eaa9778f)** | Bring your Creality Print profiles into OrcaSlicer. |
| **[Local Model Library](https://cloud.orcaslicer.com/app/plugins/shared-plugins/547349b5-7598-40ba-80dc-bc7ed65e0aad)** | Every 3D model on your PC, grouped by folder, one click from the plate. |
| **[MagForge](https://cloud.orcaslicer.com/app/plugins/shared-plugins/55759785-848b-4abe-8942-3d4d456f3f01)** | Find magnet holes, match magnets to your printer and add the pauses to seal them in. |
| **[Orca Mega Debugger](https://cloud.orcaslicer.com/app/plugins/shared-plugins/58199527-b821-47ba-abe8-401b34c98155)** | Developer toolkit: explore the orca API, events, slicing steps and Orca's log. |
| **[Listing Exporter](https://cloud.orcaslicer.com/app/plugins/shared-plugins/56775fdc-ead0-45b8-84ab-c7bf9d11f8e8)** | Write your model listing from the sliced plate, post it to Thingiverse and fill the forms on the other sites. |
| **[Creality Cloud Workbench](https://cloud.orcaslicer.com/app/plugins/shared-plugins/5f958c86-6a2e-4998-b31f-57b3d1ced411)** | Every Creality Cloud printer in one tab: live status, controls, macros, CFS, printer files and history. |
| **[CrealityBridge](https://github.com/itsJaCaL/crealitybridge)** | Open-source bridge that connects any Klipper printer to Creality Cloud: app control, live video, Happy Hare gates as CFS slots and calibrate before printing. |

☕ **Saved you some time?** These plugins are free. If you'd like to say thanks, you can **[buy me a spool on Ko-fi](https://ko-fi.com/itsjacal)**. It helps me test on real printers. ❤️

💬 **Need help or have an idea?** Join **[Creality Helpful Tips and Tricks](https://discord.gg/ydeFctQzee)** on Discord.
