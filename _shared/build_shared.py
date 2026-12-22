"""Copy the shared code blocks into each plugin, so every plugin stays one self-contained .py file.

    python _shared/build_shared.py           update the plugins
    python _shared/build_shared.py --check   only say which plugins are out of step (exit code 1 if any)

A block is the text from its "# >>> shared: NAME" line to its "# <<< shared: NAME" line, in
_shared/<name>_block.py. In a plugin the same two lines mark where it goes; everything between them is replaced.
Edit the block file, never the copy in a plugin (the plugin tests fail when a copy differs).
"""
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
UPLOADER = "Creality Cloud Uploader/creality_cloud_direct_uploader_any_any.py"
WORKBENCH = "Workbench for Creality Cloud/Workbench_for_Creality_Cloud_any_any.py"
BROWSER = "Creality Cloud Browser/Creality_Cloud_Browser_any_any.py"

BLOCKS = {
    "workbench_data": ("workbench_data_block.py", [WORKBENCH, UPLOADER]),
    "cfs_match": ("cfs_match_block.py", [WORKBENCH, UPLOADER, BROWSER]),
    "printer_thumbs": ("printer_thumbs_block.py", [WORKBENCH]),
    "browser_login": ("browser_login_block.py", [WORKBENCH, UPLOADER, BROWSER]),
}


def region(text: str, name: str):
    """(start, end) of the block NAME in text, markers included, or None."""
    m = re.search(rf"^# >>> shared: {re.escape(name)}\b.*?^# <<< shared: {re.escape(name)}[^\n]*\n?",
                  text, re.M | re.S)
    return (m.start(), m.end()) if m else None


def block_text(name: str) -> str:
    fname, _ = BLOCKS[name]
    text = (Path(__file__).resolve().parent / fname).read_text(encoding="utf-8")
    r = region(text, name)
    if not r:
        raise SystemExit(f"{fname} has no '# >>> shared: {name}' ... '# <<< shared: {name}' markers")
    out = text[r[0]:r[1]]
    return out if out.endswith("\n") else out + "\n"


def plugin_status(name: str, rel: str) -> str:
    """"ok", "differs" or "missing"."""
    text = (ROOT / rel).read_text(encoding="utf-8")
    r = region(text, name)
    if not r:
        return "missing"
    return "ok" if text[r[0]:r[1]] == block_text(name) else "differs"


def apply(name: str, rel: str) -> bool:
    """Put the block into one plugin. True when the file changed."""
    path = ROOT / rel
    text = path.read_text(encoding="utf-8")
    r = region(text, name)
    if not r:
        return False
    new = text[:r[0]] + block_text(name) + text[r[1]:]
    if new != text:
        path.write_text(new, encoding="utf-8", newline="\n")
        return True
    return False


def main(argv) -> int:
    check = "--check" in argv
    bad = 0
    for name, (_, plugins) in BLOCKS.items():
        for rel in plugins:
            st = plugin_status(name, rel)
            if check:
                if st != "ok":
                    bad += 1
                print(f"{st:8} {name:15} {rel}")
            elif st == "missing":
                print(f"missing  {name:15} {rel}  (add the two marker lines where it belongs, then run again)")
            elif apply(name, rel):
                print(f"updated  {name:15} {rel}")
    return 1 if check and bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
