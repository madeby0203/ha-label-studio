"""Render DYMO labels to 1-bit Pillow images."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from functools import lru_cache
import os
from pathlib import Path
import re
from typing import Iterable

from PIL import Image, ImageDraw, ImageFont, ImageOps
import pyphen
import qrcode


DPI = 300


def mm(value: float) -> int:
    return round(value / 25.4 * DPI)


@dataclass(frozen=True)
class LabelSize:
    """A DYMO label, sized in points as DYMO's CUPS driver defines it.

    ``across`` runs along the print head and ``along`` in the feed direction.
    The label is designed in landscape: its long side is horizontal.
    """

    id: str
    description: str
    across: float
    along: float
    # The page size keyword in DYMO's driver, used for the network printer.
    ppd: str

    @property
    def feeds_along_width(self) -> bool:
        """True when the long side runs through the printer, so the image must be rotated."""
        return self.along > self.across

    @property
    def pixels(self) -> tuple[int, int]:
        long, short = max(self.across, self.along), min(self.across, self.along)
        return round(long / 72 * DPI), round(short / 72 * DPI)

    @property
    def millimetres(self) -> tuple[float, float]:
        return tuple(round(max(value, 0) / 72 * 25.4, 1) for value in (max(self.across, self.along), min(self.across, self.along)))

    @property
    def name(self) -> str:
        width, height = self.millimetres
        return f"{self.id.split('-')[0]} {self.description} ({width:g} × {height:g} mm)"


# Every label DYMO's LabelWriter 400 driver knows, generated from its PPD (lw400.ppd);
# duplicate aliases, continuous tape and banners are left out.
LABEL_SIZES = {size.id: size for size in (
    LabelSize("11351", "Jewelry Label", 153.6, 63.12, "w154h64"),
    LabelSize("11352", "Return Address Int", 72, 153.12, "w72h154"),
    LabelSize("11353", "Multi-Purpose", 72, 72, "w72h72"),
    LabelSize("11354", "Multi-Purpose", 162, 90, "w162h90"),
    LabelSize("11355", "Multi-Purpose", 54, 144, "w54h144"),
    LabelSize("11356", "White Name badge", 117.12, 252, "w118h252"),
    LabelSize("14681", "CD/DVD Label", 166.32, 187.2, "w167h188"),
    LabelSize("30252", "Address", 78.96, 252, "w79h252"),
    LabelSize("30253", "Address (2 up)", 166.32, 252, "w167h252"),
    LabelSize("30256", "Shipping", 166.56, 288, "w167h288"),
    LabelSize("30258", "Diskette", 153.12, 198, "w154h198"),
    LabelSize("30277", "File Folder (2 up)", 81.12, 247.44, "w82h248"),
    LabelSize("30299", "Jewelry Label (2 up)", 153.6, 63.12, "w154h64.1"),
    LabelSize("30320", "Address", 78.96, 252, "w79h252.1"),
    LabelSize("30321", "Large Address", 101.28, 251.04, "w102h252"),
    LabelSize("30323", "Shipping", 153.12, 285.84, "w154h286"),
    LabelSize("30324", "Diskette", 153.12, 198, "w154h198.1"),
    LabelSize("30325", "Video Spine", 54, 423.12, "w54h424"),
    LabelSize("30326", "Video Top", 130.56, 220.56, "w131h221"),
    LabelSize("30327", "File Folder", 56.4, 247.44, "w57h248"),
    LabelSize("30330", "Return Address", 54, 144, "w54h144.1"),
    LabelSize("30332", "1 in x 1 in", 72, 72, "w72h72.1"),
    LabelSize("30333", "1/2 in x 1 in (2 up)", 72, 72, "w72h72.2"),
    LabelSize("30334", "2-1/4 in x 1-1/4 in", 162, 90, "w162h90.1"),
    LabelSize("30335", "1/2 in x 1/2 in (4 up)", 72.96, 85.44, "w73h86"),
    LabelSize("30336", "1 in x 2-1/8 in", 72, 153.12, "w72h154.1"),
    LabelSize("30337", "Audio Cassette", 117.12, 252, "w118h252.1"),
    LabelSize("30339", "8mm Video (2 up)", 54, 202.56, "w54h203"),
    LabelSize("30345", "3/4 in x 2-1/2 in", 54, 180, "w54h180"),
    LabelSize("30346", "1/2 in x 1-7/8 in", 36, 135.12, "w36h136"),
    LabelSize("30347", "1 in x 1-1/2 in", 72, 108, "w72h108"),
    LabelSize("30348", "9/10 in x 1-1/4 in", 64.8, 90, "w65h90"),
    LabelSize("30364", "Name Badge Label", 166.56, 288, "w167h288.1"),
    LabelSize("30365", "Name Badge Card", 167.04, 252, "w168h252"),
    LabelSize("30370", "Zip Disk", 144, 168.72, "w144h169"),
    LabelSize("30373", "Price Tag Label", 70.32, 144, "w71h144"),
    LabelSize("30374", "Appointment Card", 144, 252, "w144h252"),
    LabelSize("30376", "Hanging File Insert", 79.2, 144, "w80h144"),
    LabelSize("30383", "PC Postage 3-Part", 162, 504, "w162h504"),
    LabelSize("30384", "PC Postage 2-Part", 166.56, 540, "w167h540"),
    LabelSize("30387", "PC Postage EPS", 166.56, 756, "w167h756"),
    LabelSize("30854", "CD Label", 166.32, 187.2, "w167h188.1"),
    LabelSize("30856", "Badge Card Label", 175.44, 291.6, "w176h292"),
    LabelSize("30857", "Badge Label", 166.56, 288, "w167h288.2"),
    LabelSize("30886", "CD Label", 111.36, 126, "w112h126"),
    LabelSize("99010", "Standard Address", 78.96, 252, "w79h252.2"),
    LabelSize("99012", "Large Address", 101.28, 251.04, "w102h252.1"),
    LabelSize("99014-name-badge-label", "Name Badge Label", 153.12, 285.84, "w154h286.1"),
    LabelSize("99014-shipping", "Shipping", 153.12, 285.84, "w154h286.2"),
    LabelSize("99015", "Diskette", 153.12, 198, "w154h198.2"),
    LabelSize("99016-video-spine", "Video Spine", 62.4, 418.56, "w63h419"),
    LabelSize("99016-video-top", "Video Top", 138.96, 220.56, "w139h221"),
    LabelSize("99017", "Suspension File", 36, 144, "w36h144"),
    LabelSize("99018", "Small Lever Arch", 107.76, 538.56, "w108h539"),
    LabelSize("99019", "Large Lever Arch", 166.56, 538.56, "w167h539"),
)}
DEFAULT_LABEL_SIZE = "11354"
# Label sizes offered on the main screen and to network clients until the user picks favourites.
DEFAULT_FAVORITES = ("11354", "99010")

# Default blank border kept around the icon, QR code and text, in mm.
MARGIN_MM = 2.5
# Default space between the icon, the text block and the QR code, in mm.
GAP_MM = 2.0
MAX_SPACING_MM = 10.0
MARGIN = mm(MARGIN_MM)
MIN_TEXT_SIZE = 14
DATE_SCALE = 0.6
# strftime pattern -> example shown in the web UI.
DATE_FORMATS = {
    "%d-%m-%Y": "29-09-2026",
    "%d/%m/%Y": "29/09/2026",
    "%Y-%m-%d": "2026-09-29",
    "%d %b %Y": "29 Sep 2026",
    "%a %d %b": "Tue 29 Sep",
}
DEFAULT_DATE_FORMAT = "%d-%m-%Y"
PARAGRAPH_SPACING = 0.3
# With automatic text size, words are hyphenated rather than shrinking the text
# below this fraction of the text box height.
HYPHENATE_BELOW = 0.2
MIN_ICON_SIZE = 20
IMAGE_POSITIONS = ("left", "right", "top", "bottom")
HYPHENATION_LANGUAGES = {"nl_NL": "Nederlands", "en_US": "English", "de_DE": "Deutsch", "fr": "Français"}
DEFAULT_LANGUAGE = "nl_NL"


@dataclass(frozen=True)
class FontFamily:
    name: str
    regular: str
    bold: str


FONT_FAMILIES = {
    "roboto": FontFamily("Roboto", "Roboto-Regular.ttf", "Roboto-Bold.ttf"),
    "roboto-condensed": FontFamily("Roboto Condensed", "RobotoCondensed-Regular.ttf", "RobotoCondensed-Bold.ttf"),
    "dejavu-sans": FontFamily("DejaVu Sans", "DejaVuSans.ttf", "DejaVuSans-Bold.ttf"),
    "dejavu-serif": FontFamily("DejaVu Serif", "DejaVuSerif.ttf", "DejaVuSerif-Bold.ttf"),
    "dejavu-mono": FontFamily("DejaVu Sans Mono", "DejaVuSansMono.ttf", "DejaVuSansMono-Bold.ttf"),
}
DEFAULT_FONT = "roboto"

MDI_CSS = "materialdesignicons.css"
MDI_FONT = "materialdesignicons-webfont.ttf"
EMOJI_FONT = "NotoColorEmoji.ttf"
# Noto Color Emoji is a bitmap font that only loads at this size.
EMOJI_FONT_SIZE = 109

# A starting set for the icon picker; any other MDI name works as well.
HOME_ICONS = (
    "fridge", "fridge-outline", "stove", "microwave", "dishwasher", "washing-machine", "tumble-dryer",
    "coffee", "kettle", "food-apple", "food-drumstick", "cheese", "bread-slice", "egg", "fish", "carrot",
    "bottle-wine", "glass-mug-variant", "baby-bottle", "silverware-fork-knife", "snowflake", "fire",
    "spray-bottle", "broom", "trash-can", "recycle", "shower", "toilet", "toothbrush", "bed", "sofa",
    "lamp", "lightbulb", "power-plug", "battery", "flash", "fuse", "router-wireless", "television",
    "remote", "cable-data", "key", "lock", "door", "garage", "home", "tools", "hammer", "screwdriver",
    "wrench", "toolbox", "tape-measure", "paint-roller", "flower", "sprout", "watering-can", "leaf",
    "dog", "cat", "paw", "pill", "medical-bag", "hanger", "tshirt-crew", "shoe-sneaker", "gift",
    "package-variant-closed", "archive", "file-cabinet", "folder", "book-open-variant", "calendar",
    "alert", "check-circle", "information", "thermometer", "water", "car", "bike",
)

_FONT_ROOTS = [Path(entry) for entry in os.environ.get("FONT_DIRS", "").split(os.pathsep) if entry] + [
    Path("/usr/share/fonts"),
    Path("/usr/share/mdi"),
    Path(__file__).parent / "fonts",
]


@lru_cache(maxsize=None)
def find_font_file(name: str) -> Path | None:
    for root in _FONT_ROOTS:
        if root.is_dir():
            for match in root.rglob(name):
                return match
    return None


def available_fonts() -> dict[str, str]:
    fonts = {key: family.name for key, family in FONT_FAMILIES.items() if find_font_file(family.bold) or find_font_file(family.regular)}
    return fonts or {DEFAULT_FONT: "Default"}


@lru_cache(maxsize=512)
def _text_font(family: str, bold: bool, size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    chosen = FONT_FAMILIES.get(family, FONT_FAMILIES[DEFAULT_FONT])
    candidates = [chosen.bold, chosen.regular] if bold else [chosen.regular, chosen.bold]
    # Fall back to any installed family before Pillow's built-in font.
    candidates += [other.bold if bold else other.regular for other in FONT_FAMILIES.values()]
    for name in candidates:
        path = find_font_file(name)
        if path:
            return ImageFont.truetype(str(path), size)
    return ImageFont.load_default(size)


@lru_cache(maxsize=1)
def mdi_icons() -> dict[str, int]:
    """Map MDI icon names to their code points, read from the webfont's CSS."""
    css = find_font_file(MDI_CSS)
    if not css:
        return {}
    pattern = r'\.mdi-([a-z0-9-]+)::before\s*\{\s*content:\s*"\\([0-9A-Fa-f]+)"'
    return {name: int(code, 16) for name, code in re.findall(pattern, css.read_text())}


def home_icons() -> list[str]:
    icons = mdi_icons()
    return [name for name in HOME_ICONS if name in icons]


def _fit_into_square(tile: Image.Image, size: int) -> Image.Image:
    """Scale a greyscale tile to fit a size x size white square, centred."""
    scale = min(size / tile.width, size / tile.height)
    tile = tile.resize((max(1, round(tile.width * scale)), max(1, round(tile.height * scale))), Image.Resampling.LANCZOS)
    square = Image.new("L", (size, size), 255)
    square.paste(tile, ((size - tile.width) // 2, (size - tile.height) // 2))
    return square


def _glyph_tile(text: str, font: ImageFont.ImageFont, size: int) -> Image.Image | None:
    canvas = Image.new("L", (size * 2, size * 2), 255)
    ImageDraw.Draw(canvas).text((size, size), text, font=font, fill=0, anchor="mm")
    bbox = ImageOps.invert(canvas).getbbox()
    if not bbox:
        return None
    return _fit_into_square(canvas.crop(bbox), size).point(lambda value: 0 if value < 128 else 255).convert("1")


def _emoji_tile(text: str, size: int) -> Image.Image | None:
    path = find_font_file(EMOJI_FONT)
    if not path:
        return None
    try:
        font = ImageFont.truetype(str(path), EMOJI_FONT_SIZE)
    except OSError:
        return None
    canvas = Image.new("RGBA", (EMOJI_FONT_SIZE * 3, EMOJI_FONT_SIZE * 3), (255, 255, 255, 0))
    ImageDraw.Draw(canvas).text((canvas.width // 2, canvas.height // 2), text, font=font, anchor="mm", embedded_color=True)
    bbox = canvas.getbbox()
    if not bbox:
        return None
    glyph = canvas.crop(bbox)
    flat = Image.new("RGBA", glyph.size, "white")
    flat.alpha_composite(glyph)
    # Stretch the emoji's colours over the full grey range so pale parts still show once dithered.
    grey = ImageOps.autocontrast(flat.convert("L"), cutoff=1)
    return _fit_into_square(grey, size).convert("1", dither=Image.Dither.FLOYDSTEINBERG)


def icon_tile(icon: str, size: int) -> Image.Image:
    """Render an ``mdi:name`` icon or an emoji as a size x size 1-bit image."""
    icon = icon.strip()
    if icon.lower().startswith("mdi:"):
        name = icon[4:].strip().lower()
        code = mdi_icons().get(name)
        font_path = find_font_file(MDI_FONT)
        if code is None or font_path is None:
            raise ValueError(f"Unknown icon: {icon}")
        tile = _glyph_tile(chr(code), ImageFont.truetype(str(font_path), size), size)
    else:
        tile = _emoji_tile(icon, size) or _glyph_tile(icon, _text_font(DEFAULT_FONT, True, size), size)
    if tile is None:
        raise ValueError(f"Cannot draw icon: {icon}")
    return tile


def _qr_tile(value: str, size: int) -> Image.Image:
    qr = qrcode.QRCode(version=None, error_correction=qrcode.constants.ERROR_CORRECT_M, box_size=1, border=0)
    qr.add_data(value)
    qr.make(fit=True)
    code = qr.make_image(fill_color="black", back_color="white").get_image().convert("1")
    # Whole-pixel modules keep the code sharp enough to scan.
    module = max(1, size // code.width)
    code = code.resize((code.width * module, code.height * module), Image.Resampling.NEAREST)
    tile = Image.new("1", (size, size), 1)
    tile.paste(code, ((size - code.width) // 2, (size - code.height) // 2))
    return tile


def _line_height(font: ImageFont.ImageFont) -> int:
    ascent, descent = font.getmetrics()
    return ascent + descent


@lru_cache(maxsize=None)
def _hyphenator(language: str) -> pyphen.Pyphen:
    return pyphen.Pyphen(lang=language if language in HYPHENATION_LANGUAGES else DEFAULT_LANGUAGE)


def _split_word(word: str, font: ImageFont.ImageFont, room: float, language: str) -> tuple[str, str] | None:
    """Split a word at the last syllable break whose first part, plus a hyphen, fits in ``room``."""
    points = set(_hyphenator(language).positions(word))
    # Words that already contain a hyphen can break right after it.
    points |= {index + 1 for index, char in enumerate(word[:-1]) if char == "-"}
    for point in sorted(points, reverse=True):
        head = word[:point] if word[point - 1] == "-" else word[:point] + "-"
        if font.getlength(head) <= room:
            return head, word[point:]
    return None


def _force_split(word: str, font: ImageFont.ImageFont, width: int) -> tuple[str, str]:
    """Split at the last letter that fits, for words without a usable syllable break."""
    cut = len(word) - 1
    while cut > 1 and font.getlength(word[:cut] + "-") > width:
        cut -= 1
    return word[:cut] + "-", word[cut:]


def _wrap(text: str, font: ImageFont.ImageFont, width: int, hyphenate: bool, language: str) -> list[str]:
    lines: list[str] = []
    current = ""
    for word in text.split():
        candidate = f"{current} {word}" if current else word
        if font.getlength(candidate) <= width:
            current = candidate
            continue
        if hyphenate and font.getlength(word) > width:
            # Start a word that is too long for any line on the current one, then hyphenate the rest.
            split = _split_word(word, font, width - font.getlength(current + " "), language) if current else None
            if split:
                lines.append(f"{current} {split[0]}")
                word = split[1]
            elif current:
                lines.append(current)
            while font.getlength(word) > width and len(word) > 1:
                head, word = _split_word(word, font, width, language) or _force_split(word, font, width)
                lines.append(head)
            current = word
            continue
        if current:
            lines.append(current)
        current = word
    if current:
        lines.append(current)
    return lines


def _ellipsize(text: str, font: ImageFont.ImageFont, width: int) -> str:
    while text and font.getlength(text + "…") > width:
        text = text[:-1]
    return text.rstrip() + "…"


@dataclass(frozen=True)
class Line:
    text: str
    font: ImageFont.ImageFont
    # Extra space above the first line of each new paragraph.
    space_before: int = 0

    @property
    def height(self) -> int:
        return self.space_before + _line_height(self.font)


@dataclass(frozen=True)
class TextStyle:
    family: str = DEFAULT_FONT
    bold: bool = True
    language: str = DEFAULT_LANGUAGE


def _set_text(paragraphs: list[tuple[str, float]], size: int, width: int, style: TextStyle, hyphenate: bool) -> list[Line]:
    lines: list[Line] = []
    for text, scale in paragraphs:
        font = _text_font(style.family, style.bold, max(MIN_TEXT_SIZE, round(size * scale)))
        space = round(_line_height(font) * PARAGRAPH_SPACING) if lines else 0
        for index, line in enumerate(_wrap(text, font, width, hyphenate, style.language)):
            lines.append(Line(line, font, space if index == 0 else 0))
    return lines


def _fits(lines: list[Line], width: int, height: int) -> bool:
    return sum(line.height for line in lines) <= height and all(line.font.getlength(line.text) <= width for line in lines)


def _largest_fit(paragraphs, width: int, height: int, style: TextStyle, hyphenate: bool, cap: int) -> tuple[int, list[Line]] | None:
    low = MIN_TEXT_SIZE
    best = _set_text(paragraphs, low, width, style, hyphenate)
    if not _fits(best, width, height):
        return None
    high = max(low, cap)
    while low < high:
        middle = (low + high + 1) // 2
        lines = _set_text(paragraphs, middle, width, style, hyphenate)
        if _fits(lines, width, height):
            low, best = middle, lines
        else:
            high = middle - 1
    return low, best


def _layout_text(paragraphs: list[tuple[str, float]], width: int, height: int, style: TextStyle, size: int | None = None) -> list[Line]:
    """Set the text as large as fits, up to ``size`` pixels when given.

    Words stay whole unless that would make the text smaller than the requested
    size (or, sized automatically, than a fifth of the box height); then long
    words are hyphenated when that allows larger text.
    """
    cap = max(MIN_TEXT_SIZE, min(height, size or height))
    comfortable = cap if size else max(MIN_TEXT_SIZE, round(height * HYPHENATE_BELOW))
    whole = _largest_fit(paragraphs, width, height, style, False, cap)
    if whole and whole[0] >= min(comfortable, cap):
        return whole[1]
    hyphenated = _largest_fit(paragraphs, width, height, style, True, cap)
    options = [option for option in (whole, hyphenated) if option]
    if options:
        # max() keeps the first of equal sizes, so whole words win ties.
        return max(options, key=lambda option: option[0])[1]
    # Even the smallest size overflows: keep what fits and mark the cut.
    kept: list[Line] = []
    used = 0
    for line in _set_text(paragraphs, MIN_TEXT_SIZE, width, style, True):
        if used + line.height > height:
            break
        kept.append(line)
        used += line.height
    if kept:
        last = kept[-1]
        kept[-1] = Line(_ellipsize(last.text, last.font, width), last.font, last.space_before)
    return kept


def _text_tile(lines: list[Line], width: int, height: int, align: str, y: int | None = None) -> Image.Image:
    """Draw the lines in a box, vertically centred unless a top offset ``y`` is given."""
    tile = Image.new("1", (width, height), 1)
    draw = ImageDraw.Draw(tile)
    if y is None:
        y = (height - sum(line.height for line in lines)) // 2
    for line in lines:
        y += line.space_before
        free = width - line.font.getlength(line.text)
        x = {"center": free / 2, "right": free}.get(align, 0)
        draw.text((x, y), line.text, font=line.font, fill=0, anchor="la")
        y += _line_height(line.font)
    return tile


def render_label(
    *,
    lines: Iterable[str],
    label_size: str = DEFAULT_LABEL_SIZE,
    icon: str | None = None,
    emoji: str | None = None,
    date_text: str | None = None,
    qr_text: str | None = None,
    font: str = DEFAULT_FONT,
    bold: bool = True,
    align: str = "left",
    text_size: float | None = None,
    icon_size: int = 100,
    language: str = DEFAULT_LANGUAGE,
    icon_margin: float = MARGIN_MM,
    text_margin: float = MARGIN_MM,
    gap: float = GAP_MM,
    image_position: str = "left",
) -> Image.Image:
    """Render a label at 300 DPI as a Pillow mode-1 image.

    ``text_size`` is the preferred font size in points (automatic when empty) and
    ``icon_size`` a percentage of the largest icon that fits. ``icon_margin``
    (around the icon and QR code), ``text_margin`` (around the text) and ``gap``
    (between them) are in mm. A label shows either an icon or, without one, a QR
    code, placed at ``image_position`` (left, right, top or bottom) relative to the text.
    """
    try:
        width, height = LABEL_SIZES[label_size].pixels
    except KeyError as exc:
        raise ValueError(f"Unknown label size: {label_size}") from exc

    image = Image.new("1", (width, height), 1)
    paragraphs = [(str(line).strip(), 1.0) for line in lines if line is not None and str(line).strip()]
    if date_text:
        paragraphs.append((str(date_text), DATE_SCALE if paragraphs else 1.0))
    icon = (icon or emoji or "").strip()
    qr_text = "" if icon else (qr_text or "").strip()

    icon_margin, text_margin, gap = (mm(max(0.0, min(MAX_SPACING_MM, value))) for value in (icon_margin, text_margin, gap))
    left, top, right, bottom = text_margin, text_margin, width - text_margin, height - text_margin

    # A label has one image: an icon, or else a QR code. Alone it fills the label; next to
    # text it takes a square beside it (left/right) or above/below it (top/bottom).
    if icon or qr_text:
        position = image_position if image_position in IMAGE_POSITIONS else "left"
        area_width, area_height = width - 2 * icon_margin, height - 2 * icon_margin
        if not paragraphs:
            side = min(area_width, area_height)
        elif position in ("left", "right"):
            side = min(area_height, round(area_width * 0.38))
        else:
            side = min(area_width, round(area_height * 0.5))
        side = max(MIN_ICON_SIZE, round(side * max(10, min(100, icon_size)) / 100))
        tile = icon_tile(icon, side) if icon else _qr_tile(qr_text, side)
        # Beside the text the image is centred vertically; above or below it, it follows the text alignment.
        x = {"left": icon_margin, "right": width - icon_margin - side}.get(align if position in ("top", "bottom") else "", (width - side) // 2)
        y = (height - side) // 2
        if not paragraphs:
            x = (width - side) // 2
        elif position == "left":
            x = icon_margin
            left = max(left, x + side + gap)
        elif position == "right":
            x = width - icon_margin - side
            right = min(right, x - gap)
        elif position == "top":
            y = icon_margin
            top = max(top, y + side + gap)
        else:
            y = height - icon_margin - side
            bottom = min(bottom, y - gap)

    box_width, box_height = right - left, bottom - top
    text_y = None
    if paragraphs and box_width > MIN_TEXT_SIZE and box_height > MIN_TEXT_SIZE:
        style = TextStyle(font, bold, language)
        size = round(text_size / 72 * DPI) if text_size else None
        text = _layout_text(paragraphs, box_width, box_height, style, size)
        if (icon or qr_text) and position in ("top", "bottom"):
            # Keep the text against the image and centre the two together on the label.
            shift = (box_height - sum(line.height for line in text)) // 2
            text_y = 0 if position == "top" else box_height - sum(line.height for line in text)
            y, text_y = (y + shift, shift) if position == "top" else (y - shift, text_y - shift)
        image.paste(_text_tile(text, box_width, box_height, align, text_y), (left, top))
    if icon or qr_text:
        image.paste(tile, (x, y))
    return image


def shift_image(image: Image.Image, x_mm: float = 0, y_mm: float = 0) -> Image.Image:
    """Move a label's content by x/y mm (positive: right/down); what moves off the label is lost."""
    dx, dy = mm(x_mm), mm(y_mm)
    if not dx and not dy:
        return image
    shifted = Image.new(image.mode, image.size, 1)
    shifted.paste(image, (dx, dy))
    return shifted


def format_date(value, date_format: str | None = None) -> str | None:
    """Turn ``today``/``true``, an ISO date or free text into the text printed on the label."""
    if value is None or value is False or str(value).strip() == "":
        return None
    if value is True or str(value).strip().lower() == "today":
        day = date.today()
    else:
        try:
            day = date.fromisoformat(str(value).strip())
        except ValueError:
            return str(value)
    return day.strftime(date_format if date_format in DATE_FORMATS else DEFAULT_DATE_FORMAT)


# The tagged layout: a tag such as LOCATION or ITEM, a large title, a line saying where, a boxed
# code bottom left and a QR code bottom right. Measured in dots at 300 dpi on a 57 x 32 mm label
# and scaled for other sizes.
TAG_STYLES = ("filled", "outline")
# As in Homebase: the title in Bricolage Grotesque Bold, the rest in Figtree (both SIL Open Font
# License, bundled in fonts/); Roboto if they're missing.
TITLE_FONTS = ("BricolageGrotesque-Bold.ttf", "Roboto-Black.ttf", "Roboto-Bold.ttf", "DejaVuSans-Bold.ttf")
_TAGGED_BASE = (675, 375)


def _font_file(*names: str, size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    for name in names:
        path = find_font_file(name)
        if path:
            return ImageFont.truetype(str(path), size)
    return ImageFont.load_default(size)


def _spaced_width(text: str, font: ImageFont.ImageFont, spacing: int) -> int:
    return round(sum(font.getlength(c) for c in text) + spacing * max(0, len(text) - 1))


def _draw_spaced(draw: ImageDraw.ImageDraw, xy: tuple[int, int], text: str, font, spacing: int, fill: int) -> None:
    x, y = xy
    for char in text:
        draw.text((x, y), char, font=font, fill=fill, anchor="lm")
        x += font.getlength(char) + spacing


def render_tagged(
    *,
    title: str,
    subtitle: str = "",
    code: str = "",
    qr_text: str = "",
    tag: str = "",
    tag_style: str = "filled",
    invert: bool = False,
    label_size: str = DEFAULT_LABEL_SIZE,
) -> Image.Image:
    """The tagged layout, black on white, or white on black when inverted."""
    size = LABEL_SIZES.get(label_size)
    if size is None:
        raise ValueError(f"Unknown label size: {label_size}")
    width, height = size.pixels
    scale = min(width / _TAGGED_BASE[0], height / _TAGGED_BASE[1])

    def px(value: float) -> int:
        return max(1, round(value * scale))

    ink, paper = (255, 0) if invert else (0, 255)  # mode "1": 0 is black, 255 white
    image = Image.new("1", (width, height), paper)
    draw = ImageDraw.Draw(image)
    margin_x, margin_y = px(28), px(24)
    gap = px(10)

    # Bottom right: the QR code, on a white tile when inverted so it still scans.
    qr_side = px(168) if qr_text else 0
    qr_left = width - margin_x - qr_side
    qr_top = height - margin_y - qr_side
    if qr_text:
        if invert:
            pad = px(12)
            draw.rounded_rectangle((qr_left - pad, qr_top - pad, width - margin_x + pad, height - margin_y + pad), radius=px(10), fill=255)
        image.paste(_qr_tile(qr_text, qr_side), (qr_left, qr_top))

    # Bottom left: the code in a rounded box.
    code_top = height - margin_y
    if code:
        code_font = _font_file("DejaVuSansMono-Bold.ttf", "DejaVuSansMono.ttf", size=px(30))
        box_h = px(48)
        code_top = height - margin_y - box_h
        room = (qr_left - gap * 2 if qr_text else width - margin_x) - margin_x
        text = code if code_font.getlength(code) <= room - px(36) else _ellipsize(code, code_font, room - px(36))
        box_w = round(code_font.getlength(text)) + px(36)
        draw.rounded_rectangle((margin_x, code_top, margin_x + box_w, code_top + box_h), radius=px(10), outline=ink, width=px(4))
        draw.text((margin_x + box_w / 2, code_top + box_h / 2), text, font=code_font, fill=ink, anchor="mm")

    # Top left: the tag, filled or outlined.
    y = margin_y
    if tag:
        tag_font = _font_file("Figtree-Bold.ttf", "Roboto-Bold.ttf", "DejaVuSans-Bold.ttf", size=px(22))
        spacing = px(2)
        tag_text = tag.upper()
        tag_h, pad_x = px(34), px(19)
        tag_w = _spaced_width(tag_text, tag_font, spacing) + 2 * pad_x
        box = (margin_x, y, margin_x + tag_w, y + tag_h)
        if tag_style == "outline":
            draw.rounded_rectangle(box, radius=tag_h // 2, outline=ink, width=px(3))
            fill = ink
        else:
            draw.rounded_rectangle(box, radius=tag_h // 2, fill=ink)
            fill = paper
        _draw_spaced(draw, (margin_x + pad_x, y + tag_h // 2), tag_text, tag_font, spacing, fill)
        y += tag_h + px(6)

    sub_font = _font_file("Figtree-SemiBold.ttf", "Roboto-Medium.ttf", "DejaVuSans.ttf", size=px(24))
    sub_h = _line_height(sub_font) if subtitle else 0
    title_width = width - 2 * margin_x
    # The title as large as fits above the QR code, lines set tight as in a headline;
    # "Box 2 · Camping gear" always breaks after the dot: the name, then what's in it.
    # Clear of the QR code, and of the white tile around it when inverted.
    title_room = (qr_top - (px(12) if invert else 0) - px(6) if qr_text else code_top) - y
    head, dot, tail = title.partition(" · ")
    pitch = 0.92
    lines: list[str] = []
    font = _font_file(*TITLE_FONTS, size=MIN_TEXT_SIZE)
    for size in range(px(72), MIN_TEXT_SIZE - 1, -2):
        font = _font_file(*TITLE_FONTS, size=size)
        lines = _wrap(title, font, title_width, False, DEFAULT_LANGUAGE)
        if dot and tail:
            parts = [f"{head} ·", tail]
            if all(font.getlength(part) <= title_width for part in parts):
                lines = parts
        height_used = round(len(lines) * size * pitch)
        fits = all(font.getlength(line) <= title_width for line in lines)
        if fits and height_used <= title_room and y + height_used + px(14) + sub_h <= code_top - px(6):
            break
    else:
        lines = _wrap(title, font, title_width, True, DEFAULT_LANGUAGE)[:2]
    for text in lines:
        y += round(font.size * pitch)
        draw.text((margin_x, y), text, font=font, fill=ink, anchor="ls")
    if subtitle:
        sub_top = y + px(14)
        room = (qr_left - gap if qr_text and sub_top + sub_h > qr_top - px(12) else width - margin_x) - margin_x
        text = subtitle if sub_font.getlength(subtitle) <= room else _ellipsize(subtitle, sub_font, room)
        draw.text((margin_x, sub_top), text, font=sub_font, fill=ink, anchor="la")
    return image


# The Christmas layout: a name, made as large as fits, with an optional "from" line below it,
# framed by one of a few drawn designs. Meant for gift tags: type a
# list of names and print one label each.
CHRISTMAS_DESIGNS = {
    "holly": "Gift tag with holly",
    "snow": "Snowflakes",
    "tree": "Christmas tree",
    "bauble": "Bauble",
    "banner": "Festive banner",
}
DEFAULT_CHRISTMAS_DESIGN = "holly"
# The name's font: "classic" (Bricolage Grotesque) or "script" (Pacifico, SIL Open Font License).
NAME_STYLES = {"classic": "Classic", "script": "Script"}
NAME_FONTS = {
    "classic": ("BricolageGrotesque-Bold.ttf", "Roboto-Black.ttf", "Roboto-Bold.ttf", "DejaVuSans-Bold.ttf"),
    "script": ("Pacifico-Regular.ttf", "BricolageGrotesque-Bold.ttf", "Roboto-Bold.ttf", "DejaVuSans-Bold.ttf"),
}
FROM_FONTS = ("Figtree-SemiBold.ttf", "Roboto-Medium.ttf", "DejaVuSans.ttf")
# The drawing is made this many times larger and scaled down, for smooth curves in 1 bit.
_SUPERSAMPLE = 3


class _Sketch:
    """A greyscale drawing in label pixels, supersampled and turned into a mode-1 image at the end."""

    def __init__(self, width: int, height: int):
        self.width, self.height = width, height
        self.image = Image.new("L", (width * _SUPERSAMPLE, height * _SUPERSAMPLE), 255)
        self.draw = ImageDraw.Draw(self.image)

    @staticmethod
    def _s(value: float) -> float:
        return value * _SUPERSAMPLE

    def _points(self, points):
        return [(self._s(x), self._s(y)) for x, y in points]

    def polygon(self, points, fill: int = 0) -> None:
        self.draw.polygon(self._points(points), fill=fill)

    def circle(self, cx: float, cy: float, r: float, fill: int | None = 0, outline: int | None = None, width: float = 0) -> None:
        box = (self._s(cx - r), self._s(cy - r), self._s(cx + r), self._s(cy + r))
        self.draw.ellipse(box, fill=fill, outline=outline, width=round(self._s(width)))

    def line(self, points, width: float, fill: int = 0) -> None:
        """A polyline with round ends and joins."""
        pts = self._points(points)
        self.draw.line(pts, fill=fill, width=max(1, round(self._s(width))), joint="curve")
        for x, y in (pts[0], pts[-1]):
            r = self._s(width) / 2
            self.draw.ellipse((x - r, y - r, x + r, y + r), fill=fill)

    def rect(self, box, radius: float = 0, fill: int | None = 0, outline: int | None = None, width: float = 0) -> None:
        x0, y0, x1, y1 = (self._s(v) for v in box)
        self.draw.rounded_rectangle((x0, y0, x1, y1), radius=self._s(radius), fill=fill, outline=outline, width=round(self._s(width)))

    def font(self, names, size: float) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
        return _font_file(*names, size=max(1, round(self._s(size))))

    def text(self, xy, text: str, font, fill: int = 0, anchor: str = "ms", spacing: float = 0) -> None:
        x, y = self._s(xy[0]), self._s(xy[1])
        if not spacing:
            self.draw.text((x, y), text, font=font, fill=fill, anchor=anchor)
            return
        gap = self._s(spacing)
        width = sum(font.getlength(c) for c in text) + gap * max(0, len(text) - 1)
        x -= {"m": width / 2, "r": width}.get(anchor[0], 0)
        for char in text:
            self.draw.text((x, y), char, font=font, fill=fill, anchor="l" + anchor[1])
            x += font.getlength(char) + gap

    def finish(self) -> Image.Image:
        small = self.image.resize((self.width, self.height), Image.Resampling.LANCZOS)
        return small.point(lambda value: 0 if value < 128 else 255).convert("1")


def _star(cx: float, cy: float, r: float, points: int = 5, inner: float = 0.45, turn: float = 0):
    from math import cos, pi, sin
    out = []
    for i in range(points * 2):
        radius = r if i % 2 == 0 else r * inner
        angle = -pi / 2 + turn + i * pi / points
        out.append((cx + radius * cos(angle), cy + radius * sin(angle)))
    return out


def _rotate(points, cx: float, cy: float, angle: float):
    from math import cos, sin
    c, s = cos(angle), sin(angle)
    return [(cx + x * c - y * s, cy + x * s + y * c) for x, y in points]


def _snowflake(sketch: _Sketch, cx: float, cy: float, r: float, width: float) -> None:
    from math import cos, pi, sin
    for k in range(6):
        a = k * pi / 3 - pi / 2
        tip = (cx + r * cos(a), cy + r * sin(a))
        sketch.line([(cx, cy), tip], width)
        for along, length in ((0.5, 0.32), (0.78, 0.2)):
            bx, by = cx + r * along * cos(a), cy + r * along * sin(a)
            for side in (-1, 1):
                b = a + side * pi / 4
                sketch.line([(bx, by), (bx + r * length * cos(b), by + r * length * sin(b))], width)


def _holly_leaf(sketch: _Sketch, cx: float, cy: float, length: float, angle: float) -> None:
    """A spiky holly leaf from its stem at (cx, cy), pointing at ``angle``."""
    from math import pi, sin
    half = length * 0.27
    upper, lower = [], []
    steps = 48
    for i in range(steps + 1):
        t = i / steps
        # Scallops between four spikes on each side.
        scallop = 1 - 0.42 * abs(sin(4 * pi * t)) ** 0.7
        w = half * sin(pi * t) ** 0.8 * scallop
        upper.append((t * length, -w))
        lower.append((t * length, w))
    shape = upper + lower[::-1]
    sketch.polygon(_rotate(shape, cx, cy, angle))
    # The white midrib.
    sketch.line(_rotate([(length * 0.1, 0), (length * 0.8, 0)], cx, cy, angle), max(1.0, length * 0.035), fill=255)


def _holly(sketch: _Sketch, cx: float, cy: float, size: float) -> None:
    from math import pi
    _holly_leaf(sketch, cx, cy, size, -pi * 0.8)
    _holly_leaf(sketch, cx, cy, size, -pi * 0.3)
    r = size * 0.13
    for dx, dy in ((-0.08, 0.12), (0.12, 0.1), (0.02, -0.06)):
        bx, by = cx + dx * size, cy + dy * size
        sketch.circle(bx, by, r + size * 0.025, fill=255)
        sketch.circle(bx, by, r)
        sketch.circle(bx - r * 0.35, by - r * 0.35, r * 0.28, fill=255)


def _tree(sketch: _Sketch, cx: float, top: float, height: float) -> None:
    star_r = height * 0.09
    body_top = top + star_r * 1.2
    trunk_h = height * 0.1
    body_h = height - (body_top - top) - trunk_h
    tiers = 3
    for i in range(tiers):
        t_top = body_top + body_h * (i * 0.27)
        t_bottom = body_top + body_h * (0.42 + i * 0.29)
        half = height * (0.2 + i * 0.1)
        sketch.polygon([(cx, t_top), (cx + half, t_bottom), (cx - half, t_bottom)])
    trunk_w = height * 0.1
    sketch.rect((cx - trunk_w / 2, top + height - trunk_h - 2, cx + trunk_w / 2, top + height))
    sketch.polygon(_star(cx, top + star_r, star_r * 1.15, inner=0.47))
    # Baubles and a garland of dots, white on the tree.
    r = height * 0.035
    for fx, fy in ((-0.06, 0.34), (0.1, 0.46), (-0.16, 0.62), (0.05, 0.66), (0.22, 0.8), (-0.08, 0.84), (-0.3, 0.82)):
        sketch.circle(cx + fx * height, body_top + fy * body_h, r, fill=255)


def _bauble(sketch: _Sketch, cx: float, cy: float, r: float, string_top: float, line_width: float) -> None:
    cap_w, cap_h = r * 0.5, r * 0.32
    sketch.line([(cx, string_top), (cx, cy - r - cap_h * 0.6)], line_width)
    sketch.circle(cx, cy - r - cap_h * 0.9, r * 0.14, fill=None, outline=0, width=line_width)
    sketch.rect((cx - cap_w / 2, cy - r - cap_h * 0.6, cx + cap_w / 2, cy - r + cap_h * 0.5), radius=cap_h * 0.2)
    sketch.circle(cx, cy, r)
    # Two white zigzag bands and a highlight.
    for band in (-0.22, 0.28):
        y = cy + band * r
        # Inside the ball's outline, clear of its edge.
        half = (r * r - (band * r) ** 2) ** 0.5 - r * 0.16
        steps = 8
        points = [(cx - half + 2 * half * i / steps, y + (r * 0.09 if i % 2 else -r * 0.09)) for i in range(steps + 1)]
        sketch.line(points, r * 0.09, fill=255)
    sketch.circle(cx - r * 0.45, cy - r * 0.52, r * 0.12, fill=255)


def _fit_name(sketch: _Sketch, name: str, names, width: float, height: float, largest: float):
    """The largest font (in label pixels) at which the name fits on at most two lines."""
    size = max(MIN_TEXT_SIZE, round(min(largest, height)))
    while size > MIN_TEXT_SIZE:
        font = sketch.font(names, size)
        lines = _wrap(name, font, sketch._s(width), False, DEFAULT_LANGUAGE)
        if len(lines) <= 2 and all(font.getlength(line) <= sketch._s(width) for line in lines) and size * (1.0 + 0.95 * (len(lines) - 1)) <= height:
            return size, lines
        size -= 2
    font = sketch.font(names, MIN_TEXT_SIZE)
    lines = _wrap(name, font, sketch._s(width), True, DEFAULT_LANGUAGE)[:2]
    lines[-1] = lines[-1] if font.getlength(lines[-1]) <= sketch._s(width) else _ellipsize(lines[-1], font, round(sketch._s(width)))
    return MIN_TEXT_SIZE, lines


def _shorten(text: str, font, room: float) -> str:
    return text if font.getlength(text) <= room else _ellipsize(text, font, round(room))


def _name_block(sketch: _Sketch, box, name: str, sender: str, style: str, unit: float) -> None:
    """The name, with the sender's line under it, centred together in ``box``."""
    x0, y0, x1, y1 = box
    width, height = x1 - x0, y1 - y0
    cx = (x0 + x1) / 2
    small = max(MIN_TEXT_SIZE * 0.8, unit * 0.113)
    from_font = sketch.font(FROM_FONTS, small)
    from_text = _shorten(sender, from_font, sketch._s(width)) if sender else ""
    from_h = small * 1.2 if from_text else 0
    gap = unit * 0.05 if from_text else 0
    script = style == "script"
    names = NAME_FONTS.get(style, NAME_FONTS["classic"])
    # Pacifico has tall ascenders and descenders: give it the same visual size in more room.
    room = height - from_h - gap
    size, lines = _fit_name(sketch, name, names, width, room / (1.35 if script else 1.0), unit * (0.4 if script else 0.46))
    pitch = size * (1.25 if script else 0.95)
    name_h = size * (1.25 if script else 0.82) + pitch * (len(lines) - 1)
    y = y0 + (height - name_h - from_h - gap) / 2
    font = sketch.font(names, size)
    baseline = y + (size * 0.95 if script else size * 0.82)
    for line in lines:
        sketch.text((cx, baseline), line, font, anchor="ms")
        baseline += pitch
    if from_text:
        sketch.text((cx, y + name_h + gap + small * 0.9), from_text, from_font, anchor="ms")

def render_christmas(
    *,
    name: str,
    sender: str = "",
    design: str = DEFAULT_CHRISTMAS_DESIGN,
    name_style: str = "classic",
    label_size: str = DEFAULT_LABEL_SIZE,
) -> Image.Image:
    """A Christmas gift tag: ``name`` with ``sender`` under it, in one of CHRISTMAS_DESIGNS."""
    size = LABEL_SIZES.get(label_size)
    if size is None:
        raise ValueError(f"Unknown label size: {label_size}")
    if design not in CHRISTMAS_DESIGNS:
        raise ValueError(f"Unknown Christmas design: {design}")
    width, height = size.pixels
    sketch = _Sketch(width, height)
    # Drawings are sized by the label's height, kept narrow enough to leave room for the name.
    unit = min(height, width / 1.8)
    edge = mm(1.6)
    line = max(2.0, unit * 0.018)
    name, sender = (str(value or "").strip() for value in (name, sender))

    if design == "holly":
        sketch.rect((edge, edge, width - edge, height - edge), radius=unit * 0.08, fill=None, outline=0, width=line * 1.2)
        side = unit * 0.3
        hole_x = edge + side * 0.42
        # The punched hole with its reinforcement ring.
        sketch.circle(hole_x, height / 2, unit * 0.1)
        sketch.circle(hole_x, height / 2, unit * 0.05, fill=255)
        _holly(sketch, width - edge - unit * 0.14, edge + unit * 0.22, unit * 0.23)
        box = (edge + side, edge + unit * 0.06, width - edge - unit * 0.36, height - edge - unit * 0.06)
    elif design == "snow":
        side = unit * 0.42
        for flip in (1, -1):
            ox = edge if flip == 1 else width - edge
            for fx, fy, fr in ((0.2, 0.52, 0.17), (0.34, 0.2, 0.08), (0.32, 0.82, 0.07), (0.08, 0.16, 0.05), (0.1, 0.86, 0.045)):
                _snowflake(sketch, ox + flip * fx * unit, fy * height, fr * unit, max(1.6, line * (0.9 if fr > 0.1 else 0.7)))
            for fx, fy in ((0.36, 0.5), (0.06, 0.38), (0.24, 0.94)):
                sketch.circle(ox + flip * fx * unit, fy * height, unit * 0.014)
        box = (edge + side, edge + unit * 0.04, width - edge - side, height - edge - unit * 0.04)
    elif design == "tree":
        side = unit * 0.62
        _tree(sketch, edge + side * 0.48, edge + unit * 0.05, height - 2 * edge - unit * 0.1)
        for fx, fy in ((0.92, 0.14), (0.85, 0.82), (0.08, 0.9)):
            sketch.polygon(_star(edge + fx * side if fx < 0.5 else width - edge - (1 - fx) * side * 0.6, fy * height, unit * 0.035))
        box = (edge + side, edge + unit * 0.04, width - edge - unit * 0.12, height - edge - unit * 0.04)
    elif design == "bauble":
        side = unit * 0.56
        r = unit * 0.2
        _bauble(sketch, width - edge - side * 0.5, height * 0.58, r, 0, line)
        _bauble(sketch, width - edge - side * 0.12, height * 0.34, r * 0.5, 0, line * 0.8)
        sketch.polygon(_star(width - edge - side * 0.7, height * 0.13, unit * 0.04))
        box = (edge + unit * 0.12, edge + unit * 0.04, width - edge - side, height - edge - unit * 0.04)
    else:  # banner
        band = unit * 0.2
        sketch.rect((edge, edge, width - edge, edge + band), radius=unit * 0.06)
        count = max(3, int((width - 2 * edge) / (unit * 0.2)) | 1)
        step = (width - 2 * edge - unit * 0.2) / count
        for i in range(count):
            r = unit * (0.055 if i % 2 == 0 else 0.032)
            sketch.polygon(_star(edge + unit * 0.1 + step * (i + 0.5), edge + band / 2, r), fill=255)
        # A row of small trees along the bottom.
        count = max(3, int((width - 2 * edge) / (unit * 0.16)))
        step = (width - 2 * edge) / count
        for i in range(count):
            x = edge + step * (i + 0.5)
            h = unit * (0.09 if i % 2 else 0.065)
            sketch.polygon([(x, height - edge - h), (x + h * 0.42, height - edge), (x - h * 0.42, height - edge)])
        box = (edge + unit * 0.08, edge + band + unit * 0.01, width - edge - unit * 0.08, height - edge - unit * 0.1)

    _name_block(sketch, box, name, sender, name_style, unit)
    return sketch.finish()


def _number(value, default: float) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


# Most names printed in one go, so a pasted document can't start a run of hundreds of labels.
MAX_NAMES = 100


def christmas_names(request: dict) -> list[str]:
    """The names to print: ``names`` (a list, or one per line) or else the single ``name``."""
    names = request.get("names")
    if isinstance(names, str):
        names = names.splitlines()
    names = [str(name).strip() for name in names or [] if str(name).strip()]
    if not names and str(request.get("name") or "").strip():
        names = [str(request["name"]).strip()]
    if len(names) > MAX_NAMES:
        raise ValueError(f"At most {MAX_NAMES} names at a time")
    return names


def render_request(request: dict) -> Image.Image:
    if request.get("layout") == "christmas":
        # The preview shows ``name``; printing renders each of ``names`` in turn.
        name = str(request.get("name") or "").strip() or next(iter(christmas_names(request)), "")
        return render_christmas(
            name=name,
            sender=str(request.get("sender") or ""),
            design=request.get("design") or DEFAULT_CHRISTMAS_DESIGN,
            name_style=request.get("name_style") if request.get("name_style") in NAME_STYLES else "classic",
            label_size=request.get("label_size") or DEFAULT_LABEL_SIZE,
        )
    if request.get("layout") == "tagged":
        return render_tagged(
            title=str(request.get("title") or request.get("text") or ""),
            subtitle=str(request.get("subtitle") or ""),
            code=str(request.get("code") or ""),
            qr_text=str(request.get("qr") or ""),
            tag=str(request.get("tag") or ""),
            tag_style=request.get("tag_style") if request.get("tag_style") in TAG_STYLES else "filled",
            invert=str(request.get("invert", "")).lower() in ("1", "true", "yes", "on"),
            label_size=request.get("label_size") or DEFAULT_LABEL_SIZE,
        )
    date_text = format_date(request.get("date"), request.get("date_format"))
    # "graphic" says which image the label shows; without it an icon wins over a QR code.
    graphic = request.get("graphic")
    icon = request.get("icon") or request.get("emoji")
    qr = request.get("qr")
    if graphic == "qr":
        icon = None
    elif graphic == "icon":
        qr = None
    elif graphic == "":
        icon = qr = None
    return render_label(
        lines=str(request.get("text") or "").splitlines(),
        label_size=request.get("label_size") or DEFAULT_LABEL_SIZE,
        icon=icon,
        date_text=date_text,
        qr_text=qr,
        font=request.get("font") or DEFAULT_FONT,
        bold=str(request.get("weight", "bold")).lower() != "regular",
        align=request.get("align") or "left",
        text_size=_number(request.get("text_size"), 0) or None,
        icon_size=round(_number(request.get("icon_size"), 100)),
        language=request.get("language") or DEFAULT_LANGUAGE,
        icon_margin=_number(request.get("icon_margin"), MARGIN_MM),
        text_margin=_number(request.get("text_margin"), MARGIN_MM),
        gap=_number(request.get("gap"), GAP_MM),
        image_position=request.get("image_position") or "left",
    )
