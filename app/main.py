from fastapi import FastAPI

from app.routers import campaigns, health, inboxes, leads, public

app = FastAPI(title="Email Track", description="B2B AI lead generator + automated cold email system")

app.include_router(health.router)
app.include_router(campaigns.router)
app.include_router(leads.router)
app.include_router(inboxes.router)
app.include_router(public.router)
