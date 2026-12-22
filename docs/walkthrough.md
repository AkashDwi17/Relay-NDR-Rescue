# Walkthrough

1. Sign in as Admin. Explain the difference between a TMS acceptance and a delivery confirmed by the desk. Show the sync progress, resolution times and cost per verified rescue.
2. Sign in as Operations. Filter by address issue, open Customer chat and enter a fictional complete address with a serviceable PIN for the same city. Check the proposed address before confirming. Inspect the timeline. On another case take over, send a human reply and return control.
3. Sign in as Judge. Try a reschedule, change the proposed slot, then confirm. Repeat using STOP or an unsupported PIN. Explain that this demonstration cannot touch courier records. Show official.py verify separately.

## If the operations head reports a wrong slot

“I’m sorry we sent the courier at the wrong time. I’ll pause further changes for this shipment, check the customer’s last confirmation against the TMS timeline and contact dispatch before another attempt. I’ll update you within 30 minutes with the affected shipments and the correction plan.”

Compare message timestamps in IST, the proposal, confirmation, operation key and courier receipt. Check whether a later message invalidated the slot. If the write succeeded, do not send another booking. Escalate to dispatch for correction with customer consent. Honour opt-out. Check for similar cases, add a regression test and resume only after reconciliation.

## Week one

Start with a single brand and a matched comparison group. Measure outreach within 30 minutes, actual chat replies by language, confirmed actions, delivered retries over completed retries, final RTO share, median resolution, opt-outs, duplicates, uncertain writes and ₹ spend per verified delivery. Track pending dispositions separately. Stop automation on duplicate bookings or contact after STOP. Review unresolved cases daily. Defer voice until consent, suppression and cost have been validated.
