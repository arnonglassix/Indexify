"""Uploaded Word, Excel and CSV files read in the right order, Hebrew included."""

import zipfile

import pytest

from pipeline.crawler.documents import (
    DocumentError,
    csv_rows,
    docx_pages,
    guess_mapping,
    parse_price,
    products_from_table,
    split_header,
    table_blocks,
    table_pages,
    xlsx_sheets,
)

W = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'


def paragraph(text, style=None, numbered=False):
    properties = ""
    if style or numbered:
        properties = "<w:pPr>" + (f'<w:pStyle w:val="{style}"/>' if style else "") + \
                     ('<w:numPr><w:ilvl w:val="0"/><w:numId w:val="1"/></w:numPr>' if numbered else "") + "</w:pPr>"
    return f"<w:p>{properties}<w:r><w:t xml:space=\"preserve\">{text}</w:t></w:r></w:p>"


def table(rows):
    cells = "".join("<w:tr>" + "".join(f"<w:tc>{paragraph(cell)}</w:tc>" for cell in row) + "</w:tr>" for row in rows)
    return f"<w:tbl>{cells}</w:tbl>"


def write_docx(path, body):
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("[Content_Types].xml", "<Types/>")
        archive.writestr("word/document.xml", f"<w:document {W}><w:body>{body}</w:body></w:document>")
        archive.writestr("word/styles.xml", f'<w:styles {W}><w:style w:styleId="1"><w:name w:val="heading 1"/></w:style>'
                                            f'<w:style w:styleId="2"><w:name w:val="heading 2"/></w:style></w:styles>')
    return str(path)


LONG = "יש לטעון את השעון במלואו לפני השימוש הראשון ולוודא שהמטען מחובר היטב לשקע החשמל בבית"


def test_a_word_document_keeps_hebrew_headings_lists_and_tables_in_order(tmp_path):
    body = (paragraph("טעינה", "1") + paragraph(LONG) + paragraph("חבר את הכבל", numbered=True)
            + paragraph("מפרט", "2") + table([["מדד", "ערך"], ["זמן טעינה", "2 שעות"], ["סוללה", "5 ימים"]])
            + paragraph("התאמה", "1") + paragraph(LONG))
    pages = docx_pages("upload://abc/manual.docx", write_docx(tmp_path / "manual.docx", body), "מדריך", min_words=5)

    assert [page.title for page in pages] == ["מדריך - טעינה", "מדריך - התאמה"]
    assert [page.url for page in pages] == ["upload://abc/manual.docx#section-1", "upload://abc/manual.docx#section-2"]
    first = pages[0].markdown
    assert first.startswith("# טעינה")
    assert "- חבר את הכבל" in first and "## מפרט" in first
    # Right-to-left text is stored in reading order: cells come out as written.
    assert "| מדד | ערך |" in first and "| זמן טעינה | 2 שעות |" in first
    assert pages[0].tables == 1 and pages[0].lang == "he" and pages[0].source == "upload"


def test_a_short_section_is_folded_into_the_one_before(tmp_path):
    body = paragraph("פרק א", "1") + paragraph(LONG) + paragraph("פרק ב", "1") + paragraph("קצר")
    pages = docx_pages("upload://abc/a.docx", write_docx(tmp_path / "a.docx", body), "a")
    assert len(pages) == 1 and "קצר" in pages[0].markdown


def test_a_file_that_is_not_a_document_is_refused(tmp_path):
    path = tmp_path / "broken.docx"
    path.write_bytes(b"not a zip")
    with pytest.raises(DocumentError):
        docx_pages("upload://abc/broken.docx", str(path), "broken")


S = 'xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"'


def write_xlsx(path, rows, *, date_cells=()):
    strings = []

    def cell(reference, value):
        if isinstance(value, (int, float)):
            style = ' s="1"' if reference in date_cells else ""
            return f'<c r="{reference}"{style}><v>{value}</v></c>'
        strings.append(value)
        return f'<c r="{reference}" t="s"><v>{len(strings) - 1}</v></c>'

    sheet_rows = []
    for number, row in enumerate(rows, 1):
        cells = "".join(cell(f"{chr(65 + column)}{number}", value) for column, value in enumerate(row) if value != "")
        sheet_rows.append(f'<row r="{number}">{cells}</row>')
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("[Content_Types].xml", "<Types/>")
        archive.writestr("xl/workbook.xml", f'<workbook {S} xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
                                            '<sheets><sheet name="מחירון" sheetId="1" r:id="rId1"/></sheets></workbook>')
        archive.writestr("xl/_rels/workbook.xml.rels", '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                                                       '<Relationship Id="rId1" Target="worksheets/sheet1.xml"/></Relationships>')
        archive.writestr("xl/worksheets/sheet1.xml", f"<worksheet {S}><sheetData>{''.join(sheet_rows)}</sheetData></worksheet>")
        archive.writestr("xl/sharedStrings.xml", f"<sst {S}>" + "".join(f"<si><t>{text}</t></si>" for text in strings) + "</sst>")
        archive.writestr("xl/styles.xml", f'<styleSheet {S}><cellXfs><xf numFmtId="0"/><xf numFmtId="14"/></cellXfs></styleSheet>')
    return str(path)


def test_a_spreadsheet_reads_strings_numbers_and_dates_under_its_header(tmp_path):
    path = write_xlsx(tmp_path / "prices.xlsx", [
        ["מחירון 2026", ""],
        ['מק"ט', "שם מוצר", "מחיר", "עודכן"],
        ["VM-3", "שעון vivomove 3", 1299.9, 46000],
        ["FR-55", "Forerunner 55", 899, 46001],
    ], date_cells={"D3", "D4"})

    [(name, rows)] = xlsx_sheets(path)
    header, body = split_header(rows)

    assert name == "מחירון"
    assert header == ['מק"ט', "שם מוצר", "מחיר", "עודכן"]
    assert body == [["VM-3", "שעון vivomove 3", "1299.9", "2025-12-09"], ["FR-55", "Forerunner 55", "899", "2025-12-10"]]


def test_a_hebrew_csv_exported_by_excel_is_read(tmp_path):
    path = tmp_path / "list.csv"
    path.write_bytes("שם מוצר;מחיר\nשעון;1,299.90\n".encode("cp1255"))
    assert csv_rows(str(path)) == [["שם מוצר", "מחיר"], ["שעון", "1,299.90"]]


def test_a_long_table_is_cut_into_blocks_that_each_repeat_the_header():
    header = ["שם", "ערך"]
    rows = [[f"פריט מספר {number}", "ערך ארוך מספיק כדי למלא את הבלוק " * 2] for number in range(60)]
    blocks = table_blocks(header, rows, max_chars=800)

    assert len(blocks) > 1
    assert all(block.startswith("| שם | ערך |") for block in blocks)
    assert sum(block.count("פריט מספר") for block in blocks) == 60


def test_a_spreadsheet_in_a_content_source_becomes_one_page_per_sheet():
    pages = table_pages("upload://abc/t.xlsx", [("א", [["שם", "ערך"], ["x", "1"]]), ("ב", [["שם", "ערך"], ["y", "2"]])], "טבלה")
    assert [page.title for page in pages] == ["טבלה - א", "טבלה - ב"]
    assert [page.url for page in pages] == ["upload://abc/t.xlsx#sheet-1", "upload://abc/t.xlsx#sheet-2"]


def test_columns_are_recognised_in_hebrew_and_english():
    mapping = guess_mapping(['מק"ט', "שם הפריט", "מחיר לצרכן", "תיאור", "Brand", "צבע"])
    assert mapping == {'מק"ט': "sku", "שם הפריט": "product_name", "מחיר לצרכן": "price",
                       "תיאור": "description", "Brand": "brand", "צבע": "specs"}


def test_prices_are_read_from_how_people_write_them():
    assert parse_price("₪1,299.90") == 1299.9
    assert parse_price("899") == 899.0
    assert parse_price("1,299") == 1299.0
    assert parse_price("12,5") == 12.5
    assert parse_price("לא ידוע") is None


def test_rows_become_products_keyed_on_their_own_code():
    header = ['מק"ט', "שם מוצר", "מחיר", "צבע"]
    body = [["VM-3", "שעון", "₪1,299.90", "שחור"], ["", "", "", "ריק"], ["", "רצועה", "99", ""]]
    mapping = guess_mapping(header)

    products = products_from_table(header, body, mapping, base_url="upload://abc/p.xlsx",
                                   company_id="ronlight", vendor="garmin", source_name="p.xlsx")

    assert [product["product_name"] for product in products] == ["שעון", "רצועה"]
    first = products[0]
    assert first["sku"] == "VM-3" and first["price"] == 1299.9 and first["price_currency"] == "ILS"
    assert first["specs"] == {"צבע": "שחור"} and first["vendor"] == "garmin"
    assert first["doc_id"] == "upload://abc/p.xlsx#item-VM-3"
    assert products[1]["doc_id"] == "upload://abc/p.xlsx#row-3"
