"""CLI + TRIGGER.
  python main.py run        run the workflow once now
  python main.py draft      draft emails for qualified leads (they wait for human review)
  python main.py schedule   stay running; fires every weekday at 8 AM (TIMEZONE in .env)
(or just use cron:  0 8 * * 1-5  cd /path/to/lead-agent && python main.py run)
"""
import logging
import sys

from lead_agent import config, pipeline

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")


def show(records):
    print(f"\n=== Daily record: {len(records)} ICP-fit companies ===")
    for r in records:
        print(f"- {r['name']} ({r['funding_stage']}) score={r['score']} | "
              f"{r['poc_name'] or '?'} <{r['poc_email'] or 'no email'}> [{r['poc_role']}] | {r['status']}")


def main():
    cmd = sys.argv[1] if len(sys.argv) > 1 else "run"
    if cmd == "run":
        show(pipeline.run_daily())
    elif cmd == "draft":
        from lead_agent import emailer
        ids = emailer.draft_all()
        print(f"{len(ids)} draft(s) created. Review them in the dashboard (Review drafts page). Nothing is sent until approved.")
    elif cmd == "schedule":
        from apscheduler.schedulers.blocking import BlockingScheduler
        sched = BlockingScheduler(timezone=config.TIMEZONE)
        sched.add_job(lambda: show(pipeline.run_daily()), "cron", day_of_week="mon-fri", hour=8, minute=0)
        print(f"Scheduler running: weekdays 08:00 {config.TIMEZONE}. Ctrl+C to stop.")
        sched.start()
    else:
        print(__doc__)


if __name__ == "__main__":
    main()
