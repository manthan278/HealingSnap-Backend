import json
from sqlalchemy.orm import Session
from pathlib import Path

from fixtures.models import Language

def load_languages(db: Session, fixture_path: str = "fixtures/language.json"):
    """
    Load languages from a JSON file into the database.
    """
    fixture_file = Path(fixture_path)
    if not fixture_file.exists():
        print(f"Fixture file {fixture_path} not found.")
        return

    with fixture_file.open('r', encoding='utf-8') as f:
        languages = json.load(f)

    for lang in languages:
        code = lang.get("code")
        name = lang.get("name")

        # Check if language already exists
        existing_lang = db.query(Language).filter(Language.code == code).first()

        if not existing_lang:
            language = Language(
                code=code,
                name=name
            )
            db.add(language)
            print(f"Added language: {code} - {name}")
        else:
            print(f"Language already exists: {code} - {name}")

    db.commit()
    print("Language loading complete.")

