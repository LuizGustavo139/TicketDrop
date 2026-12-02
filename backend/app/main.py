from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.config import settings
from app.routers import auth, eventos, ingressos, pedidos, relatorios

app = FastAPI(title="Sistema de Ingressos", version="0.4.0")

# Sem isso o navegador bloqueia as chamadas vindas do front
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.lista_cors,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth.router)
app.include_router(eventos.router)
app.include_router(pedidos.router)
app.include_router(ingressos.router)
app.include_router(relatorios.router)


@app.get("/saude", tags=["Geral"])
def saude():
    return {"status": "ok"}
