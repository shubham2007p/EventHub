from fastapi import FastAPI
from app.database import engine
app = FastAPI()

from sqlalchemy import text
from fastapi import HTTPException

@app.get("/health")
def health_check():
    try:
        with engine.connect() as conn:
            result = conn.execute(text("SELECT 'hello there'")).scalar()
            if 'hello there' == result:
                return {"connection":"Successful"}
            else:
                return{"connection": "Failure"}
    except:
        raise HTTPException(status_code=503 , detail="bad connection request")
