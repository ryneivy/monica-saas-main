"""FastAPI app for Monica API backend — multi-user SaaS."""
from __future__ import annotations

import asyncio
import json
import random
from pathlib import Path

from fastapi import FastAPI, WebSocket, WebSocketDisconnect, Request, HTTPException
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from fastapi.middleware.cors import CORSMiddleware
from loguru import logger

from ..config import MonicaConfig
from ..db.master import MasterRepository, init_master_db, init_encryption
from ..db.connection import init_db_at
from .auth import (
    AuthMiddleware, create_token, decode_token,
    create_admin_token, decode_admin_token, get_user_id_from_ws,
)
from .loop_manager import LoopManager
from .quota import QuotaManager

STATIC_DIR = Path(__file__).parent / "static"


def create_app(config: MonicaConfig | None = None) -> FastAPI:
    if config is None:
        config = MonicaConfig.load()

    app = FastAPI(title="Monica", version="0.2.0")

    jwt_secret = config.resolve_jwt_secret()
    cors_origins = config.web.cors_origins
    state = {
        "master": None,
        "loop_mgr": None,
        "quota": None,
        "config": config,
    }

    # Admin path
    admin_slug = config.resolve_admin_path()
    admin_prefix = f"/{admin_slug}"

    # Auth middleware (added first = runs inner)
    app.add_middleware(AuthMiddleware, secret=jwt_secret, admin_prefix=admin_prefix)

    # CORS middleware (added last = runs outer, handles OPTIONS before auth)
    if cors_origins:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=cors_origins,
            allow_credentials=True,
            allow_methods=["*"],
            allow_headers=["*"],
        )

    @app.on_event("startup")
    async def startup():
        # Init encryption for API key storage
        init_encryption(jwt_secret)
        # Init master DB
        master_path = config.resolve_master_db_path()
        await init_master_db(str(master_path))
        master = MasterRepository(str(master_path))

        loop_mgr = LoopManager(config=config, master=master)
        await loop_mgr.start()

        quota = QuotaManager(master, daily_limit=config.default_daily_quota)

        state["master"] = master
        state["loop_mgr"] = loop_mgr
        state["quota"] = quota
        logger.info(f"Monica SaaS started — model: {config.model}")
        logger.info(f"Admin panel: http://{config.web.host}:{config.web.port}{admin_prefix}")
        if cors_origins:
            logger.info(f"CORS enabled for: {cors_origins}")

    @app.on_event("shutdown")
    async def shutdown():
        loop_mgr: LoopManager | None = state.get("loop_mgr")
        if loop_mgr:
            await loop_mgr.stop()
        master: MasterRepository | None = state.get("master")
        if master:
            await master.close()
        logger.info("Monica SaaS stopped — connections closed")

    # Mount admin static files if they exist
    if STATIC_DIR.exists():
        app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")

    # Cookie settings for cross-origin
    _cross_origin = bool(cors_origins)
    _cookie_samesite: str = "none" if _cross_origin else "lax"
    _cookie_secure: bool = _cross_origin
    # Extract common root domain for cookie sharing (e.g. monica.help ↔ api.monica.help)
    _cookie_domain: str | None = config.web.cookie_domain or None

    # ── Health check ──

    @app.get("/")
    async def health():
        return {"status": "ok", "service": "monica-backend"}

    # ── Auth ──

    @app.post("/api/auth/login")
    async def login(request: Request):
        body = await request.json()
        code = body.get("code", "").strip()
        if not code:
            return JSONResponse({"error": "请输入邀请码"}, status_code=400)

        master: MasterRepository = state["master"]
        result = await master.activate_code(code)

        if result is None:
            return JSONResponse({"error": "邀请码无效"}, status_code=403)
        if result == "banned":
            return JSONResponse({"error": "账号已被封禁"}, status_code=403)

        user = result
        # Ensure user DB exists
        db_path = config.resolve_user_db_path(user["id"])
        if not db_path.exists():
            await init_db_at(db_path)

        token = create_token(user["id"], jwt_secret)
        response = JSONResponse({"ok": True, "user_id": user["id"]})
        response.set_cookie(
            "monica_token", token,
            httponly=True,
            samesite=_cookie_samesite,
            secure=_cookie_secure,
            max_age=30 * 24 * 3600,
            domain=_cookie_domain,
        )
        return response

    @app.post("/api/auth/logout")
    async def logout():
        response = JSONResponse({"ok": True})
        response.delete_cookie("monica_token", domain=_cookie_domain)
        return response

    # ── Game State ──

    @app.get("/api/game")
    async def get_game_state(request: Request):
        user_id = request.state.user_id
        loop_mgr: LoopManager = state["loop_mgr"]
        loop = await loop_mgr.get_loop(user_id)
        repo = loop.repo
        rel = await repo.get_relationship()
        game_time_str, total_days = await repo.get_game_time()

        if rel.stage.value == "subtle_dependency":
            progress = 100
        elif rel.stage.value == "familiar_probing":
            progress = 40 + (rel.closeness / 45) * 30
        else:
            progress = (rel.closeness / 20) * 40
        progress = min(100, max(0, progress))

        return {
            "game_time": game_time_str,
            "day": total_days,
            "stage": rel.stage.value,
            "closeness": rel.closeness,
            "trust": rel.trust,
            "progress": round(progress, 1),
            "won": rel.stage.value == "subtle_dependency",
        }

    @app.post("/api/fast-forward")
    async def fast_forward(request: Request, hours: float = 1):
        user_id = request.state.user_id
        loop_mgr: LoopManager = state["loop_mgr"]
        loop = await loop_mgr.get_loop(user_id)
        repo = loop.repo
        session_id = f"web:{user_id}"
        new_time, total_days = await repo.advance_game_time(hours)
        asyncio.create_task(loop._end_session(session_id))
        return {"game_time": new_time, "day": total_days}

    @app.get("/api/history")
    async def get_history(request: Request, limit: int = 200):
        user_id = request.state.user_id
        loop_mgr: LoopManager = state["loop_mgr"]
        loop = await loop_mgr.get_loop(user_id)
        repo = loop.repo
        session_id = f"web:{user_id}"
        messages = await repo.get_recent_messages(session_id=session_id, limit=limit)
        result = []
        for m in messages:
            content = m["content"].strip()
            if content in ("[已读]", "已读"):
                continue
            ts = m.get("game_timestamp") or m["timestamp"]
            if m["role"] == "assistant" and "|||" in content:
                for part in content.split("|||"):
                    part = part.strip()
                    if part:
                        result.append({"role": "assistant", "content": part, "timestamp": ts})
            else:
                result.append({"role": m["role"], "content": content, "timestamp": ts})
        return result

    # ── Settings ──

    @app.get("/api/settings")
    async def get_settings(request: Request):
        user_id = request.state.user_id
        master: MasterRepository = state["master"]
        quota: QuotaManager = state["quota"]
        user = await master.get_user(user_id)
        used, limit = await quota.get_usage(user_id)
        return {
            "llm_model": user.get("llm_model") or "",
            "llm_api_key": "••••" + user["llm_api_key"][-4:] if user.get("llm_api_key") else "",
            "llm_api_base": user.get("llm_api_base") or "",
            "invites_remaining": user.get("invites_remaining", 0),
            "daily_used": used,
            "daily_limit": limit,
        }

    @app.post("/api/settings/llm")
    async def update_llm(request: Request):
        user_id = request.state.user_id
        body = await request.json()
        master: MasterRepository = state["master"]
        await master.update_llm_config(
            user_id,
            model=body.get("model", ""),
            api_key=body.get("api_key", ""),
            api_base=body.get("api_base", ""),
        )
        # Recreate loop with new provider
        loop_mgr: LoopManager = state["loop_mgr"]
        await loop_mgr.recreate_loop(user_id)
        return {"ok": True}

    @app.post("/api/settings/invite")
    async def generate_invite(request: Request):
        user_id = request.state.user_id
        master: MasterRepository = state["master"]
        code = await master.user_generate_invite(user_id)
        if code is None:
            return JSONResponse({"error": "邀请次数已用完"}, status_code=400)
        return {"code": code}

    @app.post("/api/settings/reset")
    async def reset_monica(request: Request):
        user_id = request.state.user_id
        loop_mgr: LoopManager = state["loop_mgr"]
        # Remove active loop
        await loop_mgr.remove_loop(user_id)
        # Delete and recreate user DB
        db_path = config.resolve_user_db_path(user_id)
        if db_path.exists():
            db_path.unlink()
        await init_db_at(db_path)
        return {"ok": True}

    # ── Notifications (user-facing) ──

    @app.get("/api/notifications")
    async def get_notifications(request: Request):
        master: MasterRepository = state["master"]
        return await master.list_notifications(50)

    # ── Admin ──

    def _require_admin(request: Request):
        token = request.cookies.get("monica_admin")
        if not token or not decode_admin_token(token, jwt_secret):
            raise HTTPException(403, "需要管理员权限")

    @app.post(f"{admin_prefix}/login")
    async def admin_login(request: Request):
        body = await request.json()
        pwd = body.get("password", "")
        if pwd != config.admin_password:
            return JSONResponse({"error": "密码错误"}, status_code=403)
        token = create_admin_token(jwt_secret)
        response = JSONResponse({"ok": True})
        response.set_cookie("monica_admin", token, httponly=True, samesite="lax", max_age=86400)
        return response

    @app.get(f"{admin_prefix}/api/stats")
    async def admin_stats(request: Request):
        _require_admin(request)
        master: MasterRepository = state["master"]
        return await master.get_stats()

    @app.get(f"{admin_prefix}/api/users")
    async def admin_users(request: Request):
        _require_admin(request)
        master: MasterRepository = state["master"]
        return await master.list_users()

    @app.get(f"{admin_prefix}/api/codes")
    async def admin_codes(request: Request):
        _require_admin(request)
        master: MasterRepository = state["master"]
        return await master.list_invite_codes()

    @app.post(f"{admin_prefix}/api/codes/generate")
    async def admin_generate_codes(request: Request):
        _require_admin(request)
        body = await request.json()
        count = min(body.get("count", 1), 100)
        master: MasterRepository = state["master"]
        codes = await master.generate_invite_codes(count, "admin")
        return {"codes": codes}

    @app.post(f"{admin_prefix}/api/users/{{user_id}}/ban")
    async def admin_ban(request: Request, user_id: str):
        _require_admin(request)
        master: MasterRepository = state["master"]
        await master.ban_user(user_id)
        loop_mgr: LoopManager = state["loop_mgr"]
        await loop_mgr.remove_loop(user_id)
        return {"ok": True}

    @app.post(f"{admin_prefix}/api/users/{{user_id}}/unban")
    async def admin_unban(request: Request, user_id: str):
        _require_admin(request)
        master: MasterRepository = state["master"]
        await master.unban_user(user_id)
        return {"ok": True}

    @app.post(f"{admin_prefix}/api/users/{{user_id}}/delete")
    async def admin_delete(request: Request, user_id: str):
        _require_admin(request)
        loop_mgr: LoopManager = state["loop_mgr"]
        await loop_mgr.remove_loop(user_id)
        master: MasterRepository = state["master"]
        await master.delete_user(user_id)
        db_path = config.resolve_user_db_path(user_id)
        if db_path.exists():
            db_path.unlink()
        return {"ok": True}

    @app.post(f"{admin_prefix}/api/quota")
    async def admin_set_quota(request: Request):
        _require_admin(request)
        body = await request.json()
        master: MasterRepository = state["master"]
        daily_limit = body.get("daily_limit")
        if daily_limit is not None:
            daily_limit = int(daily_limit)

        if body.get("code"):
            ok = await master.set_daily_limit_by_code(body["code"], daily_limit)
        elif body.get("user_id"):
            ok = await master.set_daily_limit_by_user(body["user_id"], daily_limit)
        else:
            return JSONResponse({"error": "需要 code 或 user_id"}, status_code=400)

        if not ok:
            return JSONResponse({"error": "未找到对应用户"}, status_code=404)
        return {"ok": True}

    @app.post(f"{admin_prefix}/api/notify/{{notif_id}}/delete")
    async def admin_delete_notify(request: Request, notif_id: int):
        _require_admin(request)
        master: MasterRepository = state["master"]
        ok = await master.delete_notification(notif_id)
        if not ok:
            return JSONResponse({"error": "通知不存在"}, status_code=404)
        return {"ok": True}

    @app.get(f"{admin_prefix}/api/notify")
    async def admin_list_notify(request: Request):
        _require_admin(request)
        master: MasterRepository = state["master"]
        return await master.list_notifications(50)

    @app.post(f"{admin_prefix}/api/notify")
    async def admin_notify(request: Request):
        _require_admin(request)
        body = await request.json()
        title = body.get("title", "").strip()
        content = body.get("content", "").strip()
        if not title or not content:
            return JSONResponse({"error": "标题和内容不能为空"}, status_code=400)
        master: MasterRepository = state["master"]
        notif = await master.create_notification(title, content)
        loop_mgr: LoopManager = state["loop_mgr"]
        await loop_mgr.broadcast_all({
            "type": "notification",
            "id": notif["id"],
            "title": notif["title"],
            "content": notif["content"],
        })
        return {"ok": True, "notification": notif}

    @app.get(admin_prefix)
    async def admin_page(request: Request):
        admin_html = STATIC_DIR / "admin.html"
        if admin_html.exists():
            return FileResponse(str(admin_html))
        return JSONResponse({"error": "Admin panel not available"}, status_code=404)

    # ── WebSocket ──

    @app.websocket("/ws/chat")
    async def chat_ws(ws: WebSocket):
        user_id = get_user_id_from_ws(ws, jwt_secret)
        if not user_id:
            await ws.close(code=4001, reason="未登录")
            return

        # Check ban status
        master: MasterRepository = state["master"]
        user = await master.get_user(user_id)
        if not user or user["is_banned"]:
            await ws.close(code=4003, reason="账号已被封禁")
            return

        await ws.accept()

        loop_mgr: LoopManager = state["loop_mgr"]
        quota: QuotaManager = state["quota"]
        loop = await loop_mgr.get_loop(user_id)
        session_id = f"web:{user_id}"

        loop_mgr.register_ws(user_id, ws)

        msg_queue: asyncio.Queue = asyncio.Queue()

        async def process_loop():
            while True:
                first_text, first_id = await msg_queue.get()
                texts = [first_text]
                msg_ids = [first_id]
                max_deadline = asyncio.get_event_loop().time() + 10.0
                while asyncio.get_event_loop().time() < max_deadline:
                    try:
                        text, mid = await asyncio.wait_for(msg_queue.get(), timeout=8.0)
                        texts.append(text)
                        msg_ids.append(mid)
                    except asyncio.TimeoutError:
                        break

                await asyncio.sleep(random.uniform(1.0, 2.5))
                for mid in msg_ids:
                    if mid:
                        await loop_mgr.broadcast(user_id, {"type": "read", "msg_id": mid})

                if len(texts) > 1:
                    logger.info(f"[消息合并] user={user_id} 合并了{len(texts)}条快速消息")

                try:
                    # Use per-user lock to prevent multi-tab duplicate processing
                    async with loop_mgr.get_lock(user_id):
                        reply = await loop.process_direct(texts[-1], session_id, skip_store=True)

                    if reply.strip() in ("[已读]", "已读"):
                        continue

                    parts = [p.strip() for p in reply.split("|||") if p.strip()]
                    if not parts:
                        continue

                    # Get game time for message timestamps
                    gt, _ = await loop.repo.get_game_time()
                    for i, part in enumerate(parts):
                        if i > 0:
                            await asyncio.sleep(random.uniform(0.5, 1.5))
                        await loop_mgr.broadcast(user_id, {"type": "message", "content": part, "time": gt})
                except Exception as e:
                    logger.error(f"Process error for user {user_id}: {e}")

        processor = asyncio.create_task(process_loop())

        try:
            while True:
                data = await ws.receive_text()
                msg = json.loads(data)
                user_text = msg.get("content", "").strip()
                msg_id = msg.get("id", "")
                if not user_text:
                    continue

                # Check quota
                allowed, used, limit = await quota.check_and_increment(user_id)
                if not allowed:
                    await ws.send_json({
                        "type": "error",
                        "content": "今日消息已用完，请配置自己的 API Key 或明天再来",
                    })
                    continue

                await loop.store_user_message(user_text, session_id)

                game_time_str, _ = await loop.repo.get_game_time()
                await ws.send_json({"type": "game_time", "time": game_time_str})

                await msg_queue.put((user_text, msg_id))

                # Update last active
                await master.update_last_active(user_id)
                loop_mgr.touch(user_id)

        except WebSocketDisconnect:
            processor.cancel()
            loop_mgr.unregister_ws(user_id, ws)
            logger.info(f"Client disconnected: user={user_id}")
        except Exception as e:
            processor.cancel()
            loop_mgr.unregister_ws(user_id, ws)
            logger.error(f"WebSocket error for user {user_id}: {e}")

    return app
