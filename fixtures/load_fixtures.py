import typer
import logging

from sqlalchemy.orm import Session

from apps.database import get_db
from fixtures.load_languages import load_languages
from fixtures.load_qualifications import load_qualifications
from fixtures.load_specialties import load_specialties

app = typer.Typer()

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    handlers=[logging.StreamHandler()]
)
logger = logging.getLogger(__name__)


@app.command()
def load_all(
    languages_path: str = "fixtures/language.json",
    qualifications_path: str = "fixtures/qualifications.json",
    specialties_path: str = "fixtures/specialties.json"
):
    """
    Load all fixtures into the database.
    """
    db: Session = next(get_db())
    try:
        logger.info("Loading languages...")
        load_languages(db, languages_path)
        logger.info("Loading qualifications...")
        load_qualifications(db, qualifications_path)
        logger.info("Loading specialties...")
        load_specialties(db, specialties_path)
    except Exception as e:
        logger.error(f"An error occurred: {e}")
        raise typer.Exit(code=1)
    finally:
        db.close()


if __name__ == "__main__":
    app()
