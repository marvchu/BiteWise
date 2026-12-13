from fastapi import FastAPI
from routers import contributions, homepage, menu_items, operations, restaurants

app = FastAPI(title="BiteWise API")

app.include_router(homepage.router)
app.include_router(menu_items.router)
app.include_router(restaurants.router)

app.include_router(operations.router)
app.include_router(contributions.router)
