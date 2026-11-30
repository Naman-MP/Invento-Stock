from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, Query, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.responses import JSONResponse
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy import select
from sqlalchemy.orm import Session

from .config import PROJECT_ROOT, get_settings
from .database import get_db
from .models import Product, StockMovement
from .schemas import (
    InventoryBatchRequest, InventoryBatchResponse, MovementResponse, ProductResponse,
    TTSRequest,
)
from .services import apply_inventory_batch
from .interpret import InterpretRequest, interpret
from .tts import synthesize_speech
from .transcription import router as voice_router


@asynccontextmanager
async def lifespan(_: FastAPI):
    yield


settings = get_settings()
app = FastAPI(title="Invento Voice API", version="0.1.0", lifespan=lifespan)
app.include_router(voice_router)
app.add_middleware(
    CORSMiddleware, allow_origins=settings.cors_origins, allow_credentials=False,
    allow_methods=["GET", "POST", "OPTIONS"], allow_headers=["Content-Type"],
)


@app.get("/health")
def health() -> dict[str, str | bool]:
    return {"status": "ok", "environment": settings.app_env, "tts_configured": bool(settings.gemini_api_key)}


@app.exception_handler(SQLAlchemyError)
async def database_error(_request, exc):
    missing = getattr(getattr(exc, "orig", None), "sqlstate", None) in {"42P01", "42703"}
    message = ("The inventory schema needs initialization. Run npm run setup in the Invento folder."
               if missing else "Cannot reach the inventory database. Check the database connection and retry. If an update was pending, retry that same update to check its outcome.")
    return JSONResponse(status_code=503, content={"detail": message})


@app.get("/api/v1/ready")
def ready(session: Session = Depends(get_db)):
    from .models import InventoryRequest
    for model in (Product, StockMovement, InventoryRequest):
        session.execute(select(model).limit(0))
    return {"status": "ready", "service": "invento"}


@app.get("/api/v1/products", response_model=list[ProductResponse])
def list_products(search: str | None = Query(default=None, max_length=120), session: Session = Depends(get_db)):
    statement = select(Product).order_by(Product.name)
    if search:
        statement = statement.where(Product.name.ilike(f"%{search}%"))
    return session.scalars(statement).all()


@app.post("/api/v1/interpret")
async def interpret_command(payload: InterpretRequest, session: Session = Depends(get_db)):
    return await interpret(payload, session)


@app.post("/api/v1/inventory/confirm", response_model=InventoryBatchResponse)
def confirm_inventory(payload: InventoryBatchRequest, session: Session = Depends(get_db)) -> InventoryBatchResponse:
    result_status, movements = apply_inventory_batch(session, payload)
    return InventoryBatchResponse(request_id=str(payload.request_id), status=result_status, movements=movements)


@app.get("/api/v1/stock-movements", response_model=list[MovementResponse])
def list_movements(limit: int = Query(default=50, ge=1, le=200), session: Session = Depends(get_db)):
    rows = session.execute(
        select(StockMovement, Product.name).join(Product).order_by(StockMovement.timestamp.desc()).limit(limit)
    ).all()
    return [MovementResponse(
        id=m.id, product_id=m.product_id, product_name=name, action=m.action, quantity=m.quantity,
        previous_quantity=m.previous_quantity, new_quantity=m.new_quantity, timestamp=m.timestamp, request_id=m.request_id,
    ) for m, name in rows]


@app.post("/api/v1/tts")
def text_to_speech(payload: TTSRequest) -> Response:
    audio, media_type = synthesize_speech(payload.text, payload.voice, payload.language_code)
    return Response(content=audio, media_type=media_type, headers={"Cache-Control": "no-store"})


# Keep UI and API on the same localhost origin when launching the built application.
web_build = PROJECT_ROOT / "dist"
if (web_build / "index.html").is_file():
    app.mount("/", StaticFiles(directory=web_build, html=True), name="web")
