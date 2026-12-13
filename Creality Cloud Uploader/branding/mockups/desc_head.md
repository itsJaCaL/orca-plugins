> **Slice in OrcaSlicer, print on Creality Cloud.**
> Upload your finished G-code and start the print on your Creality printer, without leaving the slicer.
>
> *Unofficial, not affiliated with Creality.*

---

## ✨ Features

* **One click to print:** upload the G-code and start printing on the printer you pick. The plugin waits until the printer says it has started (and sends again if it doesn't). Or use **Save to Cloud** to keep it in your cloud files while the printer's busy.
* **Send to Printer (don't print):** put the file in the printer's own file list without starting it, like the **Send** button in Creality Print. It's safe while another print is running, and shows the download progress.
* **Orca pop-ups:** when a print starts, a file is sent or something goes wrong, OrcaSlicer shows a pop-up with your printer's name, so you don't have to sit on the plugin's tab.
* **Cancel:** sent the wrong plate? Press **Cancel** while it uploads and it stops before anything reaches the printer.
* **CFS colour mapping:** on multi-colour printers (K2 series, Creality Hi, SPARKX i7) each filament is matched to a CFS slot by material and colour. You see what's loaded as colour swatches, and you can click one to change any slot.
* **Not-enough-filament warning:** if a CFS spool read by RFID has less left than the print needs, it tells you how much is left and how much you need before you send.
* **Calibrate before printing:** tick it and the printer runs its pre-print checks and levelling first, like the calibrate option on the Creality Cloud website.
* **Timelapse:** tick it to record a timelapse of the print, on printers that support it.
* **Choose the plate:** pick which sliced plate to upload, with its preview picture beside it so you can check before you send. Each plate is listed once, from its latest slice, and the list updates by itself when you slice.
* **Finds your printers:** after you sign in, your bound Creality Cloud printers fill the printer list automatically.
* **Works with your other plugins:** it uploads the *final* G-code, after every post-processing plugin has finished.
* **Smart file names:** build names from slicer data with tags like `{input_filename_base}_{print_time}_{layer_height}mm.gcode`.
* **Slicer details:** print time, layer height, filament, infill and temperatures are read from the G-code automatically.
* **Safe when offline:** if a printer is offline or busy, the file is still saved to your Creality Cloud library.

## 🚀 Getting Started

1. Subscribe to the plugin, then in OrcaSlicer open **Plugins**, click **Refresh** and tick **Activate**.
2. Open the **Cloud Uploader for Creality** tab and click **Sign in with Google, Apple, Facebook, X or email**. Creality's login page opens in your browser; sign in there and come back. (You can also type your email and password in the plugin.)
3. Click **Auto-Fetch Cloud Printers** (or add a printer under **Add or remove a printer by hand**).
4. Slice, pick the plate (and the CFS slots, if they're shown), choose a naming template and click **Upload & Print**, or **Send to Printer (don't print)** to start it later from the printer.

![First time: sign in and add your printers]({IMG}howto-1-sign-in.png)

![Pick the plate, printer and CFS slots, then print]({IMG}howto-2-upload-and-print.png)
