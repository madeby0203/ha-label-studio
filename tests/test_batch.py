import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))
sys.path.insert(0, str(Path(__file__).parents[1] / "label_studio"))
import batch
from test_app import app_module  # noqa: F401  (fixture)

# Made-up contacts in Apple's vCard 3.0 export style: grouped properties, a folded line,
# escaped commas, a work and a home address, and a contact without any address.
VCARD = (
    "BEGIN:VCARD\r\nVERSION:3.0\r\nN:Ashworth;Ada;;;\r\nFN:Ada Ashworth\r\n"
    "item1.ADR;type=WORK:;;Fabrikstraße 1;Hamburg;;20095;Deutschland\r\n"
    "item2.ADR;type=HOME;type=pref:;;Lindenallee 12\\, Hinterhaus;Ber\r\n lin;;10115;\r\nEND:VCARD\r\n"
    "BEGIN:VCARD\r\nVERSION:3.0\r\nFN:Bram de Vries\r\n"
    "ADR;TYPE=HOME:;;Kerkstraat 3;Leeuwarden;;8911 AB;Nederland\r\nEND:VCARD\r\n"
    "BEGIN:VCARD\r\nVERSION:3.0\r\nFN:\r\nORG:Bakkerij Zoet;\r\nEND:VCARD\r\n"
)


def test_vcard_prefers_the_home_address_and_unfolds_lines():
    rows = batch.read_rows(VCARD, "cards.vcf")
    assert rows[0] == {"Name": "Ada Ashworth", "Street": "Lindenallee 12, Hinterhaus", "City": "10115 Berlin", "Country": ""}
    assert rows[1] == {"Name": "Bram de Vries", "Street": "Kerkstraat 3", "City": "8911 AB Leeuwarden", "Country": "Nederland"}
    assert rows[2]["Name"] == "Bakkerij Zoet" and rows[2]["Street"] == ""


def test_csv_with_semicolons_and_a_bom():
    rows = batch.read_rows("\ufeffName;Shelf\nFlour;A1\n;\nSugar;A2\n")
    assert rows == [{"Name": "Flour", "Shelf": "A1"}, {"Name": "Sugar", "Shelf": "A2"}]


def test_without_placeholders_the_row_becomes_the_text():
    label = batch.label_for_row({"text": "ignored", "font": "x"}, {"Name": "Ada", "Street": "", "City": "Berlin"})
    assert label == {"text": "Ada\nBerlin", "font": "x"}


def test_placeholders_fill_and_empty_lines_drop_but_ha_templates_stay():
    label = {"text": "{name}\n{Street}\n{Country}\n{{ now() }}", "qr": "https://x/{Name}"}
    filled = batch.label_for_row(label, {"Name": "Ada", "Street": "Lindenallee 12", "Country": ""})
    assert filled["text"] == "Ada\nLindenallee 12\n{{ now() }}"
    assert filled["qr"] == "https://x/Ada"


def test_empty_and_oversized_lists_are_refused():
    with pytest.raises(ValueError, match="no rows"):
        batch.read_rows("Name\n")
    with pytest.raises(ValueError, match="at most"):
        batch.read_rows("Name\n" + "x\n" * (batch.MAX_ROWS + 1))


def test_batch_preview_and_print_in_row_order(app_module):
    client = app_module.app.test_client()
    body = {"label": {"text": "{Name}", "copies": "2"}, "source": "Name\nFlour\nSugar\nSalt\n", "filename": "shelf.csv"}
    preview = client.post("/api/batch", json=body).json
    assert preview["columns"] == ["Name"] and [l["text"] for l in preview["labels"]] == ["Flour", "Sugar", "Salt"]
    response = client.post("/api/batch/print", json=body)
    assert response.json["ok"] and response.json["printed"] == 3
    assert [copies for _, copies, _ in app_module.printed] == [2, 2, 2]


def test_a_bad_row_stops_the_batch_before_anything_prints(app_module, monkeypatch):
    real = app_module.render_request

    def render(label):
        if label.get("text") == "Sugar":
            raise ValueError("Unknown icon: nope")
        return real(label)

    monkeypatch.setattr(app_module, "render_request", render)
    body = {"label": {"text": "{Name}"}, "source": "Name\nFlour\nSugar\n"}
    response = app_module.app.test_client().post("/api/batch/print", json=body)
    assert response.status_code == 400 and response.json["errors"] == ["Row 2: Unknown icon: nope"]
    assert app_module.printed == []
