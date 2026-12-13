> **See inside OrcaSlicer while you build plugins.**
> Explore the live `orca` API, watch lifecycle events and slicing steps as they happen, and read Orca's permission and plugin-error log, all from one tab.

---

## ✨ Features

| Tab | What you get |
| :--- | :--- |
| 🧭 **Overview** | Orca version, build and mode, GPU, selected printer, every plugin type and its base class, all lifecycle events and pipeline steps, and the loaded plugins with their capabilities |
| 🔎 **API Explorer** | The live `orca` module as a searchable tree with signatures and full docs. Call getters, copy any path as Python, jump to the printer-agent and preset-editing APIs, and export the docs of the whole API (every module and class) to Markdown |
| 📋 **Live State** | Project, model and objects (size, facets, mesh errors), active presets, the selected printer, and a search over **every** config key |
| ⚡ **Events** | A live feed of every `orca.LifecycleEvent` with its full context |
| 🧪 **Pipeline Probe** | Records each slicing-pipeline step and what it receives, with the context OrcaSlicer passes in |
| 🗂️ **Orca Log** | OrcaSlicer's log, filtered to **permission blocks** (which path the sandbox refused, and for which plugin) or **plugin errors** |
| 📡 **Bridge Test** | Page ⇄ Python round-trip times, 0 B to 4 MB |
| 📝 **Report** | A one-click Markdown debug report for issues, with your home folder hidden |

## 🚀 Getting Started

1. Subscribe, then in OrcaSlicer open **Plugins**, click **Refresh**, tick **Activate** and allow the prompt.
2. Open the **Mega Debugger** tab.
3. *(Optional)* To record slicing steps: Process settings → **Others** → Slicing Pipeline → **Add plugin** → **Mega Debugger Pipeline Probe**.

![Overview: what this OrcaSlicer gives plugins](https://raw.githubusercontent.com/itsJaCaL/orca-plugins/main/Orca%20Mega%20Debugger/branding/howto-1-overview.png)

![Watch lifecycle events as they happen](https://raw.githubusercontent.com/itsJaCaL/orca-plugins/main/Orca%20Mega%20Debugger/branding/howto-2-events.png)

![The Orca Log tab, filtered to permission blocks](https://raw.githubusercontent.com/itsJaCaL/orca-plugins/main/Orca%20Mega%20Debugger/branding/howto-3-orca-log.png)

**Permissions:** read access to OrcaSlicer's `log` folder (for the Orca Log tab) and write access to its own data folder (tab icon and saved reports).

## 💡 Handy for

* Finding the right `orca.host` call before you write it.
* Seeing which events fire, and what they contain, when you add, move or slice objects.
* Working out why a plugin "does nothing": its errors and the paths it was blocked from show up in the Orca Log tab.
* Attaching a clean report to a bug report.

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
| **[Listing Exporter](https://cloud.orcaslicer.com/app/plugins/shared-plugins/56775fdc-ead0-45b8-84ab-c7bf9d11f8e8)** | Write your model listing from the sliced plate, post it to Thingiverse and fill the forms on the other sites. |
| **[Creality Cloud Workbench](https://cloud.orcaslicer.com/app/plugins/shared-plugins/5f958c86-6a2e-4998-b31f-57b3d1ced411)** | Every Creality Cloud printer in one tab: live status, controls, macros, CFS, printer files and history. |
| **[CrealityBridge](https://github.com/itsJaCaL/crealitybridge)** | Open-source bridge that connects any Klipper printer to Creality Cloud: app control, live video, Happy Hare gates as CFS slots and calibrate before printing. |

☕ **Saved you some time?** These plugins are free. If you'd like to say thanks, you can **[buy me a spool on Ko-fi](https://ko-fi.com/itsjacal)**. It helps me test on real printers. ❤️

💬 **Need help or have an idea?** Join **[Creality Helpful Tips and Tricks](https://discord.gg/ydeFctQzee)** on Discord.
