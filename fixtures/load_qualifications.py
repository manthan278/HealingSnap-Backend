import json
from sqlalchemy.orm import Session
from pathlib import Path
import sys
import logging

from apps.database import get_db
from fixtures.models import Qualification

# Configure logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


def clean_string(s: str) -> str:
    """
    Remove unwanted characters like '\/' from the string.
    """
    return s.replace("\\/", "/")


def load_qualifications(db: Session, fixture_path: str = "fixtures/qualifications.json"):
    """
    Load qualifications from a JSON file into the database.
    """
    fixture_file = Path(fixture_path)
    if not fixture_file.exists():
        logger.error(f"Fixture file {fixture_path} not found.")
        return

    with fixture_file.open('r', encoding='utf-8') as f:
        data = json.load(f)

    qualifications = []

    # Normalize and clean data
    for table_name, entries in data.items():
        for entry in entries:
            # Determine category and degree based on keys
            if "Column1" in entry:
                # Assuming "Column1" indicates a general category
                category = "General"
                degree = entry.get("Column1", "").strip()
            else:
                # Extract the first key-value pair
                key = list(entry.keys())[0]
                value = entry[key].strip()
                category = clean_string(key)
                degree = clean_string(value)

            if not category or not degree:
                logger.warning(f"Invalid entry skipped: {entry}")
                continue

            # Avoid adding duplicates within the same load run
            if any(
                q.category == category and q.degree == degree for q in qualifications
            ):
                logger.warning(f"Duplicate entry in JSON skipped: {category} - {degree}")
                continue

            qualification = Qualification(
                category=category,
                degree=degree
            )
            qualifications.append(qualification)

    # Insert qualifications into the database
    added = 0
    existing = 0

    for qualification in qualifications:
        # Check if the qualification already exists
        existing_qualification = db.query(Qualification).filter(
            Qualification.category == qualification.category,
            Qualification.degree == qualification.degree
        ).first()

        if not existing_qualification:
            db.add(qualification)
            added += 1
            logger.info(f"Added qualification: {qualification.category} - {qualification.degree}")
        else:
            existing += 1
            logger.info(f"Qualification already exists: {qualification.category} - {qualification.degree}")

    try:
        db.commit()
        logger.info(f"Qualification loading complete. Added: {added}, Existing: {existing}")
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
        load_qualifications(db)
    except Exception as e:
        logger.error(f"An error occurred: {e}")
        sys.exit(1)
    finally:
        db.close()


if __name__ == "__main__":
    main()
