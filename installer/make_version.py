"""Read APP_VERSION from saia.py and write the version resource for PyInstaller.

Usage: python installer/make_version.py OUT_FILE [APP_NAME]
APP_NAME (default SAIA) is the product name of an app built on SAIA, such as KIRA.
Prints the version so the workflow can pass it on to the installer build.
"""
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
version = re.search(r'^APP_VERSION = "([0-9]+\.[0-9]+\.[0-9]+)"', (ROOT / "saia.py").read_text(encoding="utf-8"), re.M).group(1)
nums = tuple(int(x) for x in version.split(".")) + (0,)
name = sys.argv[2] if len(sys.argv) > 2 else "SAIA"

TEXT = f"""VSVersionInfo(
  ffi=FixedFileInfo(filevers={nums}, prodvers={nums}, mask=0x3f, flags=0x0, OS=0x40004, fileType=0x1, subtype=0x0, date=(0, 0)),
  kids=[
    StringFileInfo([StringTable('040904B0', [
      StringStruct('CompanyName', 'cgsong82'),
      StringStruct('FileDescription', '{name}'),
      StringStruct('FileVersion', '{version}'),
      StringStruct('InternalName', '{name}'),
      StringStruct('LegalCopyright', 'Copyright 2026 cgsong82. Apache License 2.0.'),
      StringStruct('OriginalFilename', '{name}.exe'),
      StringStruct('ProductName', '{name}'),
      StringStruct('ProductVersion', '{version}')])]),
    VarFileInfo([VarStruct('Translation', [1033, 1200])])
  ]
)
"""

if len(sys.argv) > 1:
    out = Path(sys.argv[1])
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(TEXT, encoding="utf-8")
print(version)
