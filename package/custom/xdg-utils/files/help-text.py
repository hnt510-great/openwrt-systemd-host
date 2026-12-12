"""Render DocBook text for upstream's generate-help-script.awk without xmlto."""

import sys
import xml.etree.ElementTree as ET
from pathlib import Path


def text(element):
    return " ".join("".join(element.itertext()).split())


def synopsis(element):
    if not len(element):
        return text(element)
    separator = " | " if element.tag == "group" else " "
    value = separator.join(map(synopsis, element))
    if element.tag in ("group", "arg"):
        choice = element.get("choice", "opt")
        if choice == "opt":
            value = f"[{value}]"
        elif choice == "req" and element.tag == "group":
            value = f"{{{value}}}"
    return value + ("..." if element.get("rep") == "repeat" else "")


scripts = Path(__file__).parent
for name in sys.argv[1:]:
    root = ET.parse(scripts / "desc" / f"{name}.xml")
    purpose = text(root.find("refnamediv/refpurpose"))
    lines = ["Name", "", f"{name} - {purpose}", "", "Synopsis", ""]
    lines.extend(map(synopsis, root.findall("refsynopsisdiv/cmdsynopsis")))
    for section in root.findall("refsect1"):
        lines.append("")
        lines.extend(text(node) for node in section)
    (scripts / f"{name}.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
