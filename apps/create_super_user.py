import click
from sqlalchemy.orm import sessionmaker
from passlib.context import CryptContext
from .database import engine
from .models import User

# Create a SessionLocal that will allow interaction with the database
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

# Initialize password hashing context
pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")

# Function to hash password
def hash_password(password: str) -> str:
    return pwd_context.hash(password)

# Function to create a superuser
def create_superuser(email: str, country_code: str, mobile_number: str, full_name: str, password: str):
    db = SessionLocal()

    # Check if the user already exists
    existing_user = db.query(User).filter(User.email == email, User.role == "super_admin").first()
    if existing_user:
        return

    # Hash the password
    hashed_password = hash_password(password)

    # Create a new user
    new_user = User(
        email=email,
        country_code=country_code,
        mobile_number=mobile_number,
        full_name=full_name,
        role="super_admin",
        otp_secret="1234",
        is_active=True,
        profile_completed=True,
        password=hashed_password
    )

    db.add(new_user)
    db.commit()
    db.refresh(new_user)

    print(f"Superuser created with email: {new_user.email}")
    db.close()

# CLI command to create superuser
@click.command()
@click.option("--email", prompt="Email", help="The email address for the superuser.")
@click.option("--country_code", prompt="Country Code", help="The country code for the superuser.")
@click.option("--mobile_number", prompt="Mobile Number", help="The mobile number for the superuser.")
@click.option("--full_name", prompt="Full Name", help="The full name of the superuser.")
@click.option("--password", prompt="Password", hide_input=True, help="The password for the superuser.")
def create_superuser_command(email, country_code, mobile_number, full_name, password):
    create_superuser(email, country_code, mobile_number, full_name, password)

if __name__ == "__main__":
    create_superuser_command()
