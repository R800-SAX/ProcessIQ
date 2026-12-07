import os
import ssl

import certifi
import pymysql

TIDB_HOST = "gateway01.ap-southeast-1.prod.aws.tidbcloud.com"
TIDB_PORT = 4000
TIDB_DATABASE = "test"


def test_connection():
    username = os.environ.get("TIDB_USERNAME", "").strip()
    password = os.environ.get("TIDB_PASSWORD", "")

    missing = []
    if not username:
        missing.append("TIDB_USERNAME")
    if not password:
        missing.append("TIDB_PASSWORD")

    if missing:
        print(
            "[ERROR] Missing required environment variable(s): "
            + ", ".join(missing)
        )
        print(
            "Set TIDB_USERNAME and TIDB_PASSWORD in your current PowerShell session "
            "and re-run this script."
        )
        return 1

    connection = None

    try:
        print("Connecting to ProcessIQ Cloud Database...")
        print(f"Host: {TIDB_HOST}:{TIDB_PORT} | Database: {TIDB_DATABASE} | User: {username}")

        connection = pymysql.connect(
            host=TIDB_HOST,
            port=TIDB_PORT,
            user=username,
            password=password,
            database=TIDB_DATABASE,
            ssl_verify_cert=True,
            ssl_verify_identity=True,
            ssl_ca=certifi.where(),
            connect_timeout=15,
        )

        print("[SUCCESS] Database connected successfully!")

        with connection.cursor() as cursor:
            cursor.execute("SELECT VERSION()")
            print("Database Version:", cursor.fetchone()[0])

            cursor.execute("SELECT DATABASE()")
            print("Connected Database:", cursor.fetchone()[0])

            cursor.execute("SELECT 1")
            print("Connection Test:", cursor.fetchone()[0])

        print("[SUCCESS] All connectivity tests passed.")
        return 0

    except ssl.SSLError as e:
        print("[ERROR] SSL/TLS verification failed.")
        print(
            "Verify your system clock, certifi CA bundle, and that the host matches "
            "the TiDB Cloud TLS certificate."
        )
        print(str(e))
        return 1

    except pymysql.err.OperationalError as e:
        code = e.args[0] if e.args else None
        msg = str(e)

        if code == 1045:
            print("[ERROR] Authentication failed (MySQL error 1045: Access denied).")
            print(
                "Check that TIDB_USERNAME matches the exact username from the TiDB Cloud "
                "dashboard (including cluster prefix, e.g., 4MQrHyggkZjnL3S.root) and that "
                "TIDB_PASSWORD matches the current password without extra quotes."
            )
        elif "ssl" in msg.lower() or "certificate" in msg.lower() or "tls" in msg.lower():
            print("[ERROR] SSL/TLS connection error.")
        elif code in {2003, 2005, 2006, 2013}:
            print(
                f"[ERROR] Network or host connection error (code {code}). "
                "Check internet access, port 4000 outbound firewall rules, and TiDB Cloud IP allowlist."
            )
        else:
            print(f"[ERROR] Database operational error (code {code}).")

        print(msg)
        return 1

    except (OSError, TimeoutError) as e:
        print("[ERROR] Network error while reaching TiDB Cloud.")
        print("Check outbound access to gateway01.ap-southeast-1.prod.aws.tidbcloud.com:4000.")
        print(str(e))
        return 1

    except pymysql.MySQLError as e:
        print("[ERROR] MySQL client error.")
        print(str(e))
        return 1

    except Exception as e:  # noqa: BLE001
        print("[ERROR] Unexpected database connection error.")
        print(str(e))
        return 1

    finally:
        if connection is not None:
            connection.close()


if __name__ == "__main__":
    raise SystemExit(test_connection())
