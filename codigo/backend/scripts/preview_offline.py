"""Loopback-only fictional preview; never loads a production database or calls a provider.

Run from codigo/backend: python scripts/preview_offline.py
Private demo login: .cache/preview-ux/login.json (never distribute this directory).
"""
import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import secrets
import sys
from uuid import uuid4, uuid5, UUID

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8003)
    parser.add_argument("--frontend-port", type=int, default=3003)
    args = parser.parse_args()
    if not all(1024 <= port <= 65535 for port in (args.port, args.frontend_port)):
        parser.error("Portas locais entre 1024 e 65535.")
    cache = ROOT / ".cache" / "preview-ux"
    cache.mkdir(parents=True, exist_ok=True)
    os.environ.update({
        "APP_ENV": "local", "APP_ALLOWED_EMAILS": "", "JWT_SECRET": secrets.token_urlsafe(48),
        "DATABASE_URL": "sqlite:///" + (cache / "fictional.db").as_posix(), "DATABASE_MIGRATION_URL": "",
        "CORS_ORIGINS": f"http://127.0.0.1:{args.frontend_port}", "ALLOW_DEMO": "true",
        "TI_ACCEPTANCE_ENABLED": "true", "TI_ACCEPTANCE_ID": "offline-preview-20261124",
        "SECURITY_LAB_ENABLED": "false", "PROVIDER_USAGE_SYNC_ENABLED": "false", "QUOTA_ADMIN_USER_IDS": "",
        "WEBSECAI_REQUEST_WINDOW_FILE": "", "AI_DAILY_LIMIT": "10", "SEARCH_MONTHLY_LIMIT": "200",
        "URLHAUS_DAILY_LIMIT": "20", "KEV_DAILY_LIMIT": "5", "PHISHTANK_DAILY_LIMIT": "0",
        "HIBP_CATALOG_DAILY_LIMIT": "0", "HIBP_VERIFIED_DAILY_LIMIT": "0", "URLSCAN_DAILY_LIMIT": "0",
        "PHISHTANK_API_KEY": "", "HIBP_API_KEY": "", "HIBP_VERIFIED_DOMAINS": "", "URLSCAN_API_KEY": "",
        "PHISHTANK_ANONYMOUS_ENABLED": "false",
        **{key: "offline-placeholder-not-a-credential" for key in ("TAVILY_API_KEY", "GROQ_API_KEY", "URLHAUS_AUTH_KEY")},
    })
    import httpx
    import requests
    def forbidden(*args, **kwargs):
        raise RuntimeError("Preview fictício: pedidos externos desativados.")
    httpx.Client.request = forbidden
    httpx.AsyncClient.request = forbidden
    requests.Session.request = forbidden

    from app.main import app
    from app.db.migrate import upgrade_schema
    from app.db.session import SessionLocal
    from app.models.user import User
    from app.models.investigation import Investigation, ProviderRun, Evidence, Usage
    from app.core.security import hash_password
    from app.services.investigation_service import demo
    from evaluations.report_fixture import snapshot
    from starlette.responses import JSONResponse

    @app.middleware("http")
    async def offline_only(request, call_next):
        if request.method == "POST":
            path = request.url.path
            allowed = path in {"/api/v1/auth/login", "/api/v1/auth/register"}
            if path == "/api/v1/investigations":
                try: allowed = (await request.json()).get("demo") is True
                except (ValueError, AttributeError): allowed = False
            if not allowed:
                return JSONResponse({"detail": "Preview local fictício: esta ação está desativada. Não foram feitas consultas externas."}, status_code=403)
        return await call_next(request)

    upgrade_schema()
    password = secrets.token_urlsafe(24)
    with SessionLocal.begin() as db:
        user = db.query(User).filter_by(username="demo_local").first()
        if user is None:
            user = User(username="demo_local", email="demo@websecai.example", password_hash=hash_password(password))
            db.add(user); db.flush()
        else:
            user.password_hash = hash_password(password)
        uid = user.id
        exists = db.query(Investigation).filter_by(user_id=uid).count()
    if not exists:
        stamp = datetime.now(timezone.utc)
        demo_id, blocked_id = str(uuid4()), str(uuid4())
        with SessionLocal.begin() as db:
            db.add(Investigation(id=demo_id, user_id=uid, target="https://loja-exemplo.example/", domain="loja-exemplo.example", organization="Demonstração fictícia", options={"technical": True}, is_demo=True))
        demo(demo_id)
        fixture = snapshot()
        # Controlled fixture to exercise blocked retry controls; clearly labelled in the dossier.
        with SessionLocal.begin() as db:
            inv = Investigation(id=blocked_id, user_id=uid, target="https://teste-ficticio.example/", domain="teste-ficticio.example", organization="TESTE CONTROLADO FICTÍCIO · sem consultas reais", status="partial", is_demo=False, technical=fixture["technical"], options={"technical": True}, created_at=stamp, finished_at=stamp)
            db.add(inv); db.flush()
            for entry in fixture["evidence"]:
                db.add(Evidence(investigation_id=blocked_id, **{**entry, "id": str(uuid5(UUID(blocked_id), entry["id"])), "observed_at":stamp, "published_at":None, "event_at":None}))
            for provider in ("osint", "urlhaus", "ai"):
                db.add(ProviderRun(investigation_id=blocked_id, provider=provider, status="rate_limited", message="TESTE FICTÍCIO: janela de aceitação esgotada; sem renovação automática.", observed_at=stamp))
            for provider in ("technical", "kev"):
                db.add(ProviderRun(investigation_id=blocked_id, provider=provider, status="demo", message="Resultados fictícios, sem recolha real.", observed_at=stamp))
            for provider in ("groq", "tavily", "urlhaus"):
                db.add(Usage(provider="acceptance_"+provider, period="offline-preview-20261124", count=2))
    (cache / "login.json").write_text(json.dumps({"username":"demo_local","password":password}), encoding="utf-8")
    print(f"Preview FICTÍCIO em http://127.0.0.1:{args.port}. Login local em .cache/preview-ux/login.json. Sem integrações reais.")
    import uvicorn
    uvicorn.run(app, host="127.0.0.1", port=args.port, log_level="warning")


if __name__ == "__main__":
    main()
