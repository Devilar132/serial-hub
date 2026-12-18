"""Popula a instância de demonstração (porta 8090) pela interface HTTP, para gerar prints."""

import re

import httpx

BASE = "http://127.0.0.1:8090"


def login(client: httpx.Client, user: str, pwd: str) -> None:
    client.post(f"{BASE}/login", data={"username": user, "password": pwd})


def batch(client, name, version, code, qty, kind, responsible, cost, status="estoque"):
    client.post(
        f"{BASE}/components/batch",
        data={
            "name": name,
            "version": version,
            "product_code": code,
            "ncm": "90309090",
            "quantity": str(qty),
            "kind": kind,
            "status": status,
            "material_responsible": responsible,
            "cost": cost,
        },
    )


def component_ids(client, q: str) -> list[str]:
    html = client.get(f"{BASE}/components", params={"q": q, "per_page": 100}).text
    return list(dict.fromkeys(re.findall(r'href="/components/(\d+)/edit"', html)))


def main() -> None:
    with httpx.Client(follow_redirects=True, timeout=60) as admin:
        login(admin, "Admin", "errada")
        login(admin, "Admin", "Admin")
        admin.post(
            f"{BASE}/users",
            data={"name": "Marcelo Souza", "username": "marcelo", "password": "demo1234", "role": "operator"},
        )
        admin.post(
            f"{BASE}/users",
            data={"name": "Juliana Lima", "username": "juliana", "password": "demo1234", "role": "viewer"},
        )

        batch(admin, "CPU", "1.2", "TM0218", 8, "hardware", "Marcelo", "1.500,00")
        batch(admin, "XB", "3.2", "TM0224", 12, "hardware", "Marcelo", "320,00")
        batch(admin, "ETH", "4.1", "TM0231", 6, "hardware", "Juliana", "185,90")
        batch(admin, "PoE_PSU", "3.0", "TM0240", 5, "hardware", "Juliana", "410,00")
        batch(admin, "SiRIS Firmware", "1.1", "SW0012", 4, "software", "Marcelo", "")

    with httpx.Client(follow_redirects=True, timeout=60) as op:
        login(op, "marcelo", "demo1234")
        cpu = component_ids(op, "CPU")
        xb = component_ids(op, "XB")
        eth = component_ids(op, "ETH")

        op.post(
            f"{BASE}/components/{cpu[0]}/edit",
            data={
                "name": "CPU",
                "version": "1.2",
                "product_code": "TM0218",
                "ncm": "90309090",
                "status": "prototipo",
                "material_responsible": "Juliana",
                "cost": "1.650,00",
                "notes": "Bancada de testes",
            },
        )

        venda = op.post(
            f"{BASE}/movements/new",
            data={"movement_type": "Venda", "description": "Cliente Alfa Engenharia", "invoice": "4512"},
        )
        mid = str(venda.url).rstrip("/").split("/")[-1]
        op.post(f"{BASE}/movements/{mid}/add", data={"component_ids": xb[:4] + cpu[1:3]})
        op.post(f"{BASE}/movements/{mid}/confirm")

        loc = op.post(
            f"{BASE}/movements/new",
            data={"movement_type": "Locação", "description": "Obra Beta — 6 meses", "invoice": "4519"},
        )
        lid = str(loc.url).rstrip("/").split("/")[-1]
        op.post(f"{BASE}/movements/{lid}/add", data={"component_ids": eth[:3]})

        desc = op.post(
            f"{BASE}/movements/new",
            data={"movement_type": "Descarte", "description": "Lote com defeito de fábrica"},
        )
        did = str(desc.url).rstrip("/").split("/")[-1]
        op.post(f"{BASE}/movements/{did}/add", data={"component_ids": xb[10:12]})
        op.post(f"{BASE}/movements/{did}/confirm")

        op.post(
            f"{BASE}/components/bulk-update",
            data={"component_ids": eth[3:6], "material_responsible": "Marcelo", "cost": "199,90"},
        )
        print("CPU detail id:", cpu[0], "| venda:", mid, "| locacao:", lid)


if __name__ == "__main__":
    main()
