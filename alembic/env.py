from logging.config import fileConfig
import os
import sys
from sqlalchemy import engine_from_config, pool
from alembic import context

# Add project root to sys.path to ensure packages are discoverable
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))

# Import your SQLAlchemy Base and models using absolute import
from apps.base import Base  # Ensure this import correctly references your Base
from apps.models import (
    User,
    LoginSession,
    PatientProfile,
    DoctorProfile,
    DoctorBankAccount,
    DoctorReview,
    DoctorHoliday,
    DoctorAvailability,
    Appointment,
    Payment,
    Prescription,
    Thread,
    ThreadMessages,
    CallLogs,
    Subscription
)
from fixtures.models import Language, Qualification, Specialty
from apps.super_admin.models import Banner

# Load environment variables from the specific .env file
from dotenv import load_dotenv
dotenv_path = os.path.join(os.path.dirname(__file__), '..', 'apps', '.env')
load_dotenv(dotenv_path=dotenv_path)

# this is the Alembic Config object, which provides access to values within the .ini file
config = context.config

# Interpret the config file for Python logging.
fileConfig(config.config_file_name)

# Fetch the DATABASE_URL from environment variables
original_db_url = os.getenv('DATABASE_URL', 'postgresql://postgres:password@localhost:5432/pharmacy_db')

print("Original DATABASE_URL:", original_db_url)  # Debug print

if not original_db_url:
    raise ValueError("DATABASE_URL environment variable is not set.")

# Escape '%' characters by replacing '%' with '%%'
escaped_db_url = original_db_url.replace('%', '%%')

# Set the escaped URL in the Alembic configuration
config.set_main_option('sqlalchemy.url', escaped_db_url)

# Set target metadata for 'autogenerate' support
target_metadata = Base.metadata
print("target_metadata:::: ", target_metadata)  # Debug print

for table_name in Base.metadata.tables:
    print(table_name)

def run_migrations_offline():
    """Run migrations in 'offline' mode."""
    url = config.get_main_option("sqlalchemy.url")
    context.configure(
        url=url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
    )

    with context.begin_transaction():
        context.run_migrations()

def run_migrations_online():
    """Run migrations in 'online' mode."""
    connectable = engine_from_config(
        config.get_section(config.config_ini_section),
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )

    with connectable.connect() as connection:
        context.configure(
            connection=connection,
            target_metadata=target_metadata
        )

        with context.begin_transaction():
            context.run_migrations()

if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
