"""Local HTTP adapter with capability sessions and separate operator authority."""

import asyncio
import contextlib
import hmac
import json
import logging
import os
import secrets
import struct
import time
from collections import deque
from contextlib import asynccontextmanager
import ipaddress
from pathlib import Path
from typing import Literal

from fastapi import Depends, FastAPI, Header, Query, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field, StrictInt

from . import dashboard, menu_knowledge
from .agent import Agent
from .merchant import VOUCHER_CODE_CHARS, from_environment
from .service import Service, ServiceError

# Kiosk socket messages answered at once, never queued behind a slow command: a late `playback`
# would let the voice gate take Trend's own voice for the guest's.
PROMPT_COMMANDS = ("playback", "activity", "camera_stats", "speaker_stats")


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class Line(Input):
    item_id: str = Field(min_length=1, max_length=200)
    quantity: StrictInt = Field(ge=1, le=100)
    options: dict[str, str] = Field(default_factory=dict, max_length=12)
    note: str = Field(default="", max_length=300)


class Quote(Input):
    lines: list[Line] = Field(min_length=1, max_length=20)
    fulfillment: str | None = None
    table_label: str | None = Field(default=None, max_length=50)
    order_note: str = Field(default="", max_length=1000)


class Confirm(Input):
    quote_id: str = Field(min_length=1, max_length=100)
    confirmation_token: str = Field(min_length=1, max_length=100)
    user_confirmed: bool = False


class Checkout(Quote):
    checkout_id: str = Field(min_length=1, max_length=100)


class Memory(Input):
    key: str = Field(max_length=40)
    value: str = Field(min_length=1, max_length=200)
    consent: bool = False


class Message(Input):
    message: str = Field(min_length=1, max_length=2000)


class Support(Input):
    reason: str = Field(min_length=1, max_length=1000)


class Transition(Input):
    status: str | None = Field(default=None, max_length=40)
    payment_status: str | None = Field(default=None, max_length=40)


class TimingUpdate(Input):
    """Session start/end boundaries; omitted fields keep their current value."""

    presence_distance_m: float | None = None
    presence_stay_m: float | None = None
    enter_seconds: float | None = None
    leave_seconds: float | None = None
    idle_seconds: float | None = None
    session_limit_seconds: float | None = None
    warning_seconds: float | None = None


class HiddenVoucherUpdate(Input):
    """The shop's hidden voucher code (Settings → Kiosk); empty turns it off."""

    code: str = Field(max_length=VOUCHER_CODE_CHARS)


def _is_loopback_host(host: str | None) -> bool:
    if not host:
        return False
    cleaned = host.strip().lower()
    if cleaned == "localhost":
        return True
    if cleaned.startswith("[") and cleaned.endswith("]"):
        cleaned = cleaned[1:-1]
    if "%" in cleaned:
        cleaned = cleaned.split("%", 1)[0]
    try:
        addr = ipaddress.ip_address(cleaned)
    except ValueError:
        return False
    if isinstance(addr, ipaddress.IPv6Address) and addr.ipv4_mapped is not None:
        return addr.ipv4_mapped.is_loopback
    return addr.is_loopback


def _resolve_mic_source(
    client_host: str | None,
    *,
    camera_source: str,
    requested_mic_source: str | None,
    local_mic_configured: bool,
) -> str:
    """Use the server's PipeWire microphone only for local kiosk sessions; remote browsers use their own."""
    if not local_mic_configured:
        return "browser"
    if not _is_loopback_host(client_host):
        return "browser"
    if camera_source != "local":
        return "browser"
    if requested_mic_source == "browser":
        return "browser"
    return "local"


def voice_handoff_status(kiosk_host):
    """How Codex answers reach the voice (TREND_VOICE_HANDOFF) and how they fared; {} unknown."""
    codex = getattr(kiosk_host, "codex", None) if kiosk_host else None
    if codex is None or not hasattr(codex, "handoff_metrics"):
        return {}
    mode = "client" if getattr(codex, "client_handoffs", False) else "server"
    return {"mode": mode, **codex.handoff_metrics}


def create_app(service=None, staff_token=None, semantic=None, kiosk_host=None):
    svc = service or Service(
        os.environ.get("TREND_DB", ".runtime/trendcoffee.db"),
        merchant=from_environment(),
        menu_knowledge_paths=(menu_knowledge.REVIEWED_PATH, menu_knowledge.AUTO_PATH),
    )
    from .kiosk_timing import KioskTiming

    # Kept next to the database (.runtime/ by default), so it survives API restarts.
    session_bounds = (
        kiosk_host.timing
        if kiosk_host is not None and getattr(kiosk_host, "timing", None) is not None
        else KioskTiming(svc.store.path.parent / "kiosk-timing.json")
    )
    from .hidden_voucher import for_service

    # Also kept next to the database; a saved code replaces the environment's from now on.
    campaigns = getattr(svc, "campaigns", None)
    hidden_voucher = for_service(
        svc,
        campaign_running=(
            (lambda: campaigns.running() is not None) if campaigns is not None else None
        ),
    )
    secret = staff_token if staff_token is not None else os.environ.get("TREND_STAFF_TOKEN", "")
    # Temporary switch (TREND_STAFF_PROMPT=off): Settings and the microphone buttons open without
    # the staff code prompt, so only Ctrl+Alt+S guards them. Staff HTTP routes keep the token.
    staff_prompt = (
        "off"
        if os.environ.get("TREND_STAFF_PROMPT", "").strip().lower() in ("off", "0", "false", "no")
        else "on"
    )
    agent = Agent(svc, semantic=semantic)
    timings = deque(maxlen=2000)
    if kiosk_host is None and os.environ.get("TREND_CODEX_VOICE") == "1":
        from .av_transport import FusionProcess
        from .kiosk import InteractionHost
        from .local_mic import LocalMicrophone

        root = Path(__file__).resolve().parent.parent
        visual_url = "ws://127.0.0.1:9877"
        local_mic = (
            None
            if os.environ.get("TREND_LOCAL_MIC", "").strip().lower() in ("0", "off", "false", "no")
            else LocalMicrophone()
        )
        kiosk_host = InteractionHost(
            svc,
            visual_url=visual_url,
            fusion=FusionProcess(root, visual_url),
            timing=session_bounds,
            local_mic=local_mic,
        )
        from .face_id import profiles_for

        kiosk_host.face_profiles = profiles_for(svc)

    @asynccontextmanager
    async def lifespan(app):
        from .invoices import invoice_worker

        warm = asyncio.create_task(kiosk_host.warmup()) if kiosk_host else None
        try:
            async with invoice_worker(svc):
                yield
        finally:
            if warm:
                warm.cancel()
                await asyncio.gather(warm, return_exceptions=True)
            if kiosk_host:
                await kiosk_host.close()

    app = FastAPI(title="Trend Coffee Service", version="0.1.0", lifespan=lifespan)
    app.state.service = svc
    from .avatar import install_avatar_routes

    install_avatar_routes(app, svc)

    @app.exception_handler(ServiceError)
    async def service_error(request, exc):
        return JSONResponse(status_code=exc.status, content={"error": exc.code})

    @app.middleware("http")
    async def timing(request: Request, call_next):
        started = time.perf_counter()
        # Avoid accepting arbitrarily large request bodies before Pydantic validation.
        try:
            size = int(request.headers.get("content-length", "0") or "0")
        except ValueError:
            return JSONResponse(status_code=400, content={"error": "invalid_content_length"})
        if size < 0:
            return JSONResponse(status_code=400, content={"error": "invalid_content_length"})
        if size > 32768:
            return JSONResponse(status_code=413, content={"error": "body_too_large"})
        request.state.style_nonce = (
            secrets.token_urlsafe(24)
            if request.url.path in ("/", "/index.html", "/dashboard", "/dashboard.html")
            else None
        )
        response = await call_next(request)
        elapsed = (time.perf_counter() - started) * 1000
        timings.append(elapsed)
        response.headers["Server-Timing"] = f"app;dur={elapsed:.3f}"
        response.headers["Cache-Control"] = "no-store"
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; script-src 'self'; "
            + (
                f"style-src 'self' 'nonce-{request.state.style_nonce}'; "
                if request.state.style_nonce
                else "style-src 'self'; "
            )
            + "connect-src 'self'; worker-src 'self'; media-src 'self' blob:; img-src 'self' data:; frame-ancestors 'none'; base-uri 'none'"
        )
        return response

    def customer(authorization: str = Header(default="")):
        if not authorization.startswith("Bearer "):
            raise ServiceError("session_required", 401)
        token = authorization[7:]
        svc.memory(token)
        return token

    def staff(authorization: str = Header(default="")):
        if not secret:
            raise ServiceError("staff_disabled", 503)
        if not authorization.startswith("Bearer ") or not hmac.compare_digest(
            authorization[7:].encode(), secret.encode()
        ):
            raise ServiceError("staff_forbidden", 403)

    @app.get("/health")
    def health():
        return {
            "status": "ok",
            "mode": "merchant_api" if svc.merchant else "local_queue_only",
            "live_pos_connected": bool(svc.merchant),
        }

    @app.post("/api/sessions")
    def session():
        return {"session_token": svc.new_session(), "expires_in_days": 30}

    @app.get("/api/kiosk/status")
    async def kiosk_status(request: Request):
        local_mic = getattr(kiosk_host, "local_mic", None) if kiosk_host else None
        if local_mic is not None and not local_mic.running:
            with contextlib.suppress(Exception):
                await local_mic.check()
        client_local = _is_loopback_host(request.client.host if request.client else None)
        return {
            "enabled": kiosk_host is not None,
            "input": "av_fusion_pcm16",
            "voice": "codex_cli_native",
            "client_local": client_local,
            "local_mic_configured": local_mic is not None,
            "local_mic_source": local_mic.source if local_mic is not None else None,
            "local_mic_available": bool(local_mic is not None and local_mic.available),
            "local_mic_error": local_mic.error if local_mic is not None else None,
            "mic_source": (
                getattr(kiosk_host, "mic_source", "browser")
                if kiosk_host and kiosk_host.controller is not None
                else ("local" if (local_mic is not None and client_local) else "browser")
            ),
            "session_active": bool(kiosk_host and kiosk_host.active),
            "voice_ready": bool(kiosk_host and kiosk_host.voice_ready),
            "voice_prepared": bool(
                kiosk_host and getattr(kiosk_host.codex, "prepared_voice_ready", False)
            ),
            "microphone_receiving": bool(
                kiosk_host
                and kiosk_host.last_microphone_at is not None
                and kiosk_host.clock() - kiosk_host.last_microphone_at < 2
            ),
            "accepted_audio_receiving": bool(
                kiosk_host
                and kiosk_host.active
                and kiosk_host.last_accepted_audio_at is not None
                and kiosk_host.clock() - kiosk_host.last_accepted_audio_at < 2
            ),
            "audio_gate": kiosk_host.audio_gate if kiosk_host and kiosk_host.active else None,
            "audio_metrics": kiosk_host.audio_metrics if kiosk_host else {},
            # Why the camera did or did not open a session (numbers only).
            "presence": kiosk_host.policy.diagnostics()
            if kiosk_host and hasattr(kiosk_host.policy, "diagnostics")
            else None,
            "voice_handoff": voice_handoff_status(kiosk_host),
        }

    @app.get("/api/kiosk/timing")
    def kiosk_timing():
        return session_bounds.describe()

    @app.put("/api/kiosk/timing", dependencies=[Depends(staff)])
    def update_kiosk_timing(data: TimingUpdate):
        result = session_bounds.update(data.model_dump(exclude_none=True))
        # Presence limits apply now when no guest is in a session, otherwise after it ends;
        # session limits always start with the next guest.
        applied = bool(kiosk_host and kiosk_host.apply_timing())
        return {**result, "applies": "now" if applied or not kiosk_host else "next_guest"}

    # Staff only, reading included: anyone who knows the code can use the voucher in the app.
    @app.get("/api/kiosk/voucher", dependencies=[Depends(staff)])
    def kiosk_voucher():
        return hidden_voucher.describe()

    @app.put("/api/kiosk/voucher", dependencies=[Depends(staff)])
    def update_kiosk_voucher(data: HiddenVoucherUpdate):
        return hidden_voucher.update(data.code)

    @app.get("/api/kiosk/voices")
    async def kiosk_voices():
        if not kiosk_host:
            return {"voices": []}
        return {"voices": await kiosk_host.voice_options()}

    @app.websocket("/api/kiosk")
    async def kiosk_socket(socket: WebSocket):
        origin = socket.headers.get("origin", "")
        expected = (
            ("https" if socket.url.scheme == "wss" else "http")
            + "://"
            + socket.headers.get("host", "")
        )
        if not kiosk_host or origin != expected:
            await socket.close(code=1008)
            return
        await socket.accept()
        controller = None
        ended = "closed by browser"
        send_lock = asyncio.Lock()

        async def send(event):
            async with send_lock:
                await socket.send_json(event)

        async def answer(message):
            ident = message.get("id")
            try:
                result = await kiosk_host.command(message)
                await send(
                    {
                        "type": "result",
                        "id": ident,
                        "result": result,
                        "generation": kiosk_host.generation,
                    }
                )
            except ServiceError as error:
                await send(
                    {
                        "type": "error",
                        "id": ident,
                        "error": error.code,
                        "generation": kiosk_host.generation,
                    }
                )

        # The screen's commands run one by one beside the receive loop, which must keep reading
        # the microphone. Live 2026-12-03 15:45:49 a touch checkout held the loop 3.3 s; the
        # packets behind it came in one burst, the lip-sync clock was anchored on it and the
        # voice gate silenced the guest for the rest of the session.
        commands = asyncio.Queue()

        async def run_commands():
            while (message := await commands.get()) is not None:
                await answer(message)

        worker = receiving = None
        try:
            message = await asyncio.wait_for(socket.receive_text(), 5)
            if len(message) > 4096:
                raise ServiceError("invalid_kiosk_auth")
            auth = json.loads(message)
            if auth.get("type") != "auth":
                raise ServiceError("session_required", 401)
            camera_source = auth.get("camera_source", "local")
            mic_source = _resolve_mic_source(
                socket.client.host if socket.client else None,
                camera_source=camera_source,
                requested_mic_source=auth.get("mic_source"),
                local_mic_configured=getattr(kiosk_host, "local_mic", None) is not None,
            )
            controller = await kiosk_host.attach(
                auth.get("session_token", ""),
                send,
                camera_source=camera_source,
                mic_source=mic_source,
                voice=auth.get("voice"),
                require_microphone=True,
            )
            kiosk_host.start_background()
            worker = asyncio.create_task(run_commands())
            while True:
                receiving = asyncio.create_task(socket.receive())
                await asyncio.wait({receiving, worker}, return_when=asyncio.FIRST_COMPLETED)
                if worker.done():  # only a broken command ends it: the socket closes, as before
                    worker.result()
                incoming = receiving.result()
                if incoming["type"] == "websocket.disconnect":
                    break
                raw = incoming.get("bytes")
                if raw is not None:
                    if not raw or len(raw) > 256001:
                        raise ServiceError("invalid_media_packet")
                    if raw[0] == 1 and len(raw) in (1285, 2565):
                        if getattr(kiosk_host, "mic_source", "browser") == "browser":
                            generation = struct.unpack("<I", raw[1:5])[0]
                            if generation == kiosk_host.generation and kiosk_host.active:
                                await kiosk_host.microphone(generation, raw[5:])
                    elif raw[0] == 2:
                        await kiosk_host.camera(raw[1:])
                    continue
                raw = incoming.get("text", "")
                if len(raw) > 16384:
                    raise ServiceError("invalid_kiosk_command")
                message = json.loads(raw)
                if not isinstance(message, dict):
                    raise ServiceError("invalid_kiosk_command")
                if message.get("type") in PROMPT_COMMANDS:
                    await answer(message)
                else:
                    commands.put_nowait(message)
        except (TimeoutError, ServiceError, WebSocketDisconnect, ValueError, TypeError) as error:
            ended = f"{type(error).__name__} {getattr(error, 'code', '')}".strip()
            with contextlib.suppress(Exception):
                await socket.close(code=1008)
        except BaseException as error:
            ended = f"{type(error).__name__}: {error}"
            if worker and isinstance(error, asyncio.CancelledError):
                worker.cancel()  # the API is stopping
            raise
        finally:
            if receiving:
                receiving.cancel()
            if worker:
                # A running command ends before the kiosk detaches, as it did inside the loop: a
                # cancelled checkout would leave an order at the merchant the kiosk does not know.
                commands.put_nowait(None)
                with contextlib.suppress(Exception, asyncio.CancelledError):
                    await worker
            # Each socket end detaches the kiosk and releases the device camera in Visual.
            logging.getLogger(__name__).warning(
                "Kiosk socket ended at %s: %s", time.strftime("%H:%M:%S"), ended
            )
            if controller:
                await kiosk_host.detach(controller)

    @app.get("/api/menu")
    def menu(q: str = ""):
        return {
            **svc.menu_search(q[:500]),
            "availability": "snapshot_not_live",
            "merchant_connected": svc.merchant is not None,
        }

    @app.get("/api/knowledge")
    def knowledge(q: str = ""):
        return {"results": svc.search(q[:500])}

    @app.get("/api/tables")
    def tables(table_label: str | None = None):
        return svc.tables(table_label)

    @app.post("/api/chat")
    async def chat(data: Message, token=Depends(customer)):
        return await agent.chat(token, data.message)

    @app.get("/api/memory")
    def memory(token=Depends(customer)):
        return svc.memory(token)

    @app.post("/api/memory")
    def remember(data: Memory, token=Depends(customer)):
        return svc.remember(token, data.key, data.value, data.consent)

    @app.delete("/api/memory")
    def forget(token=Depends(customer)):
        return svc.forget(token)

    @app.post("/api/quotes")
    def quote(data: Quote, token=Depends(customer)):
        return svc.quote(
            token,
            [line.model_dump() for line in data.lines],
            data.fulfillment,
            data.table_label,
            order_note=data.order_note,
        )

    @app.post("/api/checkout")
    def checkout(data: Checkout, token=Depends(customer)):
        return svc.checkout(
            token,
            [line.model_dump() for line in data.lines],
            data.fulfillment,
            data.table_label,
            checkout_id=data.checkout_id,
            order_note=data.order_note,
        )

    @app.post("/api/orders")
    def submit(data: Confirm, token=Depends(customer)):
        return svc.submit(token, data.quote_id, data.confirmation_token, data.user_confirmed)

    @app.get("/api/orders/{order_id}/payment")
    def payment(order_id: str, token=Depends(customer)):
        return svc.payment(token, order_id)

    @app.post("/api/orders/{order_id}/invoice")
    def print_invoice(order_id: str, token=Depends(customer)):
        return svc.print_invoice(token, order_id)

    @app.get("/api/orders/{order_id}/invoice")
    def invoice_status(order_id: str, token=Depends(customer)):
        return svc.invoice_status(token, order_id)

    @app.get("/api/progress")
    def progress(token=Depends(customer)):
        from .kiosk import public_order  # no member slug or hidden voucher on the screen

        result = svc.progress(token)
        return {**result, "orders": [public_order(order) for order in result["orders"]]}

    @app.post("/api/handoffs")
    def handoff(data: Support, token=Depends(customer)):
        return svc.handoff(token, data.reason)

    @app.get("/api/staff/queue", dependencies=[Depends(staff)])
    def queue():
        return svc.staff_queue()

    @app.post("/api/staff/orders/{order_id}", dependencies=[Depends(staff)])
    def transition(order_id: str, data: Transition):
        return svc.staff_update(order_id, data.status, data.payment_status)

    @app.post("/api/staff/handoffs/{handoff_id}", dependencies=[Depends(staff)])
    def handle_handoff(handoff_id: str, data: Transition):
        if data.payment_status is not None:
            raise ServiceError("invalid_transition")
        return svc.staff_handoff(handoff_id, data.status)

    @app.get("/api/staff/metrics", dependencies=[Depends(staff)])
    def metrics():
        values = sorted(timings)

        def percentile(fraction):
            return (
                round(values[min(int((len(values) - 1) * fraction), len(values) - 1)], 3)
                if values
                else 0
            )

        return {
            "requests": len(values),
            "window": 2000,
            "p50_ms": percentile(0.5),
            "p95_ms": percentile(0.95),
            "p99_ms": percentile(0.99),
        }

    @app.get("/api/staff/dashboard/overview", dependencies=[Depends(staff)])
    def dashboard_overview(start: str = Query(alias="from"), end: str = Query(alias="to")):
        return dashboard.overview(svc.store, *dashboard.parse_range(start, end))

    @app.get("/api/staff/dashboard/orders", dependencies=[Depends(staff)])
    def dashboard_orders(
        start: str = Query(alias="from"),
        end: str = Query(alias="to"),
        paid: Literal["all", "paid", "unpaid"] = "all",
        method: Literal["all", "cash", "bank", "card", "xu"] = "all",
        q: str = Query(default="", max_length=100),
        page: int = Query(default=1, ge=1),
    ):
        first, last = dashboard.parse_range(start, end)
        return dashboard.list_orders(svc.store, first, last, paid, method, q, page)

    # Reward / Marketing campaigns (staff only). Bodies are plain JSON objects, checked by
    # campaigns.validate; the staff dependency runs first, so a bad token never reaches the body.
    async def json_object(request: Request) -> dict:
        try:
            body = await request.json()
        except ValueError:
            raise ServiceError("invalid_request", 400) from None
        if not isinstance(body, dict):
            raise ServiceError("invalid_request", 400)
        return body

    def given(campaign_id: str) -> int:
        return dashboard.campaign_report(svc.store, campaign_id, None, None)["given"]

    @app.get("/api/staff/campaigns", dependencies=[Depends(staff)])
    def campaigns_list():
        listing = svc.campaigns.list()
        return {
            **listing,
            "campaigns": [{**c, "given": given(c["id"])} for c in listing["campaigns"]],
        }

    @app.post("/api/staff/campaigns", dependencies=[Depends(staff)])
    def campaign_create(body: dict = Depends(json_object)):
        return svc.campaigns.create(body)

    @app.put("/api/staff/campaigns/{campaign_id}", dependencies=[Depends(staff)])
    def campaign_save(campaign_id: str, body: dict = Depends(json_object)):
        return svc.campaigns.save(campaign_id, body)

    @app.put("/api/staff/campaigns/{campaign_id}/stock", dependencies=[Depends(staff)])
    def campaign_stock(campaign_id: str, body: dict = Depends(json_object)):
        return svc.campaigns.set_stock(campaign_id, body)

    @app.get("/api/staff/campaigns/{campaign_id}/report", dependencies=[Depends(staff)])
    def campaign_report(
        campaign_id: str,
        start: str | None = Query(default=None, alias="from"),
        end: str | None = Query(default=None, alias="to"),
    ):
        svc.campaigns.get(campaign_id)  # 404 for an unknown campaign
        if start is None and end is None:
            first = last = None
        elif start is None or end is None:
            raise ServiceError("invalid_date_range", 400)
        else:
            first, last = dashboard.parse_range(start, end)
        return dashboard.campaign_report(svc.store, campaign_id, first, last)

    @app.get("/api/staff/campaigns/{campaign_id}/log", dependencies=[Depends(staff)])
    def campaign_log(campaign_id: str):
        svc.campaigns.get(campaign_id)  # 404 for an unknown campaign
        return svc.campaigns.log(campaign_id)

    @app.post("/api/staff/campaigns/{campaign_id}/{action}", dependencies=[Depends(staff)])
    def campaign_act(campaign_id: str, action: str):
        return svc.campaigns.act(campaign_id, action)

    @app.delete("/api/staff/campaigns/{campaign_id}", dependencies=[Depends(staff)])
    def campaign_delete(campaign_id: str):
        svc.campaigns.delete(campaign_id)
        return {"deleted": True}

    @app.get("/api/staff/gift-items", dependencies=[Depends(staff)])
    def gift_items():
        read = getattr(svc.merchant, "gift_menu_items", None)
        menu = read() if read else None
        if not isinstance(menu, dict):
            return {"items": [], "readable": False}
        return {
            "items": [
                {"product": product, "name": item.get("name"), "available": item.get("available")}
                for product, item in menu.items()
            ],
            "readable": True,
        }

    @app.get("/", response_class=HTMLResponse, include_in_schema=False)
    @app.get("/index.html", response_class=HTMLResponse, include_in_schema=False)
    def kiosk(request: Request):
        template = (Path(__file__).parent / "static" / "index.html").read_text()
        page = template.replace("__CSP_NONCE__", request.state.style_nonce)
        return HTMLResponse(page.replace("__STAFF_PROMPT__", staff_prompt))

    # The staff dashboard is its own page: the guest kiosk's bundle does not carry it.
    @app.get("/dashboard", response_class=HTMLResponse, include_in_schema=False)
    @app.get("/dashboard.html", response_class=HTMLResponse, include_in_schema=False)
    def staff_dashboard(request: Request):
        template = (Path(__file__).parent / "static" / "dashboard.html").read_text()
        return HTMLResponse(template.replace("__CSP_NONCE__", request.state.style_nonce))

    app.mount(
        "/", StaticFiles(directory=Path(__file__).parent / "static", html=True), name="console"
    )
    return app
