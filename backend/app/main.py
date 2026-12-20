from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from app.api.v1.endpoints.ai import router as ai_router
from app.api.v1.endpoints.alerts import router as alerts_router
from app.api.v1.endpoints.assets import router
from app.api.v1.endpoints.auth import router as auth_router
from app.api.v1.endpoints.collection import router as collection_router
from app.api.v1.endpoints.monitor import router as monitor_router
from app.api.v1.endpoints.query import router as query_router
from app.api.v1.endpoints.risk import router as risk_router
from app.api.v1.endpoints.system import router as system_router
from app.services.ai import AiError
from app.services.assets import AssetError
from app.services.auth import AuthError
from app.services.query import QueryError
from app.services.risk import RiskError
from app.services.system import SystemError
from app.tasks.collector import lifespan


def create_app() -> FastAPI:
    application = FastAPI(title="SmartOps 资产API", version="1.0.0", lifespan=lifespan)

    @application.exception_handler(AiError)
    async def ai_error_handler(request: Request, exc: AiError) -> JSONResponse:
        return JSONResponse(status_code=exc.status_code, content={"detail": exc.detail})

    @application.exception_handler(AssetError)
    async def asset_error_handler(request: Request, exc: AssetError) -> JSONResponse:
        return JSONResponse(status_code=exc.status_code, content={"detail": exc.detail})

    @application.exception_handler(RiskError)
    async def risk_error_handler(request: Request, exc: RiskError) -> JSONResponse:
        return JSONResponse(status_code=exc.status_code, content={"detail": exc.detail})

    @application.exception_handler(QueryError)
    async def query_error_handler(request: Request, exc: QueryError) -> JSONResponse:
        return JSONResponse(status_code=exc.status_code, content={"detail": exc.detail})

    @application.exception_handler(SystemError)
    async def system_error_handler(request: Request, exc: SystemError) -> JSONResponse:
        return JSONResponse(status_code=exc.status_code, content={"detail": exc.detail})

    @application.exception_handler(AuthError)
    async def auth_error_handler(request: Request, exc: AuthError) -> JSONResponse:
        return JSONResponse(status_code=exc.status_code, content={"detail": exc.detail})

    @application.exception_handler(RequestValidationError)
    async def validation_error_handler(
        request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        errors = [
            {"loc": list(error["loc"]), "msg": error["msg"], "type": error["type"]}
            for error in exc.errors()
        ]
        return JSONResponse(status_code=422, content={"detail": errors})

    application.include_router(auth_router)
    application.include_router(auth_router, prefix="/api/v1", include_in_schema=False)
    application.include_router(ai_router)
    application.include_router(ai_router, prefix="/api/v1", include_in_schema=False)
    application.include_router(collection_router)
    application.include_router(
        collection_router, prefix="/api/v1", include_in_schema=False
    )
    application.include_router(risk_router)
    application.include_router(risk_router, prefix="/api/v1", include_in_schema=False)
    application.include_router(alerts_router)
    application.include_router(alerts_router, prefix="/api/v1", include_in_schema=False)
    application.include_router(query_router)
    application.include_router(query_router, prefix="/api/v1", include_in_schema=False)
    application.include_router(monitor_router)
    application.include_router(monitor_router, prefix="/api/v1", include_in_schema=False)
    application.include_router(system_router)
    application.include_router(system_router, prefix="/api/v1", include_in_schema=False)
    application.include_router(router)
    application.include_router(router, prefix="/api/v1", include_in_schema=False)
    return application


app = create_app()
