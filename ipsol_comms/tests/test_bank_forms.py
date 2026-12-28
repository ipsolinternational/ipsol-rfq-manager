import importlib
from pathlib import Path

from pypdf import PdfReader

bf = importlib.import_module("ipsol_comms.services.bank_forms")


def test_document_rows_match_and_others():
    got = bf.match_documents(bf.LC_ROWS, [{"document": "Commercial Invoice", "originals": 3, "copies": 2},
                                          {"document": "Air Waybill", "originals": 1, "copies": 3},
                                          {"document": "Mill Test Certificate", "originals": 1}])
    assert got["Invoice"] == (3, 2) and got["Airway Bill"] == (1, 3) and got["Others"] == (1, 0)


def test_lc_values_default_documents_and_tenor():
    v, checks = bf.lc_values({"lc_no": "LC1", "tenor": "Usance", "usance_days": 90, "lc_currency": "USD",
                              "lc_amount": 1000, "inv_currency": "USD", "inv_amount": 950, "account": "1015",
                              "mode": "Sea", "issuing_bank": "Bank AL Habib\nKarachi"})
    assert v["Tenor"] == "Usance 90 days" and v["Total Invoice"] == "USD 950.00"
    assert v["Org.3"] == "3" and v["Issuing Bank"] == "Bank AL Habib" and checks == {"Check Box4": "/Yes"}


def test_collection_values_dp_and_da():
    v, c = bf.collection_values({"tenor": "D/P at Sight", "collecting_bank": "Habib Metro\nKarachi\nPakistan\nSWIFT: MPBLPKKA",
                                 "drawee": "FFC\nSona Tower\nRawalpindi", "currency": "EUR", "amount": 10, "mode": "Air"})
    assert c == {"Check Box5": "/Yes"} and v["Swift ID"] == "MPBLPKKA" and v["City name"] == "Rawalpindi"
    assert v["OriginalAirway bill"] == "1"
    v, c = bf.collection_values({"tenor": "D/A (Acceptance)", "da_days": 60})
    assert c == {"Check Box6": "/Yes"} and v["DA_2"] == "60"


def test_forms_fill_and_keep_long_values():
    v, c = bf.lc_values({"lc_no": "LC-12345", "account": "AE070260001015123456701", "mode": "Air"})
    out = bf.fill_pdf(bf.form_path(bf.LC_FORM), v, c)
    import io
    fields = PdfReader(io.BytesIO(out)).get_fields()
    assert fields["1"]["/V"] == "AE070260001015123456701" and fields["Lc.No"]["/V"] == "LC-12345"
    assert Path(bf.form_path(bf.COLLECTION_FORM)).exists()
