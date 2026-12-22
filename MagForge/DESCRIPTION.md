> **🧲 The magnet tool for OrcaSlicer**
> Find the magnet holes in any model, see which magnets fit on *your* printer, plan the pockets, and let MagForge pause the print so you can seal the magnets in.

---

## ✨ Features

| | |
|---|---|
| 🔍 **Detect** | Finds round, hex and rectangular holes (blind, through, at any angle), sealed voids and spherical voids. Low-poly holes are measured across the flats, not the corners. |
| 🎯 **Match** | Ranks 800+ standard magnets and your own as **fits snug**, **fits loose** or **too tight**, with the clearance in mm per side. |
| 🧱 **Plan pockets** | Press-fit, glue, sealed (auto pause) or side slot. Chamfer, crush ribs, glue channel, vents, patterns, mating pairs with N/S polarity, and a wall-thickness check. |
| ⏸️ **Pause** | Each sealed magnet pauses right before the layer that covers it. Pockets on the same layer share one pause. Message on the printer, optional park, z-hop and purge. |
| 📋 **Bill of materials** | Every magnet you need and which pause it goes in. CSV, text, or as G-code comments. |
* **Em português:** in English or Portuguese (Brazil), picked from OrcaSlicer's or your computer's language, or chosen in the language box.

## 🚀 Getting Started

1. Subscribe to the plugin, then in OrcaSlicer open **Plugins**, click **Refresh** and tick **Activate**.
2. **Switch on the pause step (once):** Process settings → **Others** tab → **Add plugin** under Slicing Pipeline → **MagForge pauses**, then save the process preset. Without it, MagForge still plans everything, but no pauses reach your G-code. It keeps reminding you until it's on.
3. Open the **MagForge** tab at the top of OrcaSlicer and press **Find magnet holes**.
4. Press **Use** on a hole, or pick a magnet and click a face in **Add / Edit**. Then slice and export as usual.

![Find the magnet holes and see what fits](https://raw.githubusercontent.com/itsJaCaL/orca-plugins/main/MagForge/branding/howto-1-find-holes.png)

![Add a pocket where you want one](https://raw.githubusercontent.com/itsJaCaL/orca-plugins/main/MagForge/branding/howto-2-add-pocket.png)

![Bill of materials and pauses](https://raw.githubusercontent.com/itsJaCaL/orca-plugins/main/MagForge/branding/howto-3-bom-and-pauses.png)

## 🪄 Sealed voids are automatic

Load a model with a hidden magnet void and MagForge plans it, with its pause, straight away. It follows the model when you move or flip it.

* Not a magnet void? Press **✕** and it stays gone.
* Prefer to do it by hand? **⚙ Settings → Sealed voids** → switch off.

## 🛠️ Adding new pockets

OrcaSlicer plugins cannot add parts to your project yet, so MagForge gives you a card with the exact steps:

```text
Right-click the object → Add Negative Part → Cylinder: Diameter 6.35, Height 3.20
Press M (Move), menu Object → Position -10.96, 10.11, 3.40
```

MagForge then checks the part and shows **✓ in Orca**, **wrong size** or **off by x mm**. Shaped pockets (chamfer, ribs, hex, side slot) come as a ready STL to load instead.

## 📏 Calibrated to your printer

* Clearances per printer and filament, for press-fit, glue, sealed and side slot
* **Calibration coupon:** print a numbered row of holes, click the one that fits best, done
* Orca's X-Y hole compensation is taken into account, never counted twice
* PLA, PETG, ABS/ASA and TPU start from sensible defaults

## 📚 Magnet library

Discs 1–50 mm, rods, blocks, cubes, rings, countersunk M2–M6, spheres, pot magnets, ferrite and SmCo. Popular and tabletop sizes first.

**My Magnets:** add your own in any shape, pin favourites ★, import and export JSON / CSV.

## 🧭 The tabs

| Tab | Use it for |
|---|---|
| **Detect** | Find holes and voids, see what fits, press **Use** |
| **Add / Edit** | Pick a magnet and fit, click a face, follow the card |
| **Library** | Search and filter all magnets |
| **My Magnets** | Your own magnets |
| **Calibrate** | Clearances in use, calibration coupon |
| **BOM** | Magnets to have ready, the pauses, exports |
| **⚙** | Pause options, printer pause G-code, defaults |

A small **side panel** in Prepare and Preview lists the magnets and a tick-off list of the pauses.

## 💡 Good to know

* Sealed pockets need a pause command in your printer profile (Klipper `PAUSE`, Marlin `M0`/`M601`/`M600`, Bambu `M400 U1`). MagForge warns you and can set one.
* Layer pauses don't work with **By object** print sequence. MagForge tells you.
* Pull forces are rough estimates, not ratings.

## 🔐 What it reads and writes

| | Why |
| :--- | :--- |
| **Your printer, filament and process presets** | Layer height, pause G-code, hole compensation and print sequence decide pocket sizes and where pauses go. |
| **Its own data folder** | Your magnets, calibration, plans, pocket STLs, coupons and exports are saved there. |
| **numpy** | Installed by OrcaSlicer on first load. Hole detection uses it. |
| **Background threads** | Hole detection runs in the background so OrcaSlicer stays responsive. |
| **File Explorer** | Only when you click **Open folder**, MagForge opens its own pockets, coupons or exports folder in Explorer (Finder on macOS). It never runs anything else. OrcaSlicer asks for it in the one approval when the plugin loads. |

---

## 🧩 More from 3D Royal Lab

| Plugin | What it does |
| :--- | :--- |
| **[Cloud Uploader for Creality](https://cloud.orcaslicer.com/app/plugins/shared-plugins/56485060-8704-482c-bc19-b7a6ab3368df)** | Send sliced G-code to Creality Cloud and start the print, with CFS colour mapping and calibrate before printing. |
| **[Model Browser for Creality Cloud](https://cloud.orcaslicer.com/app/plugins/shared-plugins/58125aac-0db4-4f11-891a-692891cb2708)** | Search Creality Cloud and put models on your plate in one click. |
| **[Profile Bridge for Creality Print](https://cloud.orcaslicer.com/app/plugins/shared-plugins/52f6c3bb-a15e-40a9-9d78-bc07eaa9778f)** | Bring your Creality Print profiles into OrcaSlicer. |
| **[Local Model Library](https://cloud.orcaslicer.com/app/plugins/shared-plugins/547349b5-7598-40ba-80dc-bc7ed65e0aad)** | Every 3D model on your PC, grouped by folder, one click from the plate. |
| **[Dynamic Flow Temp](https://cloud.orcaslicer.com/app/plugins/shared-plugins/5e8d3425-234e-488e-8a09-c62d048597db)** | Nozzle temperature that follows your volumetric flow. |
| **[Orca Mega Debugger](https://cloud.orcaslicer.com/app/plugins/shared-plugins/58199527-b821-47ba-abe8-401b34c98155)** | Developer toolkit: explore the orca API, events, slicing steps and Orca's log. |
| **[Listing Exporter](https://cloud.orcaslicer.com/app/plugins/shared-plugins/56775fdc-ead0-45b8-84ab-c7bf9d11f8e8)** | Write your model listing from the sliced plate, post it to Thingiverse and fill the forms on the other sites. |
| **[Creality Cloud Workbench](https://cloud.orcaslicer.com/app/plugins/shared-plugins/5f958c86-6a2e-4998-b31f-57b3d1ced411)** | Every Creality Cloud printer in one tab: live status, controls, macros, CFS, printer files and history. |
| **[CrealityBridge](https://github.com/itsJaCaL/crealitybridge)** | Open-source bridge that connects any Klipper printer to Creality Cloud: app control, live video, Happy Hare gates as CFS slots and calibrate before printing. |

☕ **Saved you some time?** These plugins are free. If you'd like to say thanks, you can **[buy me a spool on Ko-fi](https://ko-fi.com/itsjacal)**. It helps me test on real printers. ❤️

💬 **Need help or have an idea?** Join **[Creality Helpful Tips and Tricks](https://discord.gg/ydeFctQzee)** on Discord.
