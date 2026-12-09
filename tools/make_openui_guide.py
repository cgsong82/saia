"""Write web/openui-guide.md, the openui-lang guide that SAIA gives agents (chat_view_guide tool).

The guide is generated from the component library inside web/openui-bundle.min.js, so it always matches the
renderer that draws the blocks. Run it again after replacing the bundle:

    python tools/make_openui_guide.py

Needs Playwright with Chromium (pip install playwright; python -m playwright install chromium).
"""
import json
from pathlib import Path

from playwright.sync_api import sync_playwright

WEB = Path(__file__).resolve().parent.parent / "web"

PREAMBLE = (
    "You are answering in a chat of this research assistant app. Answer in Markdown as usual. "
    "When a table, a chart, a few key figures, or a short choice for the person would be clearer as a screen, "
    "put that part in one fenced code block whose language is `openui-lang` (open it with ```openui-lang and close it with ```). "
    "The app draws the block inside the chat. Everything inside the block must follow the openui-lang rules below; "
    "everything outside the block is ordinary Markdown."
)
RULES = [
    "Use a block only where a screen helps. Keep explanations, caveats and sources in Markdown outside the block, or in the Card's sources.",
    "Write at most one or two blocks per answer. Each block is a complete program that starts with `root = Card(...)`.",
    "A clean layout is one Card: a CardHeader with the title and the unit, up to four key figures in an OverviewCardBlock, one or two charts, then a Table when exact values matter. Put measures with different units in separate charts.",
    "Choose the chart by the data: LineChart for a trend over time (years, months); BarChart to compare categories with short labels, such as regions (up to about twenty); HorizontalBarChart only for long labels and at most about ten categories; PieChart only for shares of one whole.",
    "In tables, give numbers as numbers, not text, so the app can align them and add thousands separators. Give years and codes as text.",
    "Use only numbers you actually retrieved or computed in this task. Put units in the header, axis labels or column labels.",
    "Do not use Image, ImageBlock, ImageGallery, ImageText, ImageTextLarge, VisualCardBlock or any image URL: the app may have no internet access.",
    "Buttons, FollowUpItem and form buttons send their text (and the form values) to you as the person's next message. Use them only for real next steps or choices.",
    "The block is a view inside the chat, not a saved result. Results the person keeps (documents, slides, spreadsheets, data) still go to files in the results folder.",
    "Write labels and text in the language of the conversation.",
]

page = """<!doctype html><html><head><meta charset="utf-8"></head><body><script src="openui-bundle.min.js"></script></body></html>"""
tmp = WEB / "_guide_probe.html"
tmp.write_text(page, encoding="utf-8")
try:
    with sync_playwright() as p:
        b = p.chromium.launch()
        pg = b.new_page()
        pg.goto(tmp.as_uri())
        text = pg.evaluate("o => window.__OpenUI.openuiChatLibrary.prompt(o)", {"preamble": PREAMBLE, "additionalRules": RULES})
        b.close()
finally:
    tmp.unlink()
version = json.loads((WEB / "openui-version.json").read_text(encoding="utf-8"))["browser_bundle"]
(WEB / "openui-guide.md").write_text(f"<!-- generated from @openuidev/browser-bundle {version} by tools/make_openui_guide.py -->\n" + text + "\n", encoding="utf-8")
print("openui-guide.md:", len(text), "characters")
