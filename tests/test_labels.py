"""Etiquetas: CSV no formato aceito pelo BarTender (mesmo do SNGenerator)."""

from urllib.parse import parse_qs, urlparse

from app.services.labels import parse_id_list
from app.services.versioning import split_legacy_name

HEADER = "id,nome,serialNumber,ncm,codigo,status,dateTime,operacao"


def _create(auth_client, name="XB", version="3.2") -> tuple[str, str]:
    r = auth_client.post(
        "/components/new",
        data={
            "name": name,
            "kind": "hardware",
            "version": version,
            "product_code": "TM0224",
            "ncm": "90309090",
            "status": "estoque",
        },
        follow_redirects=False,
    )
    cid = urlparse(r.headers["location"]).path.rstrip("/").split("/")[-1]
    detail = auth_client.get(f"/components/{cid}").text
    sn = detail.split('sn-chip">')[1].split("<")[0]
    return cid, sn


def test_single_label_csv_matches_bartender_format(auth_client):
    cid, sn = _create(auth_client)
    r = auth_client.get(f"/components/labels?ids={cid}")
    assert r.status_code == 200
    assert "text/csv" in r.headers["content-type"]
    assert 'filename="TMDev XB V3_2 gerado.csv"' in r.headers["content-disposition"]

    raw = r.content
    assert not raw.startswith(b"\xef\xbb\xbf")
    assert b"\r\n" not in raw
    assert not raw.endswith(b"\n")

    lines = raw.decode("utf-8").split("\n")
    assert lines[0] == HEADER
    fields = lines[1].split(",")
    assert len(fields) == 8
    assert fields[0] == cid
    assert fields[1:6] == ["XB_V3_2", sn, "90309090", "TM0224", "estoque"]
    day, month, year = fields[6].split("/")
    assert len(day) == 2 and len(month) == 2 and len(year) == 4
    assert fields[7] == ""


def test_multiple_ids_and_mixed_products_filename(auth_client):
    a, sn_a = _create(auth_client, "XB", "3.2")
    b, sn_b = _create(auth_client, "CPU", "1.2")
    r = auth_client.get(f"/components/labels?component_ids={a}&component_ids={b}")
    body = r.text
    assert sn_a in body and sn_b in body
    assert "CPU_V1_2" in body
    assert 'filename="TMDev etiquetas gerado.csv"' in r.headers["content-disposition"]


def test_batch_redirect_links_labels(auth_client):
    r = auth_client.post(
        "/components/batch",
        data={
            "name": "ETQ_LOTE",
            "kind": "hardware",
            "version": "1.0",
            "product_code": "L1",
            "ncm": "1",
            "quantity": "3",
            "status": "estoque",
        },
        follow_redirects=False,
    )
    batch_ids = parse_qs(urlparse(r.headers["location"]).query)["batch_ids"][0]
    assert len(batch_ids.split(",")) == 3
    listing = auth_client.get(r.headers["location"])
    assert f"/components/labels?ids={batch_ids}" in listing.text
    csv_body = auth_client.get(f"/components/labels?ids={batch_ids}").text
    assert len(csv_body.split("\n")) == 4


def test_labels_without_ids_redirects(auth_client):
    r = auth_client.get("/components/labels", follow_redirects=False)
    assert r.status_code == 303


def test_id_parsing_and_legacy_names():
    assert parse_id_list("1, 2;x,3") == [1, 2, 3]
    assert split_legacy_name("CPU_V1.2") == ("CPU", "1.2")
    assert split_legacy_name("XB_V3_2") == ("XB", "3.2")
    assert split_legacy_name("XB V2_9") == ("XB", "2.9")
    assert split_legacy_name("CurrentSB V4_0") == ("CurrentSB", "4.0")
    assert split_legacy_name("BP_Short_V2.2") == ("BP_Short", "2.2")
    assert split_legacy_name("Mon_MicBut_ V1.0") == ("Mon_MicBut", "1.0")
