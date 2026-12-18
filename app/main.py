"""FastAPI application."""
from contextlib import asynccontextmanager

from fastapi import FastAPI

from .api import data, entries, meals
from .migrate import upgrade_database


@asynccontextmanager
async def lifespan(_app: FastAPI):
    upgrade_database()
    yield


app = FastAPI(
    title="Daily Tracker API",
    description="Log one entry a day, log meals, and see what the data can and cannot say.",
    version="2.0.0",
    lifespan=lifespan,
)

app.include_router(entries.router, prefix="/api/daily-entries", tags=["daily entries"])
app.include_router(meals.router, prefix="/api/meals", tags=["meals"])
app.include_router(data.router, prefix="/api", tags=["data"])


@app.get("/health", tags=["meta"])
def health_check():
    return {"status": "healthy"}
