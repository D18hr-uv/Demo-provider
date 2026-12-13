# ruff: noqa: E501  (inline HTML templates)
"""Tiny server-rendered web app with stable ``data-demo`` hooks for the AI host's browser actions.
State lives in memory per app instance, so every start (and every demo) begins the same."""

from html import escape

from fastapi import FastAPI, HTTPException
from fastapi.responses import HTMLResponse, RedirectResponse

from app.sample_product import data

STYLE = """
body{font-family:system-ui,sans-serif;margin:0;background:#f6f7f9;color:#1d2430}
header{background:#1f3a5f;color:#fff;padding:14px 24px;display:flex;gap:24px;align-items:center}
header a{color:#fff;text-decoration:none;font-weight:600}
main{padding:24px;max-width:960px}
.kpis{display:flex;gap:16px}.kpi{background:#fff;padding:16px;border-radius:8px;min-width:150px}
.kpi b{font-size:28px;display:block}table{width:100%;background:#fff;border-collapse:collapse}
td,th{padding:10px;border-bottom:1px solid #e3e6eb;text-align:left}
button{background:#1f7a4d;color:#fff;border:0;padding:10px 18px;border-radius:6px;font-size:15px}
.status{font-weight:700}.badge{background:#fff3cd;padding:4px 8px;border-radius:4px}
input{padding:8px;font-size:15px;width:280px}
"""


def _page(title: str, body: str) -> HTMLResponse:
    return HTMLResponse(
        f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><title>{escape(title)} · Northstar Ops</title>
<style>{STYLE}</style></head><body>
<header><span>Northstar Ops</span><a href="/" data-demo="nav-dashboard">Dashboard</a>
<a href="/approvals" data-demo="nav-approvals">Approvals</a><a href="/search" data-demo="nav-search">Customers</a>
<span class="badge" style="color:#333">Sample data</span></header>
<main>{body}</main></body></html>"""
    )


def create_app() -> FastAPI:
    app = FastAPI(title="Northstar Ops (sample product)", docs_url=None, redoc_url=None)
    approved: set[str] = set()

    @app.get("/", response_class=HTMLResponse)
    def dashboard() -> HTMLResponse:
        k = data.KPIS
        open_now = k["open"] - len(approved)
        return _page(
            "Dashboard",
            f"""<h1>Operations dashboard</h1><div class="kpis">
<div class="kpi" data-demo="kpi-open"><b>{open_now}</b>Open approvals</div>
<div class="kpi" data-demo="kpi-overdue"><b>{k["overdue"]}</b>Overdue</div>
<div class="kpi" data-demo="kpi-approved"><b>{k["approved_today"] + len(approved)}</b>Approved today</div>
<div class="kpi" data-demo="kpi-hours"><b>{k["avg_hours"]} h</b>Average approval time</div></div>""",
        )

    @app.get("/approvals", response_class=HTMLResponse)
    def approvals() -> HTMLResponse:
        rows = "".join(
            f"""<tr data-demo="approval-row"><td><a href="/approvals/{a["id"]}" data-demo="open-{a["id"]}">{a["id"]}</a></td>
<td>{escape(a["title"])}</td><td>{escape(a["customer"])}</td><td>{a["amount"]}</td>
<td class="status">{"Approved" if a["id"] in approved else "Pending"}</td></tr>"""
            for a in data.APPROVALS
        )
        return _page(
            "Approvals",
            f"<h1>Approvals</h1><table><tr><th>ID</th><th>Request</th><th>Customer</th><th>Amount</th><th>Status</th></tr>{rows}</table>",
        )

    def _find(approval_id: str) -> dict[str, str]:
        for a in data.APPROVALS:
            if a["id"] == approval_id:
                return a
        raise HTTPException(404)

    @app.get("/approvals/{approval_id}", response_class=HTMLResponse)
    def approval(approval_id: str) -> HTMLResponse:
        a = _find(approval_id)
        done = a["id"] in approved
        action = (
            ""
            if done
            else f'<form method="post" action="/approvals/{a["id"]}/approve"><button data-demo="approve">Approve</button></form>'
        )
        return _page(
            a["id"],
            f"""<h1>{escape(a["title"])}</h1><p>Customer: {escape(a["customer"])} · Amount: {a["amount"]}</p>
<p>Status: <span class="status" data-demo="status">{"Approved" if done else "Pending"}</span></p>{action}""",
        )

    @app.post("/approvals/{approval_id}/approve")
    def approve(approval_id: str) -> RedirectResponse:
        approved.add(_find(approval_id)["id"])
        return RedirectResponse(f"/approvals/{approval_id}", status_code=303)

    @app.get("/search", response_class=HTMLResponse)
    def search(q: str = "") -> HTMLResponse:
        hits = [c for c in data.CUSTOMERS if q.lower() in c.lower()]
        items = "".join(f'<li data-demo="customer">{escape(c)}</li>' for c in hits)
        return _page(
            "Customers",
            f"""<h1>Customers</h1><form action="/search"><input name="q" data-demo="search" value="{escape(q)}"
placeholder="Search customers"> <button data-demo="search-go">Search</button></form><ul>{items}</ul>""",
        )

    return app


app = create_app()
