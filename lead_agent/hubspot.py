"""Copy outcomes to HubSpot (only when HUBSPOT_TOKEN is set). The local database stays the record.

Only company names, deal stage and our status go out: no people, email addresses or website domains.
"""
import logging

import requests

from . import config, db

log = logging.getLogger(__name__)
API = "https://api.hubapi.com"
# HubSpot's default sales pipeline. The exact local status is also written into the deal description.
STAGES = {"contacted": "qualifiedtobuy", "replied": "qualifiedtobuy", "meeting booked": "appointmentscheduled",
          "not interested": "closedlost"}


def _call(method: str, path: str, body: dict | None = None, http=None) -> dict:
    r = (http or requests).request(method, API + path, json=body, timeout=10,
                                   headers={"Authorization": f"Bearer {config.HUBSPOT_TOKEN}"})
    if r.status_code >= 300:
        raise RuntimeError(f"HubSpot {r.status_code}: {r.text[:200]}")
    return r.json() if r.content else {}


def sync(http=None) -> list[str]:
    """Push every emailed lead whose status changed since last time. Safe to run again."""
    with db.connect() as c:
        rows = [dict(r) for r in c.execute("""SELECT DISTINCT co.id AS company_id, co.name, r.status, h.hs_company,
                h.hs_deal, h.status AS pushed FROM drafts d JOIN daily_records r ON r.id=d.record_id
                JOIN companies co ON co.id=r.company_id LEFT JOIN hubspot_links h ON h.company_id=co.id
                WHERE d.send_status IN ('sent','simulated')""")]
    done = []
    for r in rows:
        if r["status"] not in STAGES or r["status"] == r["pushed"]:
            continue

        def remember(status=None):          # saved after each step, so a retry never creates duplicates
            with db.connect() as c:
                c.execute("INSERT OR REPLACE INTO hubspot_links (company_id, hs_company, hs_deal, status) VALUES (?,?,?,?)",
                          (r["company_id"], r["hs_company"], r["hs_deal"], status))

        if not r["hs_company"]:
            r["hs_company"] = _call("POST", "/crm/v3/objects/companies", {"properties": {"name": r["name"]}}, http)["id"]
            remember()
        props = {"dealstage": STAGES[r["status"]], "description": f"Lead Agent status: {r['status']}"}
        if not r["hs_deal"]:
            r["hs_deal"] = _call("POST", "/crm/v3/objects/deals", {"properties": {
                **props, "dealname": f"Lead Agent: {r['name']}", "pipeline": "default"}}, http)["id"]
            remember()
            _call("PUT", f"/crm/v4/objects/deals/{r['hs_deal']}/associations/default/companies/{r['hs_company']}", None, http)
        else:
            _call("PATCH", f"/crm/v3/objects/deals/{r['hs_deal']}", {"properties": props}, http)
        remember(r["status"])
        done.append(f"{r['name']}: {r['status']}")
    return done


def sync_quietly() -> None:
    """Called after a status change. A HubSpot problem is logged and retried next time, never blocks the agent."""
    if not config.HUBSPOT_TOKEN:
        return
    try:
        sync()
    except Exception as e:
        log.warning("HubSpot sync failed, will retry on the next change: %s", e)
