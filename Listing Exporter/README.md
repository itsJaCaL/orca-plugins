# Listing Exporter

> Write your model listing from the sliced plate, post it to Thingiverse, and fill the upload forms on every other site.

| | |
| :--- | :--- |
| **Version** | 1.3.4 |
| **Type** | Pages tab ("Listing Exporter") with three views: ✍️ Write, 🚀 Upload and 💲 Quote |
| **File** | `Listing_Exporter_any_any.py` |
| **Orca Cloud** | [Listing Exporter](https://cloud.orcaslicer.com/app/plugins/shared-plugins/56775fdc-ead0-45b8-84ab-c7bf9d11f8e8) (published 2026-11-29, rated Low risk) |

## ✍️ Write
After you slice, the tab reads that plate's G-code and fills in a listing for each site:

| Piece | Where it comes from |
| :--- | :--- |
| Preview picture | The biggest PNG/JPG thumbnail Orca put in the G-code |
| Title, tags | Object name (or project name), filament types, "no supports" |
| Print settings | Printer (from the system preset it inherits), nozzle, layer height, walls, top/bottom, infill + pattern, supports, brim, raft, ironing |
| Filament | Type, colour name (nearest of 18), vendor, grams and metres **per filament actually used** |
| Totals | Print time, grams, layers, height, temperatures, bed type, slicer version |

You add what only you know: summary, "about this model", print tips. Licence, links and sign-off are saved and reused.
Tabs: Printables, MakerWorld, Creality Cloud, Thingiverse (Markdown + the 9 Print Settings fields), Cults3D, plain Markdown. **Save as Markdown + picture** writes to the plugin's data folder (`listings\<title>\`).

## 🚀 Upload (Upload to all)
1. **Model files are added for you** when a plate is loaded:
   - **One STL per object on the sliced plate**, read from OrcaSlicer's live model (`orca.host.model()` → objects → volumes → `mesh().vertices()/triangles()`, the same calls MagForge uses). The STL is in the object's real size and orientation (instance × volume matrix), sits on z=0, is centred, and mirrored objects keep outward normals. Modifiers, negative parts and support blockers/enforcers are skipped. Objects are matched to the plate by name; if none match, all objects are used.
   - **The saved project `.3mf`** (`plater().project_path()`), copied so removing it from the list never touches your file. If the project has unsaved changes, the list says so: save, then **⟳ From the plate**.
   - **＋ Add files** adds anything else (3MF, STL, STEP, OBJ, ZIP, photos). The page reads them and passes them to Python in 2 MB pieces; they're kept in `plugin_data\uploads\` (200 MB limit per file).
2. Tick the sites. **Review & upload** shows exactly what each site gets. Nothing happens until **Confirm**.
3. **Thingiverse** (official API, posts for you):
   - Create as draft → for each file: ask Thingiverse for an upload slot → upload to the storage server it gives → tell Thingiverse it's done → publish (unless "Publish straight away" is off).
   - Endpoints (from the `thingiverse-client` 1.1.1 SDK): `POST /things`, `POST /things/{id}/files`, `POST /things/{id}/publish`, `GET /users/me`, base `https://api.thingiverse.com`.
   - Licence codes: cc, cc-sa, cc-nd, cc-nc-sa, cc-nc-nd, pd0. **No CC BY-NC on Thingiverse**: the review blocks it and asks for another licence.
4. **Printables, MakerWorld, Creality Cloud, Cults3D** (you click their Publish button): each gets a card with **Open & fill**, then a fallback row: **Show files to drag in** (files + preview copied into `listings\<title>\upload these\`) and a **Copy** button per box, plus a **Done** tick.

### 🪄 Browser helper (fills the forms)
Optional. Setup, once: install the free **Tampermonkey** extension. In Chrome or Edge, also turn on **Allow User Scripts** on its Details page. Then click **Install helper** in the Upload view, which opens `http://127.0.0.1:12346/listing-exporter-helper.user.js`, and Tampermonkey offers to install it.

How it works:
1. **Open & fill** gives the helper that site's listing and files, then opens the site's upload page.
2. The plugin serves them at `127.0.0.1:12346`. Only this PC can reach that address, and the server only answers the helper. It refuses requests without the `X-Listing-Exporter` header (web pages can't add it) and requests with a different `Host` (DNS-rebinding).
3. The userscript (`HELPER_USERJS` in the `.py`) runs on the four upload pages. It shows a small **Listing Exporter** panel and fills: model files, title, summary (Printables), description (rich editors get real paragraphs and bullet lists), category (MakerWorld, Creality Cloud), tags, then the preview picture (cover box first, pressing the crop window's Submit/Confirm, then the gallery). It only fills empty boxes, and multi-step forms are filled as each step appears (for 20 minutes). **It never clicks Publish.**
4. A listing is auto-filled once, within 20 minutes of Open & fill. After that, the panel's **Fill everything** button does it, and listings expire after 3 hours.

| Site | How the boxes are found | Tested 2026-11-29 (test data, nothing published) |
| :--- | :--- | :--- |
| Cults3D | Exact ids (`#creation_name`, `#creation_description`, `#creation_flat_keywords`) | ✅ files, picture, name, description, tags |
| Printables | Labels/placeholders; Tiptap editor via paste | ✅ files, gallery picture, name, summary, description with lists, tags. Note: tags with spaces become separate tags, and adding a file makes Printables save a **draft** at once |
| MakerWorld | Labels; files on step 1 ("Raw Model Files"), the rest on step 2 (the address becomes `/my/models/drafts/<id>/edit`). Category: typed into its search, exact option clicked. Picture → "Web/App cover 4:3" (crop **Submit**) + "Model Pictures". Skips the hidden "search by picture" box and "Real life photos" | ✅ 0.3.2 full run: file, name, description, category, 3 tags, cover, picture. Adding a file makes a **draft** at once. Real-life photos are yours to add |
| Creality Cloud | 3MF → "Creality Print file (Print Settings)" (Creality converts Orca 3MFs); STLs → "Model files". Step 2 (after **Next**): category via its search ("Group / Name" suggestion), tags, picture → "Web cover ratio 4:3" (crop **Confirm**, after a 1 s wait or the upload sticks at 0%) + "Model Images" | ✅ 0.3.2 full run (STL route): file, description, category, 3 tags, cover, picture; name fix checked separately |

### Thingiverse sign-in
The plugin has its own Thingiverse app built in: **Listing Exporter for OrcaSlicer**, app 12531 on JaCaL24's account, Client ID `520d37fccfbebbeba581` in `THINGIVERSE_CLIENT_ID`. Users just click **Sign in**, so nobody has to make their own app.
1. Your browser opens Thingiverse's "Authorize Listing Exporter for OrcaSlicer" page. Click **Agree & Authorize**.
2. Thingiverse sends you back to `http://127.0.0.1:12345/` (the app's Callback URL). A tiny page there hands the token to the plugin, and you can close the tab.

The Client ID is public: it appears in every sign-in link and only names the app. Never ship the **Client Secret** or **App Token** shown on the app's page; the plugin doesn't use them. A different Client ID can still be pasted under ⚙ to override the built-in one.
App settings: https://www.thingiverse.com/app:12531/edit (status: unpublished, but sign-in works; checked 2026-11-29).

The sign-in token is stored in the plugin's config (`save_config`), never sent to the page, and removed by **Sign out**.

## 💲 Quote (since 1.3.0)
Works out a price for printing the loaded plate and saves it as a PDF quote.

| Piece | Where it comes from |
| :--- | :--- |
| Print time, parts, grams per filament | The sliced plate's G-code (each object copy counts as a part) |
| Filament price per kg | `filament_cost` from your OrcaSlicer filament presets; type a price to use your own |
| Machine cost per hour | Typed, or worked out: (purchase price + maintenance) ÷ lifetime hours + watts ÷ 1000 × electricity price |
| The rest | Labour per plate and per part, failed prints %, filament waste %, packaging, target margin, rounding |

Sums: machine = hours × rate; filament waste = filament × waste %; failed prints = (machine + filament + waste + labour) × failure %; cost = all of that + packaging; price = cost ÷ (1 − margin %), rounded **up** to the chosen step. The margin is a share of the price and is capped at 95%.
Quote numbers: the first PDF saved takes the next number (Q-0001…), **New revision** adds -R1, -R2…, **New quote** starts the next number. Save PDF only replaces a saved quote when the day, customer, item and slice are the same; otherwise it takes the next free number by itself. The PDF is a picture the page draws on a canvas, wrapped in a one-page PDF by the plugin (no PDF library). It goes to `plugin_data\quotes\Q-0001.pdf`, with the copy-summary text beside it as `Q-0001.txt`. The quote settings, business details and logo are saved with the plugin's settings.

## Why only Thingiverse posts automatically (checked 2026-11-29)
| Site | Finding |
| :--- | :--- |
| Thingiverse | Official public API with OAuth; create, upload and publish all exist. |
| Cults3D | Official API is for showing designs on other sites (no publishing). A "Publish to Cults" link exists but needs Cults to set it up and a public file URL. Ask on their Discord if you want more. |
| MakerWorld | Terms of Use forbid reverse-engineering "any part of the Services". |
| Printables | No public API. Prusa's general terms: you may not let "any other person" use your account. |
| Creality Cloud | Not checked yet (terms and the model-publish call). |

## Language

English or Portuguese (Brazil) (since 1.2.0). Auto follows OrcaSlicer's language, else the computer's; the language box in the top bar lets you pick it yourself, and your choice is saved with the plugin's settings. The page your web browser shows after the Thingiverse sign-in uses the same language. Listings themselves stay in English.

## Install
Plugins → arrow next to Install plugin → **Install local plugin** → pick the `.py` → **Activate** → allow the prompts.

## Permissions it asks for
| Permission | Why |
| :--- | :--- |
| `fs_read`: `<temp>\orcaslicer_model` and `<temp>\orcaslicer_model\*` | Read the sliced plates' G-code. Declared with `\*` since 1.1.1, so the plates are covered by the one approval at load. |
| `fs_readwrite`: its own plugin data folder | Tab icon, saved listings, your picked files |
| `fs_read`: `<temp>\listing_exporter` (once, only if it holds quotes or listings) | Copies files that versions up to 1.3.2 saved there into the plugin's own data folder |
| `process`: `explorer.exe` (`open` / `xdg-open`) | **Show in folder** |
| `threading` | Uploads and the sign-in listener run in the background |
| `network_http`: `api.thingiverse.com`, `www.thingiverse.com` | Thingiverse sign-in and uploads. The storage server Thingiverse hands out per file is approved the first time it's used. |
| `network_socket`: `127.0.0.1` | The sign-in return address `http://127.0.0.1:12345/`, and the browser helper's local address `http://127.0.0.1:12346/` |

## Files
| File | What it is |
| :--- | :--- |
| `Listing_Exporter_any_any.py` | The plugin |
| `DESCRIPTION.md` | Ready for the Orca Cloud description box (starts with a plain-English note on what it can do on your PC) |
| `CHANGELOG.md` | Version history |
| `tests/test_quote.py` | Quote sums, rounding, quote numbers and revisions, the PDF file, reading time/grams/prices from a plate (`python tests/test_quote.py`) |
| `tests/test_storage.py` | Where files are saved, and copying old ones out of the temp folder (`python tests/test_storage.py`) |
| `tests/test_language.py` | Checks every text on the tab has Portuguese and English is unchanged (`python tests/test_language.py`) |
| `branding/` | Orange logo and tab icon (from `_shared\make_logos.py`) |
| `dev/make_preview.py` | Builds `dev/preview.html`: the real page with real plates and a stand-in `orca`. Open `preview.html#upload` or `#review` to land on those screens |

## Tested
**Outside OrcaSlicer:**
- G-code reading on real files from this PC (OrcaSlicer 2.5.0 / 2.5.3, SuperSlicer 2-filament).
- The whole Thingiverse flow against a **fake Thingiverse server**: browser sign-in hand-off, token kept out of the page and kept when settings are saved, a 5 MB file sent in 2 MB pieces, unsafe file names cleaned, create → upload slot → storage upload → finish → publish, file names with spaces.
- Page JavaScript syntax (Node) and the Write, Upload and review screens rendered in Edge.
- Quote (1.3.0): the sums, rounding, quote numbers and revisions, the PDF file and reading time/grams/preset prices (`tests/test_quote.py`, 14 checks). The Quote view and its PDF picture were drawn in the browser preview from a real plate (1h 22m, 29.3 g ABS at the preset's $80/kg). Not yet tried inside OrcaSlicer: Save PDF, the logo picker, Copy summary and Show it.

- Upload pages, found signed in on 2026-11-29: Printables `/model/create`, MakerWorld `/en/my/models/publish?type=original`, Creality Cloud `/create-model`. Cults3D `/creations/new` comes from Cults' own API page.

- Browser helper on the real upload pages (see the table above), using an injected copy with test data.
- Helper server: listing served only with the helper header and the right Host (403 otherwise).

- Plate files against a stand-in Orca model: a 2× scaled object (came out 20 mm), a mirrored object (outward normals), a negative part (skipped), an object not on the plate (skipped), project 3MF copied and kept after removal.

**Not tested yet:**
- Plate STLs from the **real** OrcaSlicer model (the API calls are the ones MagForge uses).
- The helper through real **Tampermonkey**: install, and its request to `127.0.0.1` (Chrome asks normal pages for permission to reach this PC. Tampermonkey's requests should not need it, but this is unconfirmed).
- Against the **real** Thingiverse (needs your app Client ID and a test upload, best as a draft first).
- Portuguese (1.2.0) inside OrcaSlicer: only checked in a browser preview of the page.
- Inside OrcaSlicer: the tab, permission prompts, the host-approval prompt for Thingiverse's storage server, Copy, Show in folder, opening the browser.

## Notes
- **OrcaSlicer file permissions (learned 2026-11-29):** Orca asks about each file path the first time a plugin opens it, and it can only ask from its main thread. A file opened from a background thread is refused (`audit permission required`), even inside the plugin's own folder. So picked files, plate STLs and the project 3MF are kept **in memory**, and the helper server and uploads never open files. Only **Show files to drag in** and **Save** write to disk, from the main thread.
- **Reinstalling** loads a new copy of the plugin while the old one is still running inside Orca. The helper server is remembered on `sys._listing_exporter_helper`, and the new copy stops it before taking the port. Copies older than this fix can't be stopped this way, so restart OrcaSlicer once.
- Only plates sliced in the last two days are listed (Orca's temp folder is per day).
- Getting a **3MF** accepted is separate: only MakerWorld rejects Orca 3MFs; the *MakerWorld Export* plugin on the hub converts them.
