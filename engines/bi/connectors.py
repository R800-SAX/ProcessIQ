import ipaddress
import os
import re
import socket
import sqlite3
import urllib.parse
import uuid

import pandas as pd
import requests
from flask import current_app
from sqlalchemy import create_engine, text
from werkzeug.utils import secure_filename

BI_ALLOWED_EXT = {".csv", ".xlsx", ".json", ".parquet"}


def bi_storage_dir() -> str:
    d = os.path.join(current_app.instance_path, "bi_datasets")
    os.makedirs(d, exist_ok=True)
    return d


def resolve_bi_path(storage_key: str) -> str:
    if not re.fullmatch(r"[a-f0-9]{32}\.(parquet|csv)", storage_key):
        raise ValueError("Invalid BI dataset storage key.")
    return os.path.join(bi_storage_dir(), storage_key)


def detect_schema(df: pd.DataFrame) -> list[dict]:
    """Detect column names, logical BI types, and null counts."""
    schema = []
    for col in df.columns:
        s = df[col]
        dtype_str = str(s.dtype)
        if pd.api.types.is_bool_dtype(s):
            logical = "boolean"
        elif pd.api.types.is_numeric_dtype(s):
            logical = "numeric"
        elif pd.api.types.is_datetime64_any_dtype(s):
            logical = "datetime"
        else:
            # Try sampling datetime parse on non-null strings
            sample = s.dropna().astype(str).head(20)
            if len(sample) > 0 and any(re.search(r"\d{4}-\d{2}-\d{2}", x) for x in sample):
                parsed = pd.to_datetime(sample, errors="coerce")
                logical = "datetime" if parsed.notna().mean() >= 0.8 else "text"
            else:
                logical = "text"
        schema.append(
            {
                "name": str(col),
                "dtype": dtype_str,
                "logical_type": logical,
                "null_count": int(s.isna().sum()),
                "unique_count": int(s.nunique(dropna=True)),
            }
        )
    return schema


def read_bi_file_to_df(file_storage) -> tuple[pd.DataFrame, str]:
    """Parse CSV, XLSX, JSON, or Parquet upload into a DataFrame."""
    filename = secure_filename(file_storage.filename or "data.csv")
    ext = os.path.splitext(filename)[1].lower()
    if ext not in BI_ALLOWED_EXT:
        raise ValueError(f"Unsupported BI file type '{ext}'. Supported: CSV, XLSX, JSON, Parquet.")

    tmp_path = os.path.join(bi_storage_dir(), f"tmp_{uuid.uuid4().hex}{ext}")
    file_storage.save(tmp_path)
    try:
        if ext == ".csv":
            df = pd.read_csv(tmp_path)
        elif ext == ".xlsx":
            df = pd.read_excel(tmp_path, engine="openpyxl")
        elif ext == ".json":
            df = pd.read_json(tmp_path)
        else:
            df = pd.read_parquet(tmp_path)
    finally:
        if os.path.exists(tmp_path):
            os.remove(tmp_path)
    return df, ext.lstrip(".")


def validate_safe_external_url(url: str) -> None:
    """Prevent SSRF by blocking non-HTTP(S) schemes and private/loopback/link-local IPs."""
    parsed = urllib.parse.urlparse(url)
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        raise ValueError("Only http/https URLs with a valid hostname are allowed.")
    host = parsed.hostname.lower()
    if host in {"localhost", "127.0.0.1", "::1", "0.0.0.0"}:
        raise ValueError("Access to loopback hosts is blocked.")
    try:
        infos = socket.getaddrinfo(host, None)
        for info in infos:
            ip = ipaddress.ip_address(info[4][0])
            if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved:
                raise ValueError("Access to private or internal network addresses is blocked.")
    except socket.gaierror as exc:
        raise ValueError(f"Unable to resolve hostname '{host}'.") from exc


def fetch_rest_api_df(url: str, headers: dict | None = None, data_path: str | None = None) -> pd.DataFrame:
    """Safely fetch JSON from an external REST API and normalize into a DataFrame."""
    validate_safe_external_url(url)
    resp = requests.get(url, headers=headers or {}, timeout=10)
    resp.raise_for_status()
    payload = resp.json()
    if data_path:
        for key in data_path.split("."):
            if isinstance(payload, dict) and key in payload:
                payload = payload[key]
    if isinstance(payload, list):
        return pd.json_normalize(payload)
    if isinstance(payload, dict):
        return pd.json_normalize([payload])
    raise ValueError("REST API response did not contain JSON objects or array.")


def fetch_database_df(conn_str: str, table_name: str, limit: int = 100000) -> pd.DataFrame:
    """Read a table from SQLite, MySQL, or PostgreSQL using safe identifier validation."""
    if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", table_name):
        raise ValueError("Invalid table name.")
    if conn_str.startswith("sqlite:///"):
        db_path = conn_str.replace("sqlite:///", "", 1)
        if not os.path.exists(db_path):
            raise ValueError("SQLite database file not found.")
        with sqlite3.connect(f"file:{db_path}?mode=ro", uri=True) as con:
            return pd.read_sql_query(f'SELECT * FROM "{table_name}" LIMIT {int(limit)}', con)
    if conn_str.startswith(("mysql+pymysql://", "postgresql://", "postgresql+psycopg2://")):
        engine = create_engine(conn_str, pool_pre_ping=True)
        with engine.connect() as con:
            return pd.read_sql_query(text(f"SELECT * FROM {table_name} LIMIT :lim"), con, params={"lim": int(limit)})
    raise ValueError("Unsupported database connection scheme.")


def save_bi_dataframe(df: pd.DataFrame) -> str:
    """Persist DataFrame as Parquet and return storage_key."""
    key = f"{uuid.uuid4().hex}.parquet"
    path = resolve_bi_path(key)
    df.to_parquet(path, index=False)
    return key


def load_bi_dataframe(storage_key: str) -> pd.DataFrame:
    """Load persisted Parquet/CSV DataFrame."""
    path = resolve_bi_path(storage_key)
    if path.endswith(".parquet"):
        return pd.read_parquet(path)
    return pd.read_csv(path)
