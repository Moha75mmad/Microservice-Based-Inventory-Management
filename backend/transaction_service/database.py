import io
import os
import time

from fastapi.responses import JSONResponse
from sqlalchemy import create_engine, text
from sqlalchemy.exc import DBAPIError, OperationalError
from sqlalchemy.orm import declarative_base, sessionmaker

# Every service can access only its own database. The address is in the service's yaml file
DATABASE_URL = os.environ["DATABASE_URL"]

# Create the database engine (every service has at least three replicas, so the number of connections is limited)
engine = create_engine(
    # No temporary (overflow) connections: opening an encrypted connection is expensive and makes the service several times slower under load
    DATABASE_URL, pool_size=10, max_overflow=0, pool_pre_ping=True,
    # If the primary fails, a broken connection is noticed quickly
    connect_args={"connect_timeout": 3, "keepalives_idle": 5, "keepalives_interval": 2, "keepalives_count": 3, "tcp_user_timeout": 10000},
)

# SessionLocal gives access to the database
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

# Base class of the data models
Base = declarative_base()


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def init_db(attempts=60):
    """Creates the tables if they don't exist. The lock stops several replicas from doing it at the same time"""
    for n in range(attempts):
        try:
            with engine.begin() as connection:
                connection.execute(text("SELECT pg_advisory_xact_lock(4711)"))
                Base.metadata.create_all(connection)
            return
        except OperationalError:
            # The database is not up yet
            if n == attempts - 1:
                raise
            time.sleep(2)


def is_outage(error):
    """The database is down, or this server has just changed from primary to standby"""
    return isinstance(error, OperationalError) or error.connection_invalidated or getattr(error.orig, "pgcode", None) == "25006"


def handle_database_errors(app):
    """During the few seconds of a failover, the answer is 503 instead of 500"""
    @app.exception_handler(DBAPIError)
    def database_error(request, error):
        if not is_outage(error):
            raise error
        engine.dispose()
        return JSONResponse({"detail": "The database is not available right now. Try again in a moment."}, status_code=503)


def commit_with_next(db):
    """This commit does not wait for the disk. It becomes durable together with the next commit of the same job.

    Use it only when a normal commit follows in the same job. The databases of all services are in one PostgreSQL
    cluster with one sequential log. So once the next commit is durable, this one is too, and if the server fails halfway,
    the next commit never survives without this one. If the databases ever move to separate clusters, remove this function.
    """
    db.execute(text("SET LOCAL synchronous_commit = off"))


def load_csv(db, table, columns, content, **constants):
    """Bulk insert with COPY, which is much faster than INSERT for hundreds of thousands of rows. Returns the number of received and saved rows"""
    names = ", ".join(columns)
    db.execute(text(f"CREATE TEMP TABLE incoming ON COMMIT DROP AS SELECT {names} FROM {table} WITH NO DATA"))
    with db.connection().connection.cursor() as cursor:
        cursor.copy_expert(f"COPY incoming ({names}) FROM STDIN WITH (FORMAT csv)", io.BytesIO(content))
        received = cursor.rowcount
    extra = "".join(f", {c}" for c in constants)
    values = "".join(f", :{c}" for c in constants)
    saved = db.execute(text(f"INSERT INTO {table} ({names}{extra}) SELECT {names}{values} FROM incoming ON CONFLICT DO NOTHING"), constants).rowcount
    return received, saved
