
from fastapi import FastAPI
from uvicorn import run

from app.middleware.rate_limit import RateLimitMiddleware
from app.routers import auth, chat, conversations, messages

app = FastAPI()
app.add_middleware(RateLimitMiddleware)
app.include_router(auth.router)
app.include_router(conversations.router)
app.include_router(messages.router)
app.include_router(chat.router)


@app.get("/health")
async def health_check():
    return {"status": "ok"}


if __name__ == "__main__":
    run(app, host="0.0.0.0", port=8000)