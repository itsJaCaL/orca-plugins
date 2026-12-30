# Changelog: Listing Exporter

Versions: `X.0.0` public release · `x.Y.0` feature · `x.x.Z` fix · `0.x.x` internal testing.
Paste the top entry into the Orca Cloud **Changelog** box when you publish.

## 1.3.3 (published 2026-12-31 via GitHub)

- **Fixed: Save PDF could replace an older quote.** It kept using the last quote's number until you pressed New quote. A different customer, item, slice or day now gets the next number by itself, and the older quote stays. Changing the price or notes on the same quote still updates it.
- **Fixed: quotes and saved listings could end up in the Windows temp folder.** If OrcaSlicer hadn't signed you in yet when the plugin loaded, everything you saved in that session went to a temp folder, where a clean-up could delete it. The plugin now always uses its own OrcaSlicer data folder.
- **Your older files are brought across.** The first time this version loads, it copies any quotes and listings it finds in the temp folder into its own folder. OrcaSlicer asks once to let it read the old folder. Nothing is deleted or replaced.
- 🧩 **More plugins** button: opens a list of my other free plugins.

## 1.3.2 (published 2026-12-28 via GitHub)

- **Button words are back in light mode.** On some computers, buttons such as Refresh, Copy summary, New quote and Cancel were blank in OrcaSlicer's light theme (white words on a white button).

## 1.3.1 (published 2026-12-25 via GitHub)

- **Fixed: sliced plates went missing until you restarted OrcaSlicer.** If OrcaSlicer (or the same project) stayed open for more than a day or two, the plugin couldn't find your new slices, and only closing and reopening OrcaSlicer helped. The plugin only looked in today's and yesterday's folders, but OrcaSlicer keeps using the folder from the day it was opened. It now finds this window's slices however long it's been open (up to a month).

## 1.3.0 (published 2026-12-22 via GitHub)

- **💲 Quote: price quotes from the sliced plate.** A third view next to Write and Upload works out what to charge. Print time, grams of each filament and the filament prices come straight from the plate and your OrcaSlicer filament presets (you can type your own price per kg). Add your machine's hourly rate, or let it work one out from the purchase price, lifetime hours, maintenance and power use. Then add labour per plate and per part, a failed-print allowance, filament waste, packaging, your target margin and how to round the price.
- Each quote gets a number (Q-0001, Q-0002…), and **New revision** keeps the number with -R1, -R2. **Save PDF** saves a one-page quote with your business name, details and optional logo in the plugin's own folder (`quotes\`). **Copy summary** copies a short text version for a message or email. The cost breakdown only goes on the PDF if you tick it.
- In English and Portuguese, like the rest of the tab.

## 1.2.0 (not published separately, included in 1.3.0)

- **Em português.** The tab and its messages are now in Portuguese (Brazil) as well as English. The plugin picks the language by itself from OrcaSlicer's or your computer's language. To choose it yourself, use the new language box in the top bar (Auto, English or Português). Technical names like G-code stay as they are. Thanks @lenonmoreschi for asking.
- The page your web browser shows after the Thingiverse sign-in follows the same language.
- Nothing else changes: the listings you copy or post are still written in English, uploads work the same, and the log stays in English.

## 1.1.1 (published 2026-12-18 via GitHub)

- 🔐 **No extra prompts for your sliced plates.** OrcaSlicer's sliced-plate folder is now asked for together with everything inside it, in the one approval when the plugin loads. Before, OrcaSlicer asked again for each plate folder and file the first time.

## 1.1.0 (published 2026-12-04, Orca Cloud review: Low risk)

- 🌗 Follows OrcaSlicer's light or dark theme, and switches live when you change it in Orca.
- ♿ Works with Windows contrast themes: selected items, buttons and focus stay visible.

## 1.0.0 (published 2026-11-29, first public release)
First public release.
- **Write:** after you slice, the tab writes the title, summary, description, print settings, filament per colour, print time and tags for Printables, MakerWorld, Creality Cloud, Thingiverse, Cults3D and plain Markdown, with the preview picture from the G-code. Copy each box, or save it all as Markdown + picture.
- **Upload to all:** your plate's objects are added as STLs, plus your saved project 3MF. Tick the sites, review every listing, then Confirm.
- **Thingiverse** is posted for you through its official API (sign in once in your browser). Publish straight away or keep it as a draft.
- **Printables, MakerWorld, Creality Cloud and Cults3D** are filled in for you by the optional browser helper (free Tampermonkey extension): files, title, summary, description, category, tags, cover and gallery pictures. It never clicks Publish: you check the page and publish it yourself.
- No helper? Every box has a Copy button, and **Show files to drag in** puts your files in one folder.

## 0.3.2 (internal testing, not published)
- Fixed: **tags** went into the **Category** box on MakerWorld and Creality Cloud (their category box says "search by keywords"), so they vanished. Tags now go into the tag box.
- New: **Category** under "Every listing" in Write. The helper picks the matching category on MakerWorld and Creality Cloud, and Thingiverse uses it too. Choose "Other" to pick it yourself on each site.
- Fixed: **pictures** on MakerWorld and Creality Cloud. The preview now goes into the cover box (the helper presses the crop window's Submit/Confirm for you) and into Model Pictures / Model Images.
- Fixed: the Creality Cloud **Name** box was skipped.
- MakerWorld still asks for 3 real photos of the print: add those yourself.

## 0.3.1 (internal testing, not published)
- Fixed: on MakerWorld the helper put the preview picture into the site's hidden **search by picture** box, which ran an image search and left the upload page. Search bars, menus and hidden boxes are now skipped.
- Creality Cloud: your project **3MF goes into "Creality Print file (Print Settings)"** (Creality converts it), and the STLs into **Model files**. Before, both went into Model files.
- Tampermonkey now sees helper updates (**Reinstall / update helper** in the plugin).

## 0.3.0 (internal testing, not published)
- **Browser helper** (optional, needs the free Tampermonkey extension): **Open & fill** opens each site's upload page and fills in your files, title, summary, description, tags and preview picture. You check it and click the site's own Publish button.
- Works on Printables, MakerWorld, Creality Cloud and Cults3D. Multi-step forms are filled as each step appears, and boxes you've already typed in are left alone.
- The listing stays on your PC: the helper fetches it from the plugin over a local-only address.
- The copy buttons and the files folder are still there as a backup.
- **Model files are added automatically:** after you slice, each object on the plate becomes an STL (true size, sitting on the bed, mirrored parts kept correct; modifiers and negative parts left out), plus a copy of your saved project 3MF. **⟳ From the plate** makes them again after you save or change the model.
- MakerWorld: the helper answers "I have STL/CAD files" if you haven't picked an option, so the file box appears.
- The plugin's data folder is fixed at start-up, so Orca's approval covers every file it writes.
- Fixed: model files failed to upload ("audit permission required" / HTTP 404). Your files are now kept in memory instead of on disk, because OrcaSlicer only lets plugins open files from its main window.
- Fixed: "Port 12346 is busy" after reinstalling the plugin. The new copy now takes over from the old one.

## 0.2.0 (internal testing, not published)
- **Upload to all** (new 🚀 Upload view): add your 3MF/STL files, tick the sites, review every listing, then Confirm.
- **Thingiverse posts for you** through its official API: sign in once in your browser, then it creates the listing, uploads the files and preview picture, and publishes it (or keeps it as a draft).
- **Printables, MakerWorld, Creality Cloud and Cults3D:** a checklist per site that opens the upload page, shows your files in one folder to drag in, and copies each box in one click. No sign-ins stored for these.
- Warns before posting if Thingiverse isn't signed in or doesn't offer your licence (it has no CC BY-NC).
- Thingiverse sign-in works out of the box: the plugin's own Thingiverse app is built in, so there's no setup.
- **Open upload page** now goes straight to each site's upload form (Printables, MakerWorld, Creality Cloud), not the home page.
- Fixed: object names ending in `.drc` (Draco), quoted SuperSlicer names, and zero first-layer heights.

## 0.1.0 (internal testing, not published)
- First build: Pages tab that reads the sliced plate and writes listings for Printables, MakerWorld, Creality Cloud, Thingiverse, Cults3D and plain Markdown.
- Print settings, per-filament grams/metres and colour names, totals and the preview picture from the G-code.
- Copy per box, Copy everything, Save as Markdown + picture, Show in folder.
- Licence, links, sign-off, emoji headings and the last site are remembered.
