> **Slice it. Write it. Post it everywhere.**
> Your print settings, filament, time and preview picture, written up for every model site, and posted to Thingiverse in one click.

---

## ✨ Features
Typing the same print settings into Printables, MakerWorld, Creality Cloud and Thingiverse gets old fast. **Listing Exporter** reads the plate you just sliced and writes the listing for you:

* **Title, summary, description and tags** for each site, each with its own **Copy** button
* **Print settings** taken from the real slice: printer, nozzle, layer height, walls, infill, supports, brim, temperatures
* **Filament per colour**: type, colour name, grams and metres, only for the filaments the plate actually uses
* **Print time, weight, layers and height**
* **Preview picture** from the G-code
* **Your licence, links and sign-off**, remembered for every listing
* **Price quotes:** the 💲 Quote view works out a price from the plate's print time, grams and filament prices, plus your machine rate, labour, failures, waste, packaging and margin. It saves a numbered PDF quote (with your logo if you like) and copies a short summary.
* **Em português:** in English or Portuguese (Brazil), picked from OrcaSlicer's or your computer's language, or chosen in the language box.

## 🚀 Getting Started
1. Subscribe, then in OrcaSlicer open **Plugins**, click **Refresh**, tick **Activate** and allow the prompts.
2. Slice a plate and open the **Listing Exporter** tab.
3. **Write:** pick a site, add a summary and a few words about the model, and copy the boxes.
4. **Upload:** your plate's objects and saved 3MF are already in the list. Tick the sites, click **Review & upload**, then **Confirm**.
5. **Thingiverse:** click **Sign in** next to Thingiverse, then **Agree & Authorize** in your browser.

![Write the listing from your slice](https://raw.githubusercontent.com/itsJaCaL/orca-plugins/main/Listing%20Exporter/branding/howto-1-write.png)

![Upload to every site](https://raw.githubusercontent.com/itsJaCaL/orca-plugins/main/Listing%20Exporter/branding/howto-2-upload.png)

## 📤 Upload to all
Add your 3MF/STL files, tick the sites, click **Review & upload**, check every listing, then **Confirm**.

| Site | How it's posted |
| :--- | :--- |
| Thingiverse | **Posted for you** through Thingiverse's official API: listing, files, picture, published (or kept as a draft) |
| Printables | **Filled in for you** with the browser helper: files, title, summary, description, tags, picture. You click Publish |
| MakerWorld | Filled in the same way, category included. Add MakerWorld's 3 real photos of the print yourself |
| Creality Cloud | Filled in the same way, category included |
| Cults3D | Filled in the same way |

Why does only Thingiverse post by itself? It's the only one of these sites with an official way for apps to post. For the others, the free **Tampermonkey** browser extension and our helper script fill in the site's own upload form in your browser, and you click Publish. No helper? Every box still has a copy button, and **Show files to drag in** puts your files in one folder, ready to drag onto the site.

## 🪄 Browser helper (optional, set up once)
1. Install the free **Tampermonkey** extension. In Chrome or Edge, open its **Details** page and turn on **Allow User Scripts**.
2. In the Upload view, click **Install helper**, then **Install** in Tampermonkey.
3. Click **Open & fill** on a site. Its upload page opens and fills itself in. Check it, then click the site's Publish button.

## 💡 Good to know
* The helper only fills empty boxes, so anything you've typed is kept.
* A page fills itself once, within 20 minutes of **Open & fill**. After that, click **Fill everything** in the helper's panel.
* Printables and MakerWorld save a **draft** as soon as a file is added.
* Printables turns tags with spaces into separate tags.
* MakerWorld asks for 3 real photos of the print: add those yourself.
* Thingiverse has no CC BY-NC licence: the review tells you to pick another.

**Permissions:** read OrcaSlicer's sliced-plate folder (the sliced G-code, one approval when the plugin loads, no prompt per plate), write its own data folder (saved listings and the files you pick), a one-time read of its old temp folder if an earlier version saved quotes or listings there, Explorer for *Show in folder*, internet access to Thingiverse only, and a local-only address (127.0.0.1) for the sign-in and the browser helper.

## 🔐 What it can do on your PC

It can sign in to your Thingiverse account and post your model there for you, so it needs internet access and keeps that sign-in on this computer. It also runs a tiny local address (only this PC can reach it) so the optional browser helper can fill in upload forms. It only posts after you check the listing and click **Confirm**, and the helper never clicks Publish for you. Don't want any of that? Skip the sign-in and the helper and use the copy buttons.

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
| **[Creality Cloud Workbench](https://cloud.orcaslicer.com/app/plugins/shared-plugins/5f958c86-6a2e-4998-b31f-57b3d1ced411)** | Every Creality Cloud printer in one tab: live status, controls, macros, CFS, printer files and history. |
| **[CrealityBridge](https://github.com/itsJaCaL/crealitybridge)** | Open-source bridge that connects any Klipper printer to Creality Cloud: app control, live video, Happy Hare gates as CFS slots and calibrate before printing. |

☕ **Saved you some time?** These plugins are free. If you'd like to say thanks, you can **[buy me a spool on Ko-fi](https://ko-fi.com/itsjacal)**. It helps me test on real printers. ❤️

💬 **Need help or have an idea?** Join **[Creality Helpful Tips and Tricks](https://discord.gg/ydeFctQzee)** on Discord.
