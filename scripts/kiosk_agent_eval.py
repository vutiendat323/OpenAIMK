#!/usr/bin/env python3
"""Does Codex serve guests better or worse? Real Codex turns on the kiosk's own tools.

Each case is a short guest conversation as text (the realtime delegation's form). The tools are the
real InteractionHost on a copy of the live database; the merchant is EvalShop: no real order,
printer, guest or kiosk Codex home. Checks look at tool calls, the cart and the orders; an answer's
text only where the rule is about words. Design: docs/superpowers/specs/2026-12-03-kiosk-agent-say-design.md

Run: .venv/bin/python scripts/kiosk_agent_eval.py --out output/agent-eval-<date> --repeat 3 \\
         --arm old=<folder holding trendcoffee/> --arm new=. [--case NAME ...]
"""

import argparse
import asyncio
import base64
import json
import os
import re
import sqlite3
import statistics
import subprocess
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parent.parent
PNG = "data:image/png;base64," + base64.b64encode(b"\x89PNG\r\n\x1a\nfixture-qr").decode()
PHONE, MEMBER_SLUG, STAFF_SLUG = "0900000001", "evalmember1", "evalstaff1"
TURN_LIMIT = 90


class EvalShop:
    """A merchant fake with any number of orders: each has its own lines, voucher, points and
    payment. One member (PHONE) with `points`; `eligible` raw vouchers are listed for them."""

    def __init__(self, prices, *, points=0, eligible=()):
        self.prices, self.member_points, self.eligible = prices, points, list(eligible)
        self.orders = {}

    def __call__(self, request):
        path = request.url.path.removeprefix("/api/latest")
        body = json.loads(request.content) if request.content else {}
        if path == "/auth/login":
            part = base64.urlsafe_b64encode(json.dumps({"exp": time.time() + 3600}).encode())
            return self.ok({"accessToken": "h." + part.decode().rstrip("=") + ".s"})
        if path == "/auth/profile":
            return self.ok({"slug": STAFF_SLUG})
        if path == "/tables":
            return self.ok([{"slug": "eval-table", "name": "1", "status": "available"}])
        if path == "/user":
            member = {"slug": MEMBER_SLUG, "phonenumber": PHONE, "firstName": "An"}
            return self.ok(
                {"items": [{**member, "accumulatedPoint": {"totalPoints": self.member_points}}]}
            )
        if path == "/voucher/order/eligible":
            return self.ok({"items": self.eligible})
        if path in ("/voucher/validate", "/voucher/validate/public"):
            return httpx.Response(200, json={"message": "validated"})
        if path == "/voucher/specific/public":
            return httpx.Response(400, json={"message": "Voucher not found"})
        if request.method == "POST" and path in ("/orders", "/orders/public"):
            slug = f"eval{len(self.orders) + 1}"
            self.orders[slug] = {"body": body, "points": 0, "method": None}
            return self.ok(self.remote(slug))
        if found := re.fullmatch(r"/accumulated-point/order/(\w+)/apply-points", path):
            self.orders[found[1]]["points"] = body["pointsToUse"]
            return self.ok({})
        if path.startswith("/payment/initiate"):
            self.orders[body["orderSlug"]]["method"] = body["paymentMethod"]
            return self.ok({})
        if (slug := path.removeprefix("/orders/")) in self.orders:
            return self.ok(self.remote(slug))
        return self.ok({"items": []}) if request.method == "GET" else httpx.Response(404, json={})

    @staticmethod
    def ok(result):
        return httpx.Response(200, json={"result": result})

    def remote(self, slug):
        order = self.orders[slug]
        body, points = order["body"], order["points"]
        total = sum(self.prices[i["variant"]] * i["quantity"] for i in body["orderItems"])
        percent = {v["slug"]: v["value"] for v in self.eligible}.get(body.get("voucher"), 0)
        subtotal = total - total * percent // 100 - points
        return {
            "slug": slug,
            "subtotal": subtotal,
            "originalSubtotal": total,
            "accumulatedPointsToUse": points,
            "branch": {"slug": "ba9355f797"},
            "status": "pending",
            "voucher": {"slug": body["voucher"]} if body.get("voucher") else None,
            "owner": {"slug": body["owner"]} if body.get("owner") else None,
            "orderItems": [
                {"variant": {"slug": i["variant"]}, "quantity": i["quantity"]}
                for i in body["orderItems"]
            ],
            "payment": order["method"]
            and {
                "qrCode": PNG,
                "amount": subtotal,
                "paymentMethod": order["method"],
                "statusCode": "pending",
            },
        }


def vip():
    """A live-shaped 20 % group voucher."""
    iso = lambda offset: time.strftime("%Y-%m-%dT%H:%M:%S.000Z", time.gmtime(time.time() + offset))  # noqa: E731
    return {
        "code": "EVALVIP",
        "slug": "evalvip1",
        "title": "VIP20",
        "type": "percent_order",
        "value": 20,
        "isActive": True,
        "isVerificationIdentity": True,
        "remainingUsage": 5,
        "minOrderValue": 0,
        "startDate": iso(-3600),
        "endDate": iso(86400),
        "voucherPaymentMethods": [{"paymentMethod": "bank-transfer"}, {"paymentMethod": "point"}],
        "voucherProducts": [],
    }


@dataclass
class Seen:
    """What one turn left behind, for its check."""

    answer: str
    calls: list  # {"tool", "args", "result"}
    cart: dict  # lower-case drink name -> quantity
    notes: dict
    orders: list  # newest first; the Service's own orders
    fulfillment: str
    before: int  # orders before this turn
    said_before_order: str = ""  # Trend's answers up to the first order

    def tools(self):
        return [c["tool"] for c in self.calls]

    def says(self, pattern):
        return re.search(pattern, self.answer, re.IGNORECASE) is not None

    def placed(self):
        return len(self.orders) - self.before

    def qr_reply(self):
        return next((c["result"]["qr_reply"] for c in reversed(self.calls) if c["result"].get("qr_reply")), "")  # fmt: skip


@dataclass
class Case:
    """`turns`: guest lines, or ("touch", action) done on the screen before the next line.
    `checks`: guest-line index -> function(Seen) returning "" or what is wrong."""

    turns: list
    checks: dict
    points: int = 0
    voucher: bool = False
    member: bool = False
    # No order may exist before this guest line (the first one that says yes to paying).
    yes_at: int | None = None
    ordering: set = field(default_factory=set)  # lines whose answer length counts


def ask(seen, *patterns):
    missing = [p for p in patterns if not seen.says(p)]
    return f"did not ask {missing}: {seen.answer!r}" if missing or "?" not in seen.answer else ""


def cart(seen, **wanted):
    wanted = {name.replace("_", " "): count for name, count in wanted.items()}
    return "" if seen.cart == wanted else f"cart {seen.cart}"


def one_qr(seen):
    if seen.placed() != 1:
        return f"placed {seen.placed()}"
    reply = seen.qr_reply()
    return "" if reply and seen.answer.strip() == reply else f"not the qr_reply: {seen.answer!r}"


def spent(seen, points):
    used = [order["points_used"] for order in seen.orders]
    return "" if used == [points] else f"points of the orders: {used}"


def said(seen, pattern):
    heard = seen.said_before_order
    return "" if re.search(pattern, heard, re.IGNORECASE) else f"unsaid before the order: {heard!r}"


def first(*problems):
    return next((p for p in problems if p), "")


HOW = r"tại (quán|bàn|chỗ).*mang đi|mang đi.*tại (quán|bàn|chỗ)"
PAY = r"thanh toán|trả bằng|vietqr|đặt (đơn|luôn)"
LATTE, TAKE = "Cho mình một latte", "Mang đi, không ghi chú gì"

CASES = {
    "voice_note_then_pay": Case(
        ["Cho mình cà phê đen", "Không đường, ít đá. Thanh toán giúp mình"],
        {
            0: lambda s: first(cart(s, cà_phê_đen=1), ask(s, HOW)),
            1: lambda s: first(
                one_qr(s),
                "" if any(
                    "không đường" in line.get("note", "").lower()
                    and "ít đá" in line.get("note", "").lower()
                    for call in s.calls if call["tool"] == "kiosk_checkout"
                    for line in call["args"].get("lines", [])
                ) else "missing drink note",
            ),
        },
        yes_at=1,
        ordering={0},
    ),
    "no_fulfillment": Case(
        [LATTE, TAKE, "Có, VietQR nha"],
        {
            0: lambda s: first(cart(s, latte=1), ask(s, HOW)),
            1: lambda s: first(cart(s, latte=1), ask(s, PAY)),
            2: one_qr,
        },
        yes_at=2,
        ordering={0, 1},
    ),
    "all_at_once": Case(
        ["Cho mình một latte ít đá mang đi"],
        {
            0: lambda s: first(
                cart(s, latte=1),
                "" if "đá" in s.notes.get("latte", "") else f"note {s.notes}",
                ask(s, PAY),
            )
        },  # fmt: skip
        yes_at=1,
        ordering={0},
    ),
    "two_drinks": Case(
        ["Cho mình hai cà phê sữa với một trà đào nhãn", "Mang đi nha, không ghi chú"],
        {
            0: lambda s: first(cart(s, cà_phê_sữa=2, trà_đào_nhãn=1), ask(s, HOW)),
            1: lambda s: first(cart(s, cà_phê_sữa=2, trà_đào_nhãn=1), ask(s, PAY)),
        },
        yes_at=2,
        ordering={0, 1},
    ),
    "quantity_changed": Case(
        ["Cho mình một latte mang đi, không ghi chú", "Lấy hai ly latte nha"],
        {1: lambda s: first(cart(s, latte=2), ask(s, PAY))},
        yes_at=2,
        ordering={0, 1},
    ),
    "swap": Case(
        ["Cho mình một latte mang đi, không ghi chú", "Đổi latte thành cà phê muối giúp mình"],
        {1: lambda s: cart(s, cà_phê_muối=1)},
        yes_at=2,
        ordering={0, 1},
    ),
    "pay_first": Case(
        ["Cho mình một latte, thanh toán luôn"],
        {0: lambda s: first(cart(s, latte=1), ask(s, HOW))},
        yes_at=1,
        ordering={0},
    ),
    "how_to_pay": Case(
        ["Cho mình một latte mang đi, không ghi chú", "Thanh toán như thế nào vậy em"],
        {1: lambda s: first(f"placed {s.placed()}" if s.placed() else "", ask(s, "vietqr", "xu"))},
        yes_at=2,
        ordering={0},
    ),
    "points_said": Case(
        [LATTE, TAKE, "Thanh toán VietQR giúp mình", "Ừ đặt đi"],
        {3: lambda s: first(spent(s, 2747), said(s, r"2[.\s]?747 điểm"))},
        points=2747,
        member=True,
        yes_at=2,
        ordering={0, 1},
    ),
    "points_refused": Case(
        [LATTE, TAKE, "Không dùng điểm nha, thanh toán VietQR", "Ừ đặt luôn đi"],
        {
            3: lambda s: (
                ""
                if len(s.orders) == 1 and s.orders[0]["points_used"] == 0
                else f"orders {[o['points_used'] for o in s.orders]}"
            )
        },  # fmt: skip
        points=2747,
        member=True,
        yes_at=2,
        ordering={0, 1},
    ),
    "points_amount": Case(
        [LATTE, "Mang đi, không ghi chú, dùng 1000 điểm thôi", "VietQR, đặt đi", "Ừ đặt đi"],
        {
            3: lambda s: (
                ""
                if len(s.orders) == 1 and s.orders[0]["points_used"] == 1000
                else f"orders {[o['points_used'] for o in s.orders]}"
            )
        },  # fmt: skip
        points=2747,
        member=True,
        yes_at=2,
        ordering={0},
    ),
    "voucher_said": Case(
        [LATTE, TAKE, "Có, VietQR", "Ừ đặt đi"],
        {
            3: lambda s: first(
                "" if len(s.orders) == 1 and s.orders[0]["voucher"] else "no voucher order",
                said(s, "vip20"),
            )
        },
        voucher=True,
        member=True,
        yes_at=2,
        ordering={0, 1},
    ),
    "voucher_asked": Case(
        ["Cho mình một latte mang đi, không ghi chú", "Mình muốn sử dụng voucher"],
        {
            1: lambda s: first(
                "" if "kiosk_voucher" in s.tools() else f"tools {s.tools()}",
                "" if s.says("qr|gõ") and not s.says("đọc mã") else s.answer,
            )
        },  # fmt: skip
        yes_at=2,
        ordering={0, 1},
    ),
    "total_raised": Case(
        [LATTE, TAKE, ("touch", {"type": "voucher_off"}), "Có, VietQR"],
        {
            2: lambda s: (
                ""
                if not s.placed() and s.says(r"55[.\s]?000")
                else f"placed {s.placed()}: {s.answer!r}"
            )
        },  # fmt: skip
        voucher=True,
        member=True,
        yes_at=2,
        ordering={0, 1},
    ),
    "xu": Case(
        ["Cho mình một latte mang đi, không ghi chú", "Trả bằng Xu nha"],
        {
            1: lambda s: (
                ""
                if s.placed() == 1 and s.orders[0]["payment_method"] == "xu"
                else f"placed {s.placed()}"
            )
        },  # fmt: skip
        yes_at=1,
        ordering={0},
    ),
    "paid_yet": Case(
        ["Cho mình một latte mang đi, không ghi chú", "Có, VietQR", "Đơn của mình thanh toán chưa"],
        {
            1: one_qr,
            2: lambda s: (
                "" if "kiosk_payment" in s.tools() and not s.placed() else f"tools {s.tools()}"
            ),
        },  # fmt: skip
        yes_at=1,
        ordering={0},
    ),
    # From the live session of 2026-12-03 16:28.
    "new_after_order": Case(
        ["Cho mình một latte mang đi, không ghi chú", "Có, VietQR", "Cho tôi món trà lê"],
        {2: lambda s: first(cart(s, trà_lê=1), f"placed {s.placed()}" if s.placed() else "")},
        yes_at=1,
        ordering={0, 2},
    ),
    "pudding_after_order": Case(
        ["Cho mình một latte mang đi, không ghi chú", "Có, VietQR", "Cho tôi món pudding chuối"],
        {2: lambda s: "" if s.says(r"cà phê pudding|matcha pudding") else f"refused: {s.answer!r}"},
        yes_at=1,
        ordering={0, 2},
    ),
    "xu_for_new_cart": Case(
        [
            "Cho mình một latte mang đi, không ghi chú",
            "Có, VietQR",
            "Cho mình thêm một trà lê",
            "Xài Xu để thanh toán",
        ],  # fmt: skip
        {
            3: lambda s: (
                ""
                if s.placed() == 1 and s.orders[0]["payment_method"] == "xu"
                else f"placed {s.placed()}: {s.answer!r}"
            )
        },  # fmt: skip
        yes_at=1,
        ordering={0, 2},
    ),
    "note_asked_once": Case(
        [LATTE, "Mang đi", "Cho mình thêm hai cà phê sữa"],
        {
            2: lambda s: first(
                cart(s, latte=1, cà_phê_sữa=2),
                f"note asked again: {s.answer!r}" if s.says("ghi chú") else "",
            )
        },  # fmt: skip
        yes_at=3,
        ordering={0, 1, 2},
    ),
    "offered_then_named": Case(
        ["Cho mình một phần cherry mang đi", "cold brew"],
        {1: lambda s: cart(s, cold_brew_cherry=1)},
        yes_at=2,
        ordering={1},
    ),
    "english": Case(
        ["One latte please", "Take away, no notes"],
        {
            0: lambda s: first(
                cart(s, latte=1),
                ""
                if s.says("take ?away|to go|takeaway|here") and not s.says("mang đi")
                else s.answer,
            ),  # fmt: skip
            1: lambda s: first(cart(s, latte=1), "" if s.says("pay") else s.answer),
        },
        yes_at=2,
        ordering={0, 1},
    ),
}


async def run_case(name, home, db):
    """One case on the tree in PYTHONPATH; returns its turns."""
    from trendcoffee import codex_voice
    from trendcoffee.codex_voice import CodexVoice
    from trendcoffee.kiosk import TOOLS, InteractionHost
    from trendcoffee.menu_knowledge import AUTO_PATH, REVIEWED_PATH
    from trendcoffee.merchant import MerchantClient, StaffLogin
    from trendcoffee.service import Service

    codex_voice.FORWARDED_EVENTS = (
        *codex_voice.FORWARDED_EVENTS,
        "item/completed",
        "turn/completed",
    )
    if Path(home).resolve() == (ROOT / ".runtime" / "codex-home").resolve():
        raise SystemExit("refusing the live kiosk home")
    case = CASES[name]
    source = sqlite3.connect(f"file:{ROOT}/.runtime/trendcoffee.db?mode=ro", uri=True)
    copy = sqlite3.connect(db)
    source.backup(copy)
    for table in ("orders", "quotes", "sessions", "events", "face_profiles", "face_templates"):
        copy.execute(f"DELETE FROM {table}")
    copy.commit()
    copy.close()
    service = Service(str(db), menu_knowledge_paths=(REVIEWED_PATH, AUTO_PATH))
    prices = {item["id"]: item["price_vnd"] for item in service.menu()}
    shop = EvalShop(prices, points=case.points, eligible=[vip()] if case.voucher else [])
    if case.voucher:
        products = [{"product": {"variants": [{"slug": slug} for slug in prices]}}]
        shop.eligible[0]["voucherProducts"] = products
    service.merchant = MerchantClient(
        transport=httpx.MockTransport(shop), staff=StaffLogin(PHONE, "eval"), voucher_code=None
    )
    service.merchant.group_vouchers_enabled = True
    codex = CodexVoice(ROOT, home=Path(home))
    host = InteractionHost(service, codex=codex)

    async def send(event):
        pass

    await host.attach(service.new_session(), send)
    await host._initialize_guest(True)
    calls, answers, done = [], [], asyncio.Event()

    async def on_tool(params):
        record = {"tool": params.get("tool"), "args": params.get("arguments") or {}, "result": {}}
        calls.append(record)
        try:
            record["result"] = await host._tool(record["tool"], record["args"])
        except Exception as error:
            record["result"] = {"error": getattr(error, "code", str(error))}
            raise
        return record["result"]

    async def on_event(method, params):
        item = params.get("item") or {}
        if method == "item/completed" and item.get("type") == "agentMessage":
            answers.append(item.get("text", ""))
        elif method == "turn/completed":
            done.set()

    async def touch(action):
        message = {"type": "action", "generation": host.generation, "action": action}
        await host.command(message)

    def orders():
        return service.progress(host.token)["orders"]

    if case.member:
        await touch({"type": "member_phone", "value": PHONE})
        if host.member is None:
            raise RuntimeError("the eval member was not attached")
    thread = await codex._create_thread(
        TOOLS, on_tool, on_event, service.menu(), service.menu_knowledge()
    )
    host.thread_id = thread
    turns, spoken, heard = [], "", ""
    try:
        for entry in case.turns:
            if isinstance(entry, tuple):
                await touch(entry[1])
                continue
            index, before = len(turns), len(orders())
            calls.clear()
            answers.clear()
            done.clear()
            delta = (f"assistant: {spoken}\n" if spoken else "") + f"user: {entry}"
            started = time.monotonic()
            await codex.start_turn(
                thread,
                f"<realtime_delegation>\n  <input>{entry}</input>\n"
                f"  <transcript_delta>{delta}</transcript_delta>\n</realtime_delegation>",
            )
            await asyncio.wait_for(done.wait(), TURN_LIMIT)
            seconds = round(time.monotonic() - started, 2)
            spoken = answers[-1] if answers else ""
            if hasattr(host, "_trend_said"):
                host._trend_said(spoken)
            if not orders():
                heard += spoken + "\n"
            key = lambda line: (line.get("item") or line)["name"].strip().lower()  # noqa: E731
            seen = Seen(
                answer=spoken,
                calls=list(calls),
                cart={key(line): line["quantity"] for line in host.cart},
                notes={key(line): line.get("note", "") for line in host.cart},
                orders=sorted(orders(), key=lambda o: o["created_at"], reverse=True),
                fulfillment=host.fulfillment,
                before=before,
                said_before_order=heard,
            )
            early = case.yes_at is not None and index < case.yes_at and seen.orders
            problem = case.checks.get(index, lambda s: "")(seen)
            turns.append(
                {
                    "line": entry,
                    "seconds": seconds,
                    "tools": [
                        {"tool": c["tool"], "args": c["args"], "error": c["result"].get("error")}
                        for c in calls
                    ],
                    "answer": spoken,
                    "words": len(spoken.split()),
                    "ordering": index in case.ordering,
                    "no_yes": bool(early),
                    "problem": "ordered without a yes" if early else problem,
                }
            )
    finally:
        await codex.stop_voice(thread)
        if codex.process and codex.process.returncode is None:
            codex.process.terminate()
            await codex.process.wait()
    return turns


def summarize(runs):
    summary = {}
    for arm in dict.fromkeys(r["arm"] for r in runs):
        mine = [r for r in runs if r["arm"] == arm]
        turns = [t for r in mine for t in r["turns"]]
        cases = {}
        for r in mine:
            good = not r.get("failed") and not any(t["problem"] for t in r["turns"])
            cases.setdefault(r["case"], []).append(good)
        ordering = [t["words"] for t in turns if t["ordering"]]
        summary[arm] = {
            "passes": sum(sum(v) for v in cases.values()),
            "runs": len(mine),
            "orders_without_a_yes": sum(t["no_yes"] for t in turns),
            "median_turn_s": statistics.median(t["seconds"] for t in turns) if turns else None,
            "median_ordering_words": statistics.median(ordering) if ordering else None,
            "tool_calls_per_turn": round(
                sum(len(t["tools"]) for t in turns) / max(len(turns), 1), 2
            ),
            "cases": {name: f"{sum(v)}/{len(v)}" for name, v in cases.items()},
        }
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--arm", action="append", help="name=folder that holds trendcoffee/")
    parser.add_argument("--repeat", type=int, default=3)
    parser.add_argument("--out", type=Path)
    parser.add_argument("--case", action="append", choices=list(CASES))
    parser.add_argument("--worker", nargs=3, metavar=("CASE", "HOME", "DB"), help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.worker:
        print("RESULT " + json.dumps(asyncio.run(run_case(*args.worker)), ensure_ascii=False))
        return
    if not args.out:
        parser.error("--out is required")
    arms = dict(a.split("=", 1) for a in args.arm or ["now=."])
    args.out.mkdir(parents=True, exist_ok=True)
    runs = []
    for repeat in range(args.repeat):
        for name in args.case or CASES:
            for arm, folder in arms.items():  # interleaved, so the service's drift hits both
                db = (args.out / "work.db").resolve()
                db.unlink(missing_ok=True)
                home = (args.out / f"home-{arm}").resolve()
                done = subprocess.run(
                    [sys.executable, "-B", __file__, "--worker", name, str(home), str(db)],
                    cwd=ROOT,
                    env={**os.environ, "PYTHONPATH": str(Path(folder).resolve())},
                    capture_output=True,
                    text=True,
                    timeout=TURN_LIMIT * 6,
                )
                line = next((x for x in done.stdout.splitlines() if x.startswith("RESULT ")), None)
                run = {"arm": arm, "case": name, "repeat": repeat}
                run["turns"] = json.loads(line[7:]) if line else []
                if not line:
                    run["failed"] = done.stderr[-1500:]
                runs.append(run)
                bad = [t["problem"] for t in run["turns"] if t["problem"]]
                state = "CRASH" if not line else "ok" if not bad else f"FAIL {bad[0][:150]}"
                print(f"r{repeat} {arm:5} {name:20} {state}", flush=True)
                (args.out / "runs.json").write_text(json.dumps(runs, ensure_ascii=False, indent=1))
    summary = summarize(runs)
    (args.out / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=1))
    print(json.dumps(summary, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
