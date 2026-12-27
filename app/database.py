import os
from dotenv import load_dotenv
from sqlalchemy import create_engine


load_dotenv()

database_url = os.environ["DATABASE_URL"]
if database_url.startswith("postgresql://"):
    database_url = database_url.replace("postgresql://", "postgresql+psycopg://", 1)

engine = create_engine(database_url)
