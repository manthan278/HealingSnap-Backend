import json
from sqlalchemy.orm import Session
from pathlib import Path
import sys
import logging

from apps.database import get_db
from fixtures.models import Specialty

# Configure logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


def load_specialties(db: Session, fixture_path: str = "fixtures/specialties.json"):
    """
    Load specialties from a JSON file into the database.
    """
    fixture_file = Path(fixture_path)
    if not fixture_file.exists():
        logger.error(f"Fixture file {fixture_path} not found.")
        return

    with fixture_file.open('r', encoding='utf-8') as f:
        data = json.load(f)

    specialties = data.get("specialties", [])
    if not specialties:
        logger.warning("No specialties found in the JSON file.")
        return

    added = 0
    existing = 0

    for entry in specialties:
        specialty_id = entry.get("id")
        name = entry.get("name", "").strip()

        if not name:
            logger.warning(f"Invalid entry skipped: {entry}")
            continue

        # Check if specialty already exists by name
        existing_specialty = db.query(Specialty).filter(Specialty.name == name).first()

        if not existing_specialty:
            specialty = Specialty(
                id=specialty_id,  # Using the provided ID
                name=name
            )
            db.add(specialty)
            added += 1
            logger.info(f"Added specialty: {name}")
        else:
            existing += 1
            logger.info(f"Specialty already exists: {name}")

    try:
        db.commit()
        logger.info(f"Specialty loading complete. Added: {added}, Existing: {existing}")
    except Exception as e:
        db.rollback()
        logger.error(f"An error occurred during commit: {e}")
        sys.exit(1)


def main():
    """
    Main function to execute the fixture loading.
    """
    db = next(get_db())
    try:
        load_specialties(db)
    except Exception as e:
        logger.error(f"An error occurred: {e}")
        sys.exit(1)
    finally:
        db.close()


if __name__ == "__main__":
    main()
