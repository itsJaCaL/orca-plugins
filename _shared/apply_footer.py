"""Give every published plugin's DESCRIPTION.md the same "More from 3D Royal Lab" footer
(every other plugin + CrealityBridge, Ko-fi, Discord). Also rewrites _shared/more_plugins.md.

    python apply_footer.py

Replaces everything from "## 🧩 More from 3D Royal Lab" to the end of the file. Safe to re-run.
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
URL = "https://cloud.orcaslicer.com/app/plugins/shared-plugins/"

# (folder, name, link, what it does)
ITEMS = [
    ("Creality Cloud Uploader", "Cloud Uploader for Creality", URL + "56485060-8704-482c-bc19-b7a6ab3368df",
     "Send sliced G-code to Creality Cloud and start the print, with CFS colour mapping and calibrate before printing."),
    ("Creality Cloud Browser", "Model Browser for Creality Cloud", URL + "58125aac-0db4-4f11-891a-692891cb2708",
     "Search Creality Cloud and put models on your plate in one click."),
    ("Creality Print Profile Bridge", "Profile Bridge for Creality Print", URL + "52f6c3bb-a15e-40a9-9d78-bc07eaa9778f",
     "Bring your Creality Print profiles into OrcaSlicer."),
    ("Local Model Library", "Local Model Library", URL + "547349b5-7598-40ba-80dc-bc7ed65e0aad",
     "Every 3D model on your PC, grouped by folder, one click from the plate."),
    ("Dynamic Flow Temp", "Dynamic Flow Temp", URL + "5e8d3425-234e-488e-8a09-c62d048597db",
     "Nozzle temperature that follows your volumetric flow."),
    ("MagForge", "MagForge", URL + "55759785-848b-4abe-8942-3d4d456f3f01",
     "Find magnet holes, match magnets to your printer and add the pauses to seal them in."),
    ("Orca Mega Debugger", "Orca Mega Debugger", URL + "58199527-b821-47ba-abe8-401b34c98155",
     "Developer toolkit: explore the orca API, events, slicing steps and Orca's log."),
    ("Listing Exporter", "Listing Exporter", URL + "56775fdc-ead0-45b8-84ab-c7bf9d11f8e8",
     "Write your model listing from the sliced plate, post it to Thingiverse and fill the forms on the other sites."),
    ("Workbench for Creality Cloud", "Creality Cloud Workbench", URL + "5f958c86-6a2e-4998-b31f-57b3d1ced411",
     "Every Creality Cloud printer in one tab: live status, controls, macros, CFS, printer files and history."),
    ("Holiday Pop-ups", "Holiday Pop-ups", URL + "5601bbc9-04cb-4a22-84bc-4c0c2a5bd0ce",
     "A small greeting on your country's holidays."),
    (None, "CrealityBridge", "https://github.com/itsJaCaL/crealitybridge",
     "Open-source bridge that connects any Klipper printer to Creality Cloud: app control, live video, "
     "Happy Hare gates as CFS slots and calibrate before printing."),
]

TAIL = (
    "\n☕ **Saved you some time?** These plugins are free. If you'd like to say thanks, you can "
    "**[buy me a spool on Ko-fi](https://ko-fi.com/itsjacal)**. It helps me test on real printers. ❤️\n"
    "\n💬 **Need help or have an idea?** Join **[Creality Helpful Tips and Tricks](https://discord.gg/ydeFctQzee)** on Discord.\n"
)
MARK = "## 🧩 More from 3D Royal Lab"


def footer(skip_folder=None):
    rows = [f"| **[{name}]({link})** | {what} |" for folder, name, link, what in ITEMS if folder != skip_folder]
    return MARK + "\n\n| Plugin | What it does |\n| :--- | :--- |\n" + "\n".join(rows) + "\n" + TAIL


def main():
    for folder, *_ in ITEMS:
        if not folder:
            continue
        path = ROOT / folder / "DESCRIPTION.md"
        text = path.read_text(encoding="utf-8")
        i = text.find(MARK)
        new = (text[:i] if i >= 0 else text.rstrip() + "\n\n---\n\n") + footer(folder)
        if new != text:
            path.write_text(new, encoding="utf-8")
            print("updated", folder)
        else:
            print("same   ", folder)
    (ROOT / "_shared" / "more_plugins.md").write_text("---\n\n" + footer(), encoding="utf-8")


if __name__ == "__main__":
    main()
