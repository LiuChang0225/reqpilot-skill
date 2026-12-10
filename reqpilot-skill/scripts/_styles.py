"""Shared constants: brand palette, typography, column profiles, status dictionary.

Single source of truth for every visual and structural decision.
`build_xlsx.py`, `make_template.py` and `make_sample.py` all import this module,
so the shipped template can never drift away from what the generator produces.

Brand reference (Schaeffler):
  primary  #00893D   text      #2C2C2C   secondary #646464
  bg       #FFFFFF   surface   #EBEBEB
  forest   #005E46   jade      #73B281   pigeon    #476E75
  apple    #A1C861   honey     #E9B300   chili     #CB0B15
"""

from openpyxl.styles import Alignment, Border, Font, PatternFill, Side

# ------------------------------------------------------------------ brand
BRAND = {
    "primary": "00893D",    # Schaeffler Green 100%
    "text": "2C2C2C",       # Soft Black
    "secondary": "646464",  # Carbon Gray 100%
    "bg": "FFFFFF",
    "surface": "EBEBEB",
    "forest": "005E46",     # dark green emphasis
    "jade": "73B281",       # softer green support
    "pigeon": "476E75",     # blue-gray accent
    "apple": "A1C861",      # positive / traffic-light
    "honey": "E9B300",      # warning / highlight
    "chili": "CB0B15",      # alert / risk
}

# Derived tints: brand colour mixed onto white (kept here so nobody hand-picks)
TINT = {
    "primary": "E6F3EB",    # primary @10%
    "forest": "E6EDEC",     # forest @10%
    "pigeon": "EDF0F1",     # pigeon @10%
    "honey": "FCF3D9",      # honey @15%
    "chili": "FAE6E7",      # chili @10%
    "apple": "F1F7E7",      # apple @15%
    "alt": "F5F5F5",        # surface @50%
}

# ---------------------------------------------------------------- typography
FONT_NAME = "Microsoft YaHei"
FONT_NAME_LATIN = "Arial"

TITLE_FONT = Font(name=FONT_NAME, size=20, bold=True, color=BRAND["primary"])
SUBTITLE_FONT = Font(name=FONT_NAME, size=10, color=BRAND["secondary"])

HEADER_FONT = Font(name=FONT_NAME, size=10, bold=True, color="FFFFFF")
HEADER_FILL = PatternFill("solid", fgColor=BRAND["primary"])

# Level 1 — chapter
L1_FONT = Font(name=FONT_NAME, size=10, bold=True, color=BRAND["forest"])
L1_FILL = PatternFill("solid", fgColor=TINT["primary"])

# Level 2 — original section
L2_FONT = Font(name=FONT_NAME, size=10, color=BRAND["text"])
# Level 3 — atomic split item
L3_FONT = Font(name=FONT_NAME, size=9, color=BRAND["secondary"])

ALT_FILL = PatternFill("solid", fgColor=TINT["alt"])
RULE_FILL = PatternFill("solid", fgColor=BRAND["primary"])

LINK_FONT = Font(name=FONT_NAME, size=9, color=BRAND["forest"], underline="single")
LINK_FILL = PatternFill()  # links stand out by colour only, keep the row fill
NOTE_FONT = Font(name=FONT_NAME, size=9, color=BRAND["secondary"])

THIN = Side(style="thin", color="D9D9D9")
BORDER_ALL = Border(left=THIN, right=THIN, top=THIN, bottom=THIN)

WRAP_TOP = Alignment(wrap_text=True, vertical="top", horizontal="left")
CENTER = Alignment(wrap_text=True, vertical="center", horizontal="center")
HEADER_ALIGN = Alignment(wrap_text=True, vertical="center", horizontal="center")

# ------------------------------------------------------------- status column
# The dictionary IS the contract: data validation list, conditional format
# colours and validator checks all read from here.
STATUS_OPTIONS = [
    "Compliant",
    "Partially compliant",
    "Non-compliant",
    "N/A",
    "TBD",
]

# (row fill, font colour) — pale brand tints so the column stays readable
STATUS_COLOURS = {
    "Compliant": (TINT["primary"], BRAND["forest"]),
    "Partially compliant": (TINT["honey"], "7A5C00"),
    "Non-compliant": (TINT["chili"], "B00A12"),
    "N/A": (BRAND["surface"], BRAND["secondary"]),
    "TBD": (TINT["pigeon"], BRAND["pigeon"]),
}

# ------------------------------------------------------------------ profiles
# key -> (header text written into row 1, width, alignment)
COLUMNS = {
    "no": ("No.", 6, CENTER),
    "section_no": ("Section No.", 12, CENTER),
    "title_en": ("Section Title", 34, WRAP_TOP),
    "title_zh": ("中文标题", 22, WRAP_TOP),
    "page": ("Page", 9, CENTER),
    "text_en": ("Original Requirement Text", 62, WRAP_TOP),
    "text_zh": ("中文翻译", 52, WRAP_TOP),
    "link": ("Link to Detail", 24, WRAP_TOP),
    "status": ("Compliance Status", 16, WRAP_TOP),
    "evidence": ("Evidence / Remarks", 28, WRAP_TOP),
    "locator": ("Source Locator", 18, WRAP_TOP),
    "owner": ("Owner / Due Date", 18, WRAP_TOP),
}

# Translation is a *decision*, not a default. Each profile fixes the column
# set; the workflow asks the user which one to use (see SKILL.md Step 2).
PROFILES = {
    # 原文为中文（或用户明确不需要翻译）
    "mono": ["no", "section_no", "title_en", "page", "text_en",
             "link", "status", "evidence", "locator"],
    # 默认：外文规范 → 中文标题 + 中文翻译
    "bilingual": ["no", "section_no", "title_en", "title_zh", "page",
                  "text_en", "text_zh", "link", "status", "evidence", "locator"],
    # 中文规范 → 英文标题 + 英文译文（列的位置相同，只是表头语言反向）
    "bilingual_rev": ["no", "section_no", "title_en", "title_zh", "page",
                      "text_en", "text_zh", "link", "status", "evidence", "locator"],
    # 需要责任人 / 整改期限的评审场景（外文 → 中文）
    "audit": ["no", "section_no", "title_en", "title_zh", "page",
              "text_en", "text_zh", "link", "status", "evidence", "locator", "owner"],
}

# Header text overrides per profile, so one column key can carry two meanings.
PROFILE_HEADERS = {
    "bilingual_rev": {
        "title_en": "Section Title (原文)",
        "title_zh": "English Title",
        "text_en": "Original Requirement Text",
        "text_zh": "English Translation",
    },
}

TRANSLATION_COLUMNS = ("title_zh", "text_zh")


def header_for(profile: str, key: str) -> str:
    """Header text for a column key under a given profile."""
    return PROFILE_HEADERS.get(profile, {}).get(key) or COLUMNS[key][0]


def profile_headers(profile: str) -> list[str]:
    return [header_for(profile, key) for key in PROFILES[profile]]


# ------------------------------------------------------------ sheet tab colours
TAB_COLOURS = {
    "Cover": BRAND["forest"],
    "Compliance Matrix": BRAND["primary"],
    "Table_Index": BRAND["jade"],
    "Figures": BRAND["jade"],
    "Change_History": BRAND["jade"],
}
TAB_DEFAULT = BRAND["pigeon"]

# ------------------------------------------------------------------- brand资产
LOGO_FILE = "assets/brand/schaeffler-logo.png"
LOGO_WIDTH_PX = 170          # Cover 上的显示宽度；原图 640px，等比缩放

# Hard limits enforced by validate_matrix.py
MAX_SHEET_NAME = 31
MAX_IMAGE_WIDTH_PX = 350
MAX_SHEETS_PER_WORKBOOK = 20  # above this, switch to a Table_Index + grouped sheets
