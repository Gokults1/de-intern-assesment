import json
import sqlite3
import time
import requests

API_BASE_URL = "http://127.0.0.1:8000/api/v1/assets"
DB_PATH = "assets.db"


def init_db(db_path: str = DB_PATH) -> sqlite3.Connection:
    conn = sqlite3.connect(db_path)
    cur = conn.cursor()
    cur.execute(
        "CREATE TABLE IF NOT EXISTS asset_owners (owner_id TEXT PRIMARY KEY, owner_name TEXT NOT NULL, department TEXT NOT NULL)"
    )
    cur.executemany(
        "INSERT OR IGNORE INTO asset_owners VALUES (?, ?, ?)",
        [
            ("own-1", "Alice Sharma", "Security"),
            ("own-2", "Bob Verma", "Data Platform"),
            ("own-3", "Charlie Rao", "AI Engineering"),
        ],
    )
    cur.execute(
        "CREATE TABLE IF NOT EXISTS cloud_assets (asset_id TEXT PRIMARY KEY, name TEXT, tenant_id TEXT, owner_id TEXT, provider TEXT, risk_score INTEGER, region TEXT, raw_metadata TEXT)"
    )
    conn.commit()
    return conn


def fetch_all_assets(base_url: str = API_BASE_URL) -> list[dict]:
    all_records = []
    page = 1
    retries = 0

    while page is not None:
        resp = requests.get(f"{base_url}?page={page}", timeout=5)

        if resp.status_code == 200:
            payload = resp.json()
            all_records.extend(payload.get("data", []))
            page = payload.get("next_page")
            retries = 0
        elif resp.status_code == 429 and retries < 5:
            wait = int(resp.headers.get("Retry-After", 1))
            time.sleep(wait)
            retries += 1
        elif resp.status_code >= 500 and retries < 5:
            time.sleep(0.5)
            retries += 1
        else:
            resp.raise_for_status()

    return all_records


def clean_record(raw: dict) -> dict:
    meta = dict(raw.get("metadata") or {})
    region = meta.get("region")

    meta.pop("api_key", None)
    meta.pop("contact_email", None)
    meta.pop("secret_token", None)

    if isinstance(meta.get("raw_config"), str):
        cfg = json.loads(meta["raw_config"])
        cfg.pop("secret_token", None)
        meta["raw_config"] = json.dumps(cfg)

    score = raw.get("risk_score")
    risk_score = int(score) if score is not None else None

    return {
        "asset_id": raw["asset_id"],
        "name": raw["name"],
        "tenant_id": raw["tenant_id"].strip().lower(),
        "owner_id": raw["owner_id"],
        "provider": raw["provider"],
        "risk_score": risk_score,
        "region": region,
        "raw_metadata": json.dumps(meta),
    }


def save_assets(conn: sqlite3.Connection, records: list[dict]) -> None:
    cur = conn.cursor()
    for r in records:
        cur.execute(
            """
            INSERT INTO cloud_assets
            (asset_id, name, tenant_id, owner_id, provider, risk_score, region, raw_metadata)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(asset_id) DO UPDATE SET
                name=excluded.name,
                tenant_id=excluded.tenant_id,
                owner_id=excluded.owner_id,
                provider=excluded.provider,
                risk_score=excluded.risk_score,
                region=excluded.region,
                raw_metadata=excluded.raw_metadata
            """,
            (
                r["asset_id"],
                r["name"],
                r["tenant_id"],
                r["owner_id"],
                r["provider"],
                r["risk_score"],
                r["region"],
                r["raw_metadata"],
            ),
        )
    conn.commit()


def get_tenant_risk_summary(conn: sqlite3.Connection) -> list[tuple]:
    cur = conn.cursor()
    cur.execute(
        """
        SELECT a.tenant_id, o.department, COUNT(a.asset_id), ROUND(AVG(a.risk_score), 2)
        FROM cloud_assets a
        JOIN asset_owners o ON a.owner_id = o.owner_id
        GROUP BY a.tenant_id, o.department
        ORDER BY a.tenant_id, o.department
        """
    )
    return cur.fetchall()


def run_pipeline(db_path: str = DB_PATH, base_url: str = API_BASE_URL) -> None:
    conn = init_db(db_path)
    save_assets(conn, [clean_record(r) for r in fetch_all_assets(base_url)])
    conn.close()


if __name__ == "__main__":
    run_pipeline()
    print("Pipeline finished.")
