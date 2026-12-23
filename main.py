"""CLI + TRIGGER.
  python main.py run        run the workflow once now
  python main.py draft      draft emails for qualified leads (they wait for human review)
  python main.py followups  apply the follow-up rules now (follow-ups wait for your approval)
  python main.py inbox      watch for replies every 30 seconds (answers wait for your approval)
  python main.py crm        copy lead outcomes to HubSpot now
  python main.py evals      run the evaluation suite (add --offline to skip the cases that call the model)
  python main.py schedule   stay running; fires every weekday at 8 AM (TIMEZONE in .env)
(or just use cron:  0 8 * * 1-5  cd /path/to/lead-agent && python main.py run)
"""
import logging
import sys

from lead_agent import config, db, pipeline

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")


def show(records):
    print(f"\n=== Daily record: {len(records)} ICP-fit companies ===")
    for r in records:
        print(f"- {r['name']} ({r['funding_stage']}) score={r['score']} | "
              f"{r['poc_name'] or '?'} <{r['poc_email'] or 'no email'}> [{r['poc_role']}] | {r['status']}")


def main():
    cmd = sys.argv[1] if len(sys.argv) > 1 else "run"
    if cmd == "run":
        db.init()
        db.new_session()           # a manual run starts a fresh demo run: the Live page shows only its results
        show(pipeline.run_daily())
    elif cmd == "draft":
        from lead_agent import emailer
        ids = emailer.draft_all()
        print(f"{len(ids)} draft(s) created. Review them in the dashboard (Review drafts page). Nothing is sent until approved.")
    elif cmd == "followups":
        from lead_agent import agent, db
        db.init()
        print("\n".join(agent.tick()) or "Nothing is due.")
    elif cmd == "inbox":
        import time
        from lead_agent import db, inbox
        db.init()
        print("Watching for replies. Ctrl+C to stop.")
        while True:
            try:
                for line in inbox.sync():
                    print(line)
            except Exception as e:
                logging.warning("inbox check failed: %s", e)
            time.sleep(30)
    elif cmd == "evals":
        from evals import harness
        rep = harness.run_all(offline="--offline" in sys.argv, progress=print)
        harness.print_report(rep)
        sys.exit(0 if rep["ship"] else 1)
    elif cmd == "crm":
        from lead_agent import config, db, hubspot
        db.init()
        if not config.HUBSPOT_TOKEN:
            print("HUBSPOT_TOKEN is not set in .env")
        else:
            print("\n".join(hubspot.sync()) or "HubSpot is already up to date.")
    elif cmd == "schedule":
        from apscheduler.schedulers.blocking import BlockingScheduler
        sched = BlockingScheduler(timezone=config.TIMEZONE)
        sched.add_job(lambda: show(pipeline.run_daily()), "cron", day_of_week="mon-fri", hour=8, minute=0)
        from lead_agent import agent
        sched.add_job(lambda: print("\n".join(agent.tick())), "cron", day_of_week="mon-fri", hour=9, minute=0)
        print(f"Scheduler running: weekdays 08:00 {config.TIMEZONE}. Ctrl+C to stop.")
        sched.start()
    else:
        print(__doc__)


if __name__ == "__main__":
    main()
