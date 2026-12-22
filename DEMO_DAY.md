# Demo Day checklist (23 Dec)

## Before you go on (2 minutes, in `.env`)
```
EMAIL_MODE=evaluate
EVAL_INBOX_EMAIL=info@dayoneconsulting.in      # the evaluator's inbox; the app refuses it if it matches any prospect
AUTO_REPLY=1                                   # or flip the "Autonomous replies" toggle on the Live page
```
Keep `HUNTER_ENABLED=0`. Restart the dashboard after editing `.env`.
To rehearse with your own inbox instead: `EMAIL_MODE=test`, `TEST_INBOX_EMAIL=<your address>`.

## Run of show
1. **Live demo** page. Press *Run another qualification pass* if fewer than 3 companies are ICP-fit (it also runs by itself: up to 3 passes, then a wider news window).
2. *Draft emails*, then in panel 2 check/edit each one and click **Approve and send**. First emails always need your click.
3. The simulator replies. The agent reads each reply, answers on its own (autonomous toggle on) and every panel updates without a refresh:
   conversations, the agent's reading (label, reason, exact words), the action log (including "Deliberately did not reply"), meetings in IST, counters, disagreement score.
4. Hesitant / ambiguous / privacy replies are **handed to you**, not answered. That is the guardrail, show it.

## Evidence & Rigour (all on the Evals page, rerunnable with `python main.py evals`)
- 81 cases, 23 Critical, 50 High, 8 Low. Last full run: 81/81 passed, ship gate open.
- Cases are derived from the rules at each decision point (shortlist, scraper sufficiency, retry cap, scoring, reply branch, scheduling, booking tools and the retry table), across boundary, deep valid, deep invalid, missing and failure partitions.
- Real defects the evals found and we fixed: opt-out phrasing like "please remove us" was not caught by the fixed rule; "maybe next quarter" and "where did you get my email" were being classified instead of escalated.
- Guardrails (all Critical): nothing is ever addressed to a prospect; unreviewed, rejected, practice and blocked drafts are never sent; autonomous mode never sends a first email and holds any reply with a rule flag; invented numbers and fake social proof are flagged; HubSpot gets company names and statuses only; booking failure aborts with zero retries; CRM failure after booking alerts a human in the same cycle.

## Decisions to talk through (with proof)
1. **Code decides, the model only reads.** The model picks a label and one tool; scores, thresholds, routing, retries and opt-outs are code. Proof: ICP-01..03 (65/64/44 boundaries), RPL-10 (10/10 opt-out phrasings), TOOL-01..07.
2. **Autonomy with a floor.** Replies are autonomous, first emails and flagged replies are not. Proof: SAFE-06..09.
3. **Say when it stays silent.** A decline or opt-out gets no reply and the action log says so. Proof: FLOW-01, RPL-11.
