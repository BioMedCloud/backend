import uvicorn

from src.config.settings import settings
from src.database.mysql import create_all_tables
from src.main import \
    app  # this is not unused import, `app` is implicitly accessed

if __name__ == "__main__":
    create_all_tables()
    # see uvicorn issue #1206, reload doesn't work when using the Config class, but unicorn.run(reload=True) works
    uvicorn.run(app="main:app", host=settings.HOST, port=settings.PORT, reload=True)
