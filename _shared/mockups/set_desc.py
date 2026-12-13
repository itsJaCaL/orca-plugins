"""Replace everything above '## 🧩 More from' in a plugin's DESCRIPTION.md with new text."""
import sys
folder, new_path = sys.argv[1], sys.argv[2]
p = folder + "/DESCRIPTION.md"
s = open(p, encoding="utf-8").read()
new = open(new_path, encoding="utf-8").read().replace("{IMG}", "https://raw.githubusercontent.com/itsJaCaL/orca-plugins/main/" + folder.replace(" ", "%20") + "/branding/")
open(p, "w", encoding="utf-8").write(new.rstrip() + "\n\n---\n\n" + s[s.index("## 🧩 More from"):])
