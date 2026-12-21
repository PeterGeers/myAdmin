import os

# Load environment variables from .env file
# Look in parent directory if .env not found in current directory (for when running from src/)
from pathlib import Path

import yaml
from dotenv import load_dotenv
from flasgger import Swagger
from flask import Flask, jsonify, request, send_from_directory
from flask_cors import CORS

# Route root logging to stdout BEFORE importing modules that call
# logging.basicConfig() at import time (database, scalability_manager,
# pattern_cache, scalability_routes). Those default to stderr and only the first
# configuration wins, which makes Railway tag INFO lines as errors. This import
# must stay first among the local imports; the `isort: split` below keeps it
# pinned there instead of being alphabetically re-sorted after `database`.
import logging_setup  # noqa: F401

# isort: split
from actuals_routes import actuals_bp
from admin_routes import admin_bp
from audit_routes import audit_bp
from bnb_routes import bnb_bp
from config import Config
from database import DatabaseManager
from dialect_helpers import dialect
from error_handlers import configure_logging, register_error_handlers
from pattern_storage_routes import pattern_storage_bp
from pdf_processor import PDFProcessor
from performance_optimizer import performance_middleware, register_performance_endpoints
from reporting_routes import reporting_bp
from route_validator import check_route_conflicts
from routes.aangifte_ib_routes import aangifte_ib_bp
from routes.asset_routes import asset_bp
from routes.auth_routes import auth_bp
from routes.banking_routes import banking_bp
from routes.budget_ai_routes import budget_ai_bp
from routes.budget_routes import budget_bp
from routes.cache_routes import cache_bp
from routes.chart_of_accounts_io_routes import chart_of_accounts_io_bp
from routes.chart_of_accounts_routes import chart_of_accounts_bp
from routes.config_routes import config_bp
from routes.contact_routes import contact_bp
from routes.duplicate_detection_routes import duplicate_detection_bp
from routes.email_log_routes import email_log_bp
from routes.environment_routes import environment_bp
from routes.error_responses import error_payload
from routes.financial_reporting_routes import financial_reporting_bp
from routes.folder_routes import folder_bp
from routes.invoice_routes import invoice_bp
from routes.landing_page_routes import landing_page_bp
from routes.media_asset_routes import media_asset_bp
from routes.members_analytics_audit import members_analytics_audit_bp
from routes.members_sender_identity_routes import members_sender_identity_bp
from routes.missing_invoices_routes import missing_invoices_bp
from routes.parameter_admin_routes import parameter_admin_bp
from routes.pdf_validation_routes import pdf_validation_bp
from routes.pivot_routes import pivot_bp
from routes.product_routes import product_bp
from routes.signup_routes import signup_bp
from routes.static_routes import static_bp
from routes.storage import storage_bp
from routes.str_routes import str_bp
from routes.sysadmin_health import sysadmin_health_bp
from routes.sysadmin_routes import sysadmin_bp
from routes.system_health_routes import system_health_bp
from routes.tax_rate_admin_routes import tax_rate_admin_bp
from routes.tax_routes import tax_bp
from routes.tenant_admin_config import tenant_admin_config_bp
from routes.tenant_admin_credentials import tenant_admin_credentials_bp
from routes.tenant_admin_details import tenant_admin_details_bp
from routes.tenant_admin_email import tenant_admin_email_bp
from routes.tenant_admin_roles import tenant_admin_roles_bp
from routes.tenant_admin_scope import tenant_admin_scope_bp
from routes.tenant_admin_settings import tenant_admin_settings_bp
from routes.tenant_admin_storage import tenant_admin_storage_bp
from routes.tenant_admin_template_ai_routes import tenant_admin_template_ai_bp
from routes.tenant_admin_templates import tenant_admin_templates_bp
from routes.tenant_admin_users import tenant_admin_users_bp
from routes.tenant_function_routes import tenant_function_bp
from routes.user_routes import user_bp
from routes.verification_routes import verification_bp
from routes.year_end_config_routes import year_end_config_bp
from routes.year_end_routes import year_end_bp
from routes.zzp_debtor_routes import zzp_debtor_bp
from routes.zzp_device_public_routes import zzp_device_public_bp
from routes.zzp_device_token_routes import zzp_device_bp
from routes.zzp_routes import zzp_bp
from routes.zzp_time_routes import zzp_time_bp
from routes.zzp_trip_import_export_routes import zzp_trip_io_bp
from routes.zzp_trip_routes import zzp_trip_bp
from runtime_flags import resolve_debug_flag
from scalability_routes import scalability_bp
from security_audit import SecurityAudit, register_security_endpoints
from services.admin_surface_registry import validate_admin_surface_registry
from services.function_registry import validate_function_registry
from str_channel_routes import str_channel_bp
from str_invoice_routes import str_invoice_bp
from tenant_admin_routes import tenant_admin_bp
from tenant_module_routes import tenant_module_bp
from transaction_logic import TransactionLogic
from utils.path_security import is_within_base

env_path = Path(__file__).parent.parent / ".env"
load_dotenv(dotenv_path=env_path)


# Create Flask app without static folder to prevent route conflicts
app = Flask(__name__, static_folder=None)

# Configure Flask-Babel for internationalization
app.config["BABEL_DEFAULT_LOCALE"] = "nl"
app.config["BABEL_TRANSLATION_DIRECTORIES"] = "translations"

# Initialize Flask-Babel
from i18n import init_babel

babel = init_babel(app)

# Configure timeouts for long-running operations and scalability
app.config["SEND_FILE_MAX_AGE_DEFAULT"] = 0
app.config["PERMANENT_SESSION_LIFETIME"] = 300  # 5 minutes

# Scalability configurations
app.config["MAX_CONTENT_LENGTH"] = 100 * 1024 * 1024  # 100MB max file size
app.config["JSONIFY_PRETTYPRINT_REGULAR"] = (
    False  # Disable pretty printing for performance
)
app.config["JSON_SORT_KEYS"] = False  # Disable key sorting for performance

# Initialize rate limiter (used by signup routes)
from shared_limiter import init_limiter

init_limiter(app)

# The active environment (TEST vs PRODUCTION) is selected solely by the APP_ENV env var.

# Connection pool: ONE pool, sized from DB_POOL_SIZE (spec B3 / D2).
# This used to be a cosmetic `scalability_manager = None` plus a "disabled" print, while
# DatabaseManager._use_scalability stayed True and the manager was built anyway. There is
# no local copy any more: the database layer is the single source of truth and /api/health
# reads it live.

build_folder = os.path.join(
    os.path.dirname(os.path.abspath(__file__)), "..", "..", "frontend", "build"
)

# Register API blueprints IMMEDIATELY after app creation
app.register_blueprint(reporting_bp, url_prefix="/api/reports")
app.register_blueprint(aangifte_ib_bp, url_prefix="/api/reports")
app.register_blueprint(financial_reporting_bp, url_prefix="/api/reports")
app.register_blueprint(actuals_bp, url_prefix="/api/reports")
app.register_blueprint(bnb_bp, url_prefix="/api/bnb")
app.register_blueprint(str_channel_bp, url_prefix="/api/str-channel")
app.register_blueprint(str_invoice_bp, url_prefix="/api/str-invoice")
app.register_blueprint(missing_invoices_bp)
app.register_blueprint(audit_bp)
app.register_blueprint(admin_bp)
app.register_blueprint(pattern_storage_bp)
app.register_blueprint(scalability_bp)
app.register_blueprint(tenant_admin_bp)
app.register_blueprint(tenant_module_bp)
app.register_blueprint(tenant_function_bp)  # Tenant optional function toggles
app.register_blueprint(sysadmin_bp)
app.register_blueprint(tenant_admin_users_bp)
app.register_blueprint(tenant_admin_roles_bp)
app.register_blueprint(tenant_admin_scope_bp)
app.register_blueprint(tenant_admin_credentials_bp)
app.register_blueprint(tenant_admin_storage_bp)
app.register_blueprint(tenant_admin_settings_bp)
app.register_blueprint(tenant_admin_config_bp)
app.register_blueprint(tenant_admin_templates_bp)
app.register_blueprint(tenant_admin_template_ai_bp)
app.register_blueprint(tenant_admin_details_bp)
app.register_blueprint(tenant_admin_email_bp)
# NOTE: the Flask `members_mail_bp` (`POST /api/members/mail-set`) was RETIRED
# (mail-spec task 4.1, R1): Members mail is a SAM module and sends on the SAM
# plane (steering 35 rule 5a) via `POST /members/mail/send` → SQS → worker → SES.
# The shared `SESEmailService` it used remains for the other Flask mail features
# (tenant-admin email, ZZP invoice mail).
app.register_blueprint(
    members_sender_identity_bp
)  # Members tenant sender identity verify/activate (members:admin, R0 §6.2)
app.register_blueprint(
    members_analytics_audit_bp
)  # Member analytics client-side export/PDF audit (members:export)
app.register_blueprint(verification_bp)  # SES email verification management
app.register_blueprint(parameter_admin_bp)  # Parameter-driven config admin
app.register_blueprint(tax_rate_admin_bp)  # Tax rate admin
app.register_blueprint(contact_bp)  # Shared contact registry (ZZP)
app.register_blueprint(product_bp)  # Shared product registry (ZZP)
app.register_blueprint(zzp_bp)  # ZZP module routes
app.register_blueprint(zzp_time_bp)  # ZZP time tracking routes
app.register_blueprint(zzp_debtor_bp)  # ZZP debtor/creditor routes
app.register_blueprint(zzp_trip_bp)  # ZZP trip/vehicle routes
app.register_blueprint(zzp_device_bp)  # ZZP device pairing (B2)
app.register_blueprint(zzp_device_public_bp)  # ZZP paired-device public edge (B4b)
app.register_blueprint(zzp_trip_io_bp)  # ZZP trip import/export routes
app.register_blueprint(
    storage_bp
)  # S3 storage endpoints (pre-signed URLs, logo upload)
app.register_blueprint(media_asset_bp)  # Media asset management endpoints
app.register_blueprint(email_log_bp)
app.register_blueprint(auth_bp)
app.register_blueprint(sysadmin_health_bp, url_prefix="/api/sysadmin/health")
app.register_blueprint(system_health_bp)  # System health and status endpoints
app.register_blueprint(cache_bp)  # Cache management endpoints
app.register_blueprint(folder_bp)  # Folder management endpoints
app.register_blueprint(invoice_bp)  # Invoice processing endpoints
app.register_blueprint(banking_bp)  # Banking transaction processing endpoints
app.register_blueprint(str_bp)  # STR and pricing endpoints
app.register_blueprint(tax_bp)  # Tax processing endpoints (BTW, tourist tax)
app.register_blueprint(pdf_validation_bp)  # PDF validation endpoints
app.register_blueprint(duplicate_detection_bp)  # Duplicate detection endpoints
app.register_blueprint(chart_of_accounts_bp)  # Chart of Accounts management endpoints
app.register_blueprint(chart_of_accounts_io_bp)  # Chart of Accounts import/export
app.register_blueprint(asset_bp)  # Asset administration endpoints
app.register_blueprint(pivot_bp)  # Pivot Views endpoints
app.register_blueprint(year_end_config_bp)  # Year-end configuration endpoints
app.register_blueprint(year_end_bp)  # Year-end closure endpoints
app.register_blueprint(budget_bp)  # Budget management endpoints
app.register_blueprint(budget_ai_bp)  # Budget AI & copy endpoints

app.register_blueprint(user_bp)  # User-specific endpoints (language preferences)
app.register_blueprint(signup_bp)  # Public trial signup endpoints
app.register_blueprint(config_bp)  # Public configuration endpoints
app.register_blueprint(environment_bp)  # Backend environment/health report (Req 6)
app.register_blueprint(landing_page_bp)  # Landing page CMS + public endpoints
app.register_blueprint(static_bp)  # Static file serving (must be registered last)

# Validate function registry at startup (fails fast if misconfigured)
validate_function_registry()

# Validate the admin-surface registry + every module's `admin` declaration at
# startup (fails fast: a broken surface/panel/capability/typed-editor reference
# must never reach a Tenant_Admin as a half-configured dashboard).
validate_admin_surface_registry()

# Serve documentation site (built by MkDocs)
# Railway/Docker: /app/docs-site (copied into backend/ folder)
# Local Docker: /app/docs-site (via volume mount ./docs/site:/app/docs-site)
# Local dev: ../../docs/site (relative to backend/src/)
_app_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
docs_site_path = os.path.join(_app_root, "docs-site")
if not os.path.isdir(docs_site_path):
    # Fallback for local development (docs/ at project root)
    docs_site_path = os.path.join(_app_root, "..", "docs", "site")


@app.route("/docs/")
@app.route("/docs/<path:path>")
def serve_docs(path="index.html"):
    """Serve the MkDocs documentation site, embeddable in iframe."""
    try:
        abs_docs_path = os.path.abspath(docs_site_path)
        # Containment guard: the user-supplied <path:path> is joined onto the docs
        # root, so canonicalize the result (realpath resolves ../ traversal and
        # symlinks) and confirm it stays inside abs_docs_path BEFORE any os.path.*
        # probe or send_from_directory. A traversal escape is rejected as 404
        # (CodeQL py/path-injection).
        full_path = os.path.join(abs_docs_path, path)
        if not is_within_base(full_path, abs_docs_path):
            return jsonify({"error": "Documentation not found"}), 404
        # If path is a directory, serve its index.html
        if os.path.isdir(full_path):
            path = os.path.join(path, "index.html")
        response = send_from_directory(abs_docs_path, path)
        # Allow embedding in iframe from any origin (needed for help drawer)
        response.headers["X-Frame-Options"] = "ALLOWALL"
        response.headers["Content-Security-Policy"] = ""
        return response
    except Exception:
        return jsonify({"error": "Documentation not found"}), 404


# Report the pool we actually built, once, from the database layer (spec B3 / D2).
# The blueprints above have already instantiated DatabaseManager, so the kind is final.
from services.database_connection import (
    pool_kind as _pool_kind,
)
from services.database_connection import (
    pool_size as _pool_size,
)

print(f"database pool: {_pool_kind()} size={_pool_size()}", flush=True)

# Cache hygiene (spec B3 / D7): sweep idle tenants on a timer, not only when someone
# happens to call get_data(). Idempotent, so a reload-safe call is harmless.
from mutaties_cache import start_eviction_sweeper

start_eviction_sweeper()

# Set config for folder_bp (after config is instantiated)
# This is done later after config is created

# Set config for str_bp - import here, call later after UPLOAD_FOLDER is defined
from routes.str_routes import set_config as set_str_config

# Configure Swagger UI
swagger_config = {
    "headers": [],
    "specs": [
        {
            "endpoint": "apispec_1",
            "route": "/apispec_1.json",
            "rule_filter": lambda rule: True,  # all in
            "model_filter": lambda tag: True,  # all in
        }
    ],
    "static_url_path": "/flasgger_static",
    "swagger_ui": True,
    "specs_route": "/apidocs/",
}

# Load OpenAPI spec from YAML file
try:
    # Use the organized OpenAPI spec in openapi/ directory
    spec_path = os.path.join(os.path.dirname(__file__), "openapi", "openapi_spec.yaml")
    with open(spec_path, "r") as f:
        template = yaml.safe_load(f)
    app.config["SWAGGER"] = {
        "title": "myAdmin API",
        "uiversion": 3,
        "specs_route": "/apidocs/",
        "openapi": "3.0.2",
    }
    swagger = Swagger(app, template=template)
except Exception as e:
    print(f"Warning: Could not load OpenAPI spec: {e}")
    swagger = Swagger(app, config=swagger_config)

# CORS Policy Hardening (Security Requirement 5)
# Explicit allowlist from environment variable — no wildcard, no "null"
ALLOWED_ORIGINS = [
    origin.strip()
    for origin in os.getenv(
        "ALLOWED_ORIGINS",
        "https://myadmin.jabaki.nl,https://petergeers.github.io,https://d3le4vf2nffsil.cloudfront.net",
    ).split(",")
    if origin.strip()
]

# Add development origins only in non-production environments
if os.getenv("RAILWAY_ENVIRONMENT") != "production":
    ALLOWED_ORIGINS.extend(["http://localhost:3000", "http://localhost:3001"])

CORS(
    app,
    resources={
        # B4b — the paired-device edge. A *public* route family (no session) authenticated by
        # the X-Device-Token header and consumed by the SPA itself (device mode on the phone),
        # so it needs the app origins/headers AND credentials — unlike the broad public-intake
        # rule below, which serves tenant forms from *.jabaki.nl with only Content-Type and no
        # credentials. Without this, the phone's preflight on /api/public/zzp/* is rejected by
        # the broad rule and the device gate shows "Geen verbinding" (no request ever reaches
        # the route). Flask-CORS sorts resources longest-first and keeps the first match, so
        # this longer, more specific regex wins for /api/public/zzp/*.
        r"/api/public/zzp/*": {
            "origins": ALLOWED_ORIGINS,
            "methods": ["GET", "POST", "OPTIONS"],
            "allow_headers": [
                "Content-Type",
                "X-Device-Token",
                "X-Language",
                "X-Frontend-URL",
            ],
            "supports_credentials": True,
            "expose_headers": ["Content-Type"],
            "vary_header": True,
        },
        r"/api/public/*": {
            "origins": r"https://.*\.jabaki\.nl",
            "methods": ["GET", "POST", "OPTIONS"],
            "allow_headers": ["Content-Type"],
            "supports_credentials": False,
            "vary_header": True,
        },
        r"/api/*": {
            "origins": ALLOWED_ORIGINS,
            "methods": ["GET", "POST", "PUT", "DELETE", "OPTIONS"],
            "allow_headers": [
                "Content-Type",
                "Authorization",
                "X-Tenant",
                "X-Language",
                "X-CSRF-Token",
                "X-Frontend-URL",
            ],
            "supports_credentials": True,
            "expose_headers": ["Content-Type", "Authorization"],
            "vary_header": True,  # Adds Vary: Origin for cache correctness
        },
    },
)

# Configure logging
logger = configure_logging(app)

# Register error handlers
register_error_handlers(app)

# Add performance middleware
performance_middleware(app)

# Register performance endpoints
register_performance_endpoints(app)

# Add security middleware and endpoints
security_audit = SecurityAudit()
security_audit.create_security_middleware(app)
register_security_endpoints(app)

# In-memory cache for uploaded files to prevent duplicates during session
upload_cache = {}

config = Config()
processor = PDFProcessor()
transaction_logic = TransactionLogic()

# Set config for folder_bp (must be after config is instantiated)
from routes.folder_routes import set_config

set_config(config)

UPLOAD_FOLDER = "uploads"
ALLOWED_EXTENSIONS = {"pdf", "jpg", "jpeg", "png", "csv", "mhtml", "eml"}

# Set config for str_bp (must be after UPLOAD_FOLDER is defined)
set_str_config(UPLOAD_FOLDER)

# Set logger for tax_bp
from routes.tax_routes import (
    set_logger as set_tax_logger,
)

set_tax_logger(logger)

# Set logger for reporting_bp
from reporting_routes import (
    set_logger as set_reporting_logger,
)

set_reporting_logger(logger)

# Set logger for aangifte_ib_bp
from routes.aangifte_ib_routes import (
    set_logger as set_aangifte_ib_logger,
)

set_aangifte_ib_logger(logger)

# Set logger for financial_reporting_bp
import sys

from routes.financial_reporting_routes import (
    set_logger as set_fin_reporting_logger,
)

set_fin_reporting_logger(logger)

# Initialize pivot registry from database schema (must run at startup)
# Retry a few times to handle Docker race condition where MySQL isn't ready yet.
_pivot_registry_ok = False
for _attempt in range(5):
    try:
        from services.parameter_service import ParameterService as _PivotParamService
        from services.pivot_service import build_registry_from_db

        _pivot_db = DatabaseManager()
        _pivot_ps = _PivotParamService(_pivot_db)
        build_registry_from_db(_pivot_db, _pivot_ps)
        print("✅ Pivot registry initialized from database schema", flush=True)
        _pivot_registry_ok = True
        break
    except Exception as e:
        if _attempt < 4:
            import time as _time

            print(
                f"⚠️ Pivot registry init attempt {_attempt + 1}/5 failed ({e}), retrying in 3s...",
                flush=True,
            )
            _time.sleep(3)
        else:
            print(
                f"⚠️ Pivot registry initialization failed after 5 attempts: {e}",
                flush=True,
            )

if not os.path.exists(UPLOAD_FOLDER):
    os.makedirs(UPLOAD_FOLDER)


def allowed_file(filename):
    return "." in filename and filename.rsplit(".", 1)[1].lower() in ALLOWED_EXTENSIONS


def check_for_early_duplicates(filename, folder_name, drive_result):
    """
    Check for duplicate files before processing to prevent unnecessary work.
    This is an early check based on filename and folder.
    """
    try:
        # Initialize database connection
        db = DatabaseManager()

        # Check if this exact file already exists in the database
        # Look for transactions with the same filename in Ref4 and same folder in ReferenceNumber
        query = f"""
            SELECT ID, TransactionDate, TransactionAmount, TransactionDescription, Ref3, Ref4
            FROM mutaties 
            WHERE Ref4 = %s 
            AND ReferenceNumber = %s
            AND TransactionDate > ({dialect.current_date()} - INTERVAL 6 MONTH)
            ORDER BY ID DESC
            LIMIT 5
        """

        results = db.execute_query(query, (filename, folder_name), fetch=True)

        if results and len(results) > 0:
            # Found potential duplicates
            duplicate_info = {
                "has_duplicates": True,
                "duplicate_count": len(results),
                "existing_transactions": [],
            }

            for result in results:
                duplicate_info["existing_transactions"].append(
                    {
                        "id": result.get("ID"),
                        "date": str(result.get("TransactionDate", "")),
                        "amount": float(result.get("TransactionAmount", 0)),
                        "description": result.get("TransactionDescription", ""),
                        "file_url": result.get("Ref3", ""),
                        "filename": result.get("Ref4", ""),
                    }
                )

            return {
                "has_duplicates": True,
                "message": f'File "{filename}" already exists in folder "{folder_name}". Found {len(results)} matching transactions.',
                "duplicate_info": duplicate_info,
            }

        return {
            "has_duplicates": False,
            "message": "No duplicates found",
            "duplicate_info": None,
        }

    except Exception as e:
        print(f"Error in early duplicate check: {e}", flush=True)
        # On error, allow processing to continue (graceful degradation)
        return {
            "has_duplicates": False,
            "message": f"Duplicate check failed: {e}",
            "duplicate_info": None,
        }


# Serve static files
# MOVED TO: routes/static_routes.py (static_bp)
# All static file serving routes have been extracted to the static_routes blueprint

# Folder management routes moved to: routes/folder_routes.py (Phase 1.4)
# - /api/folders
# - /api/create-folder

# System health routes moved to: routes/system_health_routes.py (Phase 1.2)
# - /api/test
# - /api/status
# - /api/str/test
# - /api/health
# - /api/google-drive/token-health

# Scalability routes moved to: scalability_routes.py (Phase 5.2)
# - /api/scalability/status
# - /api/scalability/database
# - /api/scalability/performance

# Cache management routes moved to: routes/cache_routes.py (Phase 1.3)
# - /api/cache/warmup
# - /api/cache/status
# - /api/cache/refresh
# - /api/cache/invalidate
# - /api/bnb-cache/status
# - /api/bnb-cache/refresh
# - /api/bnb-cache/invalidate

# Folder management routes moved to: routes/folder_routes.py (Phase 1.4)
# - /api/create-folder

# Invoice processing routes moved to: routes/invoice_routes.py (Phase 2.2)
# - /api/upload
# - /api/approve-transactions


@app.errorhandler(500)
def handle_500(e):
    # Log the full exception (with stack) server-side under a correlation error_id
    # and return only a generic message + that id to the client (never str(e) —
    # CodeQL py/stack-trace-exposure).
    payload = error_payload(e, "Internal server error", include_success=False)
    return jsonify(payload), 500


# Banking processor routes moved to: routes/banking_routes.py (Phase 3.2)
# - /api/banking/scan-files
# - /api/banking/process-files
# - /api/banking/check-sequences
# - /api/banking/apply-patterns
# - /api/banking/save-transactions
# - /api/banking/lookups
# - /api/banking/mutaties
# - /api/banking/filter-options
# - /api/banking/update-mutatie
# - /api/banking/check-accounts
# - /api/banking/check-sequence
# - /api/banking/check-revolut-balance
# - /api/banking/check-revolut-balance-debug
# - /api/banking/migrate-revolut-ref2

# STR (Short-Term Rental) and Pricing routes moved to: routes/str_routes.py (Phase 4.1)
# - /api/str/upload
# - /api/str/save
# - /api/str/write-future
# - /api/str/import-payout
# - /api/str/summary
# - /api/str/future-trend
# - /api/pricing/generate
# - /api/pricing/recommendations
# - /api/pricing/historical
# - /api/pricing/listings
# - /api/pricing/multipliers

# Tax processing routes moved to: routes/tax_routes.py (Phase 4.2)
# - /api/btw/generate-report
# - /api/btw/save-transaction
# - /api/btw/upload-report
# - /api/toeristenbelasting/generate-report
# - /api/toeristenbelasting/available-years

# PDF validation routes moved to: routes/pdf_validation_routes.py (Phase 5.1)
# - /api/pdf/validate-urls-stream
# - /api/pdf/validate-urls
# - /api/pdf/update-record
# - /api/pdf/get-administrations
# - /api/pdf/validate-single-url


# Aangifte IB (Income Tax) Report endpoint
# Aangifte IB routes moved to: reporting_routes.py (Phase 5.3)
# - /api/reports/aangifte-ib
# - /api/reports/aangifte-ib-details
# - /api/reports/aangifte-ib-export
# - /api/reports/aangifte-ib-xlsx-export
# - /api/reports/aangifte-ib-xlsx-export-stream

# Duplicate detection routes moved to: routes/duplicate_detection_routes.py (Phase 5.3)
# - /api/check-duplicate
# - /api/log-duplicate-decision
# - /api/handle-duplicate-decision

if __name__ == "__main__":
    print("Starting Flask development server...")
    print("For production, use: waitress-serve --host=127.0.0.1 --port=5000 wsgi:app")

    # Wire the single authoritative environment selector (APP_ENV) alongside the
    # existing startup checks. This runs on the REAL startup path only (not at module
    # import), so the test suite can still import `app` without APP_ENV set. It parses
    # APP_ENV (fail-fast on unset/unknown — Req 1.3), resolves the per-plane config
    # into app.config["RESOLVED_ENV"] (Req 2.1, 2.3), and runs the fail-fast
    # Consistency_Guard (Phase 1, task 9.1 — an inconsistent environment raises and
    # refuses to start). validate_function_registry() already ran at import; this
    # adds environment validation to the startup-check sequence.
    from environment.bootstrap import bootstrap_environment

    bootstrap_environment(app)

    # Validate routes before starting
    if not check_route_conflicts(app):
        print("ERROR: Route conflicts detected. Fix before starting.")
        sys.exit(1)

    # Add request logging
    @app.before_request
    def log_request():
        if request.path.startswith("/api/"):
            try:
                print(f"API Request: {request.method} {request.path}", flush=True)
            except (OSError, UnicodeError):
                print("API Request: [logging error]", flush=True)

    # Plan expiry check — block expired trial tenants from data endpoints
    @app.before_request
    def check_plan_expiry():
        # Only check tenant-specific API routes (not sysadmin, signup, health, static)
        skip_prefixes = (
            "/api/sysadmin",
            "/api/signup",
            "/api/health",
            "/api/system",
            "/static",
            "/api/tenant-admin",
        )
        if not request.path.startswith("/api/") or any(
            request.path.startswith(p) for p in skip_prefixes
        ):
            return None
        if request.method == "OPTIONS":
            return None

        tenant = request.headers.get("X-Tenant")
        if not tenant:
            return None

        try:
            from database import DatabaseManager as PlanDB

            db = PlanDB()
            result = db.execute_query(
                "SELECT plan, plan_expires_at FROM tenants WHERE administration = %s",
                (tenant,),
                fetch=True,
            )
            if result and result[0].get("plan") == "trial":
                expires = result[0].get("plan_expires_at")
                if expires:
                    from datetime import datetime

                    if datetime.now() > expires:
                        return jsonify(
                            {
                                "error": "Trial expired",
                                "message": "Your trial period has expired. Please contact support to upgrade.",
                                "plan": "trial",
                                "expired_at": expires.isoformat(),
                            }
                        ), 403
        except Exception as e:
            # Don't block requests if plan check fails
            print(f"Plan check error (non-blocking): {e}", flush=True)

    # Get host from environment variable, default to 0.0.0.0 for Docker
    host = os.getenv("FLASK_RUN_HOST", "0.0.0.0")
    port = int(os.getenv("FLASK_RUN_PORT", "5000"))
    # Fail closed: FLASK_DEBUG defaults to OFF and a production environment name
    # forces it off, so a forgotten env var can never start the Werkzeug
    # interactive debugger on 0.0.0.0 (security-assessment-2026-12-08, task 2 /
    # RT-5). Production does not use this path — Railway runs waitress.
    debug = resolve_debug_flag()

    print(f"Starting Flask on {host}:{port} (debug={debug})")
    app.run(debug=debug, port=port, host=host, threaded=True)
