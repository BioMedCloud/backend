from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.datastructures import QueryParams
from fastapi.responses import JSONResponse
from fastapi.routing import APIRoute
from starlette.middleware.cors import CORSMiddleware

from src.api.datasets import router as datasets_router
from src.api.routers.auth import auth_router
from src.api.routers.auth_github import router as auth_github_router
from src.api.routers.auth_google import router as auth_google_router
from src.api.routers.configs import configs_router
from src.api.routers.files import files_router
from src.api.routers.tasks import tasks_router
from src.api.routers.users import users_router
from src.config.settings import settings
from src.crud.user import create_test_accounts
from src.crud.verification_code import redis_connector as email_redis_connector
from src.database.mysql import SessionLocal
from src.schemas.common import BusinessException
from src.utils import config_logger


@asynccontextmanager
async def lifespan(app: FastAPI):
    """ 
    ===== STARTUP =====
    Put startup code here instead of:
        - at the top level of the module/file: this would cause unnecessary executions whenever imported
        - in the main function: this has the problem that it has no effect on the app's modules,
            presumably because uvicorn runs the app on other process(es).
    """
    config_logger()
    # start database connections
    email_redis_connector.connect()

    # Test accounts include an admin, so never create them outside development.
    if settings.ENV == "DEV" and settings.TEST_ACCOUNT_PASSWORD:
        from tests.api.common import TEST_ACCOUNTS

        db = SessionLocal()
        try:
            create_test_accounts(db, TEST_ACCOUNTS)
        finally:
            db.close()

    yield

    """
    ===== SHUTDOWN =====
    """
    # close database connections
    email_redis_connector.close()


def create_app() -> FastAPI:
    """
    A factory function which can be used by PyTest fixture.
    """
    description = ""
    tags_metadata = [
        {
            "name": "auth",
            "description": "Authorization. Such as login, logout.",
            "externalDocs": {
                "description": "OAuth 2.0",
                "url": "https://oauth.net/2/",
            },
        },
        {
            "name": "configs",
            "description": "Manage configurations.",
        },
        {
            "name": "users",
            "description": "Manage user information.",
        },
    ]

    app = FastAPI(
        title="BioMedCloud",
        summary="☁️ Cloud Computing Platform for Biomedical Image Analysis",
        description=description,
        contact={
            "name": "NanoRes LLC",
            "url": "https://nanorescloud.com/",
            "email": "noreply@nanorescloud.com",
        },
        openapi_tags=tags_metadata,
        lifespan=lifespan
    )

    if settings.ENV == 'DEV':
        allow_origins = ["*"]
    else:
        allow_origins = ["https://cloud.nanorescloud.com",
                         "http://localhost:8000",
                         "http://localhost:8080"]

    app.add_middleware(
        CORSMiddleware,
        allow_origins=allow_origins,
        allow_credentials=True,
        allow_methods=["GET", "POST"],
        allow_headers=["Authorization", "Content-Type"],
    )

    for router in [auth_router, auth_google_router, auth_github_router, users_router,
                   configs_router, files_router, tasks_router, datasets_router]:
        app.include_router(router)

    def use_route_names_as_operation_ids(app: FastAPI) -> None:
        """
        Simplify operation IDs so that generated API clients have simpler function
        names.

        Should be called only after all routes have been added.
        """
        for route in app.routes:
            if isinstance(route, APIRoute):
                route.operation_id = route.name

    use_route_names_as_operation_ids(app)

    @app.middleware("http")
    async def fix_list_query_params(request: Request, call_next):
        """
        From https://github.com/tiangolo/fastapi/discussions/7827.
        Antd pro (umijs) puts brackets on list query parameters, while FastAPI/Starlette does not use brackets,
        so we need to remove them.
        Note that adding "[]" to the end of the name of the query parameter doesn't work because frontend will
        add an **extra** pair of brackets to the name.
        """
        def remove_brackets_from_key(key: str):
            if key and key.endswith("[]"):
                key = key[:-2]
            return key

        modified_query_params = QueryParams(
            [(remove_brackets_from_key(key), value) for key, value in request.query_params.multi_items()]
        )
        # inspired by https://github.com/falkben/fastapi_experiments/blob/f78535c2fdadf83cd852cbee1e289dbae79ad4e6/experiments/case_insensitive.py#L24
        # the original solution causes "AttributeError: 'str' object has no attribute 'decode'", so we need encoding here
        # it seems only request.scope["query_string"] is carried through, so only modifying request._query_params doesn't work
        request.scope["query_string"] = bytes(str(modified_query_params), "ascii")
        return await call_next(request)

    @app.exception_handler(BusinessException)
    async def business_exception_handler(request: Request, exc: BusinessException):
        return JSONResponse(
            status_code=exc.status_code,
            content=exc.content.model_dump(),
            headers=exc.headers
        )

    return app


app = create_app()
