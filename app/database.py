import os
from dotenv import load_dotenv
from sqlalchemy import create_engine


load_dotenv()

database_url = os.environ["DATABASE_URL"]


engine = create_engine(database_url)
