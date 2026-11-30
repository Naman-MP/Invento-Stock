import sys
import uvicorn
from .setup import prepare_database

if __name__ == "__main__":
    try:
        prepare_database()
    except RuntimeError as error:
        print(str(error), file=sys.stderr)
        sys.exit(1)
    uvicorn.run("app.main:app", host="127.0.0.1", port=8001)
