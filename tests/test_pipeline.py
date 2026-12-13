import json
from pipeline import clean_record, get_tenant_risk_summary, init_db, save_assets


def test_db_initializes_owners(tmp_path):
    conn = init_db(str(tmp_path / "test.db"))
    count = conn.execute("SELECT COUNT(*) FROM asset_owners").fetchone()[0]
    assert count == 3
    conn.close()


def test_clean_record_scrubs_pii_and_secrets():
    raw = {
        "asset_id": "ast-101",
        "name": "prod-db",
        "tenant_id": "Tenant_A",
        "owner_id": "own-1",
        "provider": "aws",
        "risk_score": 85,
        "metadata": {
            "region": "us-east-1",
            "api_key": "sk-live-secret",
            "contact_email": "admin@example.com",
            "secret_token": "tok_top_level",
            "raw_config": json.dumps({"model": "gpt-4", "secret_token": "tok_secret_xyz123"}),
        },
    }

    cleaned = clean_record(raw)
    meta = json.loads(cleaned["raw_metadata"])

    assert cleaned["tenant_id"] == "tenant_a"
    assert cleaned["region"] == "us-east-1"
    assert "api_key" not in meta
    assert "contact_email" not in meta
    assert "secret_token" not in meta
    assert "tok_secret_xyz123" not in cleaned["raw_metadata"]


def test_save_assets_is_idempotent(tmp_path):
    conn = init_db(str(tmp_path / "test.db"))
    records = [
        clean_record({
            "asset_id": f"ast-10{i}",
            "name": f"asset-{i}",
            "tenant_id": "Tenant_A",
            "owner_id": "own-1",
            "provider": "aws",
            "risk_score": 50,
            "metadata": {"region": "ap-south-1"},
        })
        for i in range(1, 5)
    ]

    save_assets(conn, records)
    save_assets(conn, records)

    count = conn.execute("SELECT COUNT(*) FROM cloud_assets").fetchone()[0]
    assert count == 4
    conn.close()


def test_edge_cases_and_summary_join(tmp_path):
    conn = init_db(str(tmp_path / "test.db"))
    records = [
        clean_record({
            "asset_id": "ast-102",
            "name": "worker",
            "tenant_id": "Tenant_A",
            "owner_id": "own-1",
            "provider": "gcp",
            "risk_score": "42",
            "metadata": None,
        }),
        clean_record({
            "asset_id": "ast-103",
            "name": "ml-node",
            "tenant_id": "tenant_a",
            "owner_id": "own-1",
            "provider": "azure",
            "risk_score": None,
            "metadata": {"region": "eu-west-1"},
        }),
    ]

    save_assets(conn, records)
    summary = get_tenant_risk_summary(conn)

    assert summary == [("tenant_a", "Security", 2, 42.0)]
    conn.close()