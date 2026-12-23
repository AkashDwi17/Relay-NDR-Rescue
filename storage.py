"""Case store for a single Relay service. SQL parameters always stay bound."""
import os
import sqlite3
from cryptography.fernet import InvalidToken


class StorageUnavailable(Exception):
    pass


class Store:
    def __init__(self, cipher):
        self.url = os.getenv("DATABASE_URL", "").strip()
        self.pg = bool(self.url)
        self.conn = None
        if self.pg:
            if not os.getenv("DATA_KEY"):
                raise RuntimeError("PostgreSQL requires a stable DATA_KEY")
            import psycopg
            from psycopg.conninfo import conninfo_to_dict

            try:
                params = conninfo_to_dict(self.url)
                if not self.url.startswith(("postgres://", "postgresql://")):
                    raise ValueError()
                if params.get("host") not in ("localhost", "127.0.0.1", "::1") and not params.get("host","").startswith("/"):
                    if params.get("sslmode") not in ("require", "verify-ca", "verify-full"):
                        raise ValueError()
            except (ValueError, psycopg.Error):
                raise RuntimeError("Use a PostgreSQL URL with sslmode=require or stronger") from None
            self._connect()
            self.execute("""CREATE TABLE IF NOT EXISTS cases(
                rowid BIGSERIAL UNIQUE, id TEXT PRIMARY KEY, event TEXT UNIQUE,
                contact TEXT, content BYTEA NOT NULL, lookup TEXT)""")
            self.execute("CREATE TABLE IF NOT EXISTS blocked(contact TEXT PRIMARY KEY)")
            self.execute("CREATE TABLE IF NOT EXISTS receipts(op TEXT PRIMARY KEY, payload BYTEA)")
            self.execute("CREATE TABLE IF NOT EXISTS relay_meta(name TEXT PRIMARY KEY, value BYTEA NOT NULL)")
            self.execute("INSERT INTO relay_meta VALUES('key_check',?) ON CONFLICT DO NOTHING",
                         (cipher.encrypt(b"relay"),))
            token = self.execute("SELECT value FROM relay_meta WHERE name='key_check'").fetchone()[0]
            try:
                cipher.decrypt(bytes(token))
            except InvalidToken:
                self.close()
                raise RuntimeError("Wrong DATA_KEY for this database. Restore the original key.") from None
        else:
            if os.getenv("REQUIRE_POSTGRES","").lower() == "true":
                raise RuntimeError("DATABASE_URL missing. Refusing temporary SQLite storage.")
            self.conn = sqlite3.connect(os.getenv("DB","desk.db"),check_same_thread=False)
            self.conn.executescript("""
                CREATE TABLE IF NOT EXISTS cases(id TEXT PRIMARY KEY, event TEXT UNIQUE, contact TEXT, content BLOB);
                CREATE TABLE IF NOT EXISTS blocked(contact TEXT PRIMARY KEY);
                CREATE TABLE IF NOT EXISTS receipts(op TEXT PRIMARY KEY, payload BLOB);
            """)
            if "lookup" not in [r[1] for r in self.conn.execute("pragma table_info(cases)")]:
                self.conn.execute("ALTER TABLE cases ADD COLUMN lookup TEXT")
        self.execute("CREATE INDEX IF NOT EXISTS cases_lookup ON cases(lookup)")
        self.execute("CREATE INDEX IF NOT EXISTS cases_contact ON cases(contact)")
        self.commit()

    def _connect(self):
        import psycopg
        try:
            self.conn = psycopg.connect(self.url, autocommit=True, connect_timeout=10,
                                        prepare_threshold=None)
        except psycopg.Error:
            raise StorageUnavailable("Cannot connect to PostgreSQL. Check DATABASE_URL.") from None

    def execute(self, sql, params=()):
        if not self.pg:
            return self.conn.execute(sql,params)
        import psycopg
        for attempt in range(2):
            if self.conn is None or self.conn.closed:
                self._connect()
            try:
                return self.conn.execute(sql.replace("?", "%s"),params)
            except (psycopg.OperationalError, psycopg.InterfaceError):
                self.close()
                # Only retry a read. A failed write may already have committed.
                if attempt or not sql.lstrip().lower().startswith("select"):
                    raise StorageUnavailable("PostgreSQL unavailable") from None
            except psycopg.Error:
                raise StorageUnavailable("PostgreSQL operation failed") from None

    def commit(self):
        if not self.pg:
            self.conn.commit()

    def close(self):
        if self.conn is not None:
            self.conn.close()
