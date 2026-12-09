import os

SECRET_KEY = os.environ.get("SUPERSET_SECRET_KEY", "finlake-demo-secret-key-change-me")

SQLALCHEMY_DATABASE_URI = (
    "postgresql+psycopg2://{user}:{password}@{host}:{port}/{db}".format(
        user=os.environ.get("POSTGRES_USER", "finlake"),
        password=os.environ.get("POSTGRES_PASSWORD", "finlake"),
        host=os.environ.get("POSTGRES_HOST", "postgres"),
        port=os.environ.get("POSTGRES_PORT", "5432"),
        db=os.environ.get("SUPERSET_DB", "superset"),
    )
)

TALISMAN_ENABLED = False
WTF_CSRF_ENABLED = True
FEATURE_FLAGS = {
    "ENABLE_TEMPLATE_PROCESSING": True,
}
SUPERSET_WEBSERVER_TIMEOUT = 300
CONTENT_SECURITY_POLICY_WARNING = False
