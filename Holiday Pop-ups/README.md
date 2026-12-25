# Holiday Pop-ups

> A small pop-up in OrcaSlicer when it's a holiday in your country.

| | |
| :--- | :--- |
| **Version** | 1.0.0 |
| **Type** | Script (no tab) |
| **File** | `Holiday_Popups_any_any.py` |
| **Orca Cloud** | [Plugin page](https://cloud.orcaslicer.com/app/plugins/shared-plugins/5601bbc9-04cb-4a22-84bc-4c0c2a5bd0ce), published 2026-12-25 |

## What it does
- **Once a day at most:** at start-up, or at the first thing you do after midnight if OrcaSlicer stays open.
- **Settings:** in OrcaSlicer's Plugins window, the plugin's Config tab has a tick box, "Show a pop-up on holidays", and a country menu. Both save straight away and are remembered. **Run** shows a test pop-up.
- **Country:** automatic, from the computer's region setting, unless one is picked. Offline: nothing is sent or looked up.
- **Wording:** Christmas, Easter, Eid and Jewish festivals have their own greeting. Cheerful days say "Happy ...". Memorials, fasts and anything unsorted say "Today is ...". Where Christmas isn't a public holiday, 25 December says "Happy holidays!".
- **Languages:** English or Portuguese (Brazil), from OrcaSlicer's or the computer's language.
- **Limits:** national holidays only, no state or regional ones. Days that depend on the moon can be a day out. Dates run to the end of 2032.
- **Permissions:** none.

## Install
1. OrcaSlicer main menu (☰) → **Plugins**.
2. Click the arrow next to **Install plugin**, choose **Install local plugin**, and pick `Holiday_Popups_any_any.py`.
3. Tick **Activate**.

## Files
- `tools/make_data.py` rebuilds the holiday table inside the plugin (how to run it is at the top of the file).
- `tests/test_holidays.py` runs without OrcaSlicer: `python tests/test_holidays.py`.

Dates come from the Python package [holidays](https://pypi.org/project/holidays/), MIT licence, copyright Vacanza Team and contributors, dr-prodigy and ryanss.
