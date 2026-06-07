"""MD Reader — FastAPI application."""
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.routers import documents


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Startup / shutdown."""
    yield


app = FastAPI(
    title="MD Reader API",
    version="0.1.0",
    lifespan=lifespan,
)

# CORS — lock down to frontend origin
app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:5173",
        "http://localhost:4173",
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(documents.router)


@app.get("/health")
async def health():
    return {"status": "ok"}
