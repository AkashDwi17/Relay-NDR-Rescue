# Dellivery NDR pilot · discovery note

## Who needs what

Customers need to choose a usable delivery slot, fix directions, request a payment link or decline without pressure. The 40-person Gurugram desk needs one queue, an event trail and human takeover. Couriers need exactly one confirmed instruction in the TMS. Brand operations and finance need final delivery outcomes and spend per recovery.

Today about 18% of COD orders fail on attempt one. Agents call from a spreadsheet, reach about 35% and often miss the return cutoff. An RTO costs ₹150–200 in freight. The separate pilot RTO baseline is 31%. Confirm cohort definitions with operations before comparing rates.

## Pilot workflow

Poll the paginated feed even where webhooks exist. Deduplicate by tenant and NDR. Open a reason-specific web chat in the preferred language, adapting to replies. Confirm each change before writing. Use IST, today through day three excluding Sunday, morning, afternoon or evening. Collect house and street, landmark and serviceable PIN. TMS owns the payment link. Confirm returns without arguing. Close abuse politely. STOP suppresses further contact and calls opt-out. One reminder, then desk ownership. Pilot assumption is 30 minutes between stages, configurable pending desk approval.

The pack contains 757 unreachable, 462 address, 270 later-delivery, 266 refused and 245 cash-unavailable events. Test each path, lost acknowledgements and silence before rollout. Web chat is in scope. One consented voice notification is optional at handoff. Interactive voice, actual payment collection, refunds, discounts, real WhatsApp delivery and courier routing are outside this pilot.

## Four-week decision

|Measure|Definition and goal|
|---|---|
|Outreach|All eligible failures have first outreach within 30 minutes of attempted_at. A created chat measures readiness only. Check channel delivery separately.|
|RTO|Final returns / eligible pilot shipments, from 31% to below 24%|
|Reattempt success|Delivered retries / completed retries above 70%|
|Resolution|Median time from NDR receipt to confirmed resolution below 2 hours|
|Cost|All channel, inference, hosting and desk costs / confirmed recovered deliveries. Explain spend above ₹10 per rescue.|

Compare matched brands, weekdays and payment mix against the previous four weeks. Allow time for final dispositions. Report missing statuses. The console counts desk-verified deliveries as rescues and shows accepted actions separately. A confirmed return is resolved but never rescued.

## Risks and rollout

Use the same idempotency key after timeouts. Escalate ambiguous writes. Rate-limit by tenant and protect ops access. Keep customer data local and suppress phone-level opt-outs. Test unsupported PINs, conflicting intent and language changes with desk staff. Verify remote contract, contact-link distribution, consent and retention policy before real traffic. Start with one brand, reconcile receipts with couriers daily and pause automation on duplicate bookings or unwanted contact. Keep manual calling for unsuppressed escalations.

Source material is the v1.1 client brief, kickoff transcript and event file available through the pilot downloader.
