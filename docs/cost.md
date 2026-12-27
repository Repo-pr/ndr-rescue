# Cost per rescued shipment

**About ₹4 per rescued shipment** at a 40% rescue rate, against Ritu's limit of ₹10. Most of it is the
desk's time on chats handed to a person; the messages, AI and server come to about ₹1. Every number below
is either measured here or an assumption written next to it, so finance can change any line.

## Per contacted customer

| Item | Number used | Where it comes from | ₹ per contacted customer |
| --- | --- | --- | --- |
| Messages we send | 3.0 per customer | Measured: 2.7 agent messages per sample conversation (opening included), plus one reminder for about 1 in 3 customers | |
| Price per WhatsApp message | ₹0.115 | Utility rate in India from 1 Oct 2026 ([MyOperator summary of Meta's rate card](https://myoperator.com/blog/whatsapp-business-api-pricing-india-2026)). We count every message as paid; the first 1,000 service messages a month are free, so this is the high side | **₹0.35** |
| AI model calls | 0.06 per customer | Measured 27 Dec: the rules understood nothing in 18 of 499 customer messages in the 300 samples (all were off-topic questions) | |
| Price per AI call | ₹0.0075 if paid, ₹0 on the free tier | gemini-3.5-flash-lite paid price $0.30 per 1M input and $2.50 per 1M output tokens ([Google AI pricing](https://aistudio.google.com/docs/pricing), read 24 Dec 2026); about 250 tokens in and 5 out per call; ₹86 to the dollar | **under ₹0.001** |
| Server | $7 a month | AWS Lightsail 1 GB plan; spread over 12,000 NDRs a month (the pilot pack holds 2,000 NDRs over 5 days, so 400 a day) | **₹0.05** |
| Desk time | 1 chat in 10 handed to a person, 3 minutes each, at ₹250 an hour | Assumptions: ₹12.50 per hand-off, times 1 in 10. Week 1 measures both the share and the minutes (`docs/week1.md`) | **₹1.25** |
| **Total** | | | **₹1.65** |

## Per rescued shipment

A rescue is a customer who books a new slot, fixes the address or switches to paying online.
We have no live rescue rate yet, so here are three:

| Rescue rate (rescued ÷ contacted) | ₹ per rescued shipment |
| --- | --- |
| 25% | ₹6.60 |
| 40% | ₹4.13 |
| 70% | ₹2.36 |

Without the desk time it is ₹1.60, ₹1.00 and ₹0.57.

## Left out, on purpose

- **The saving.** Each RTO avoided saves the brand ₹150 to ₹200 in two-way freight (client brief). So if
  the re-attempt delivers, it saves 36 to 48 times what the rescue cost (₹150 to ₹200 ÷ ₹4.13, desk time
  included). A rescue that books a new attempt saves nothing until that attempt delivers.

## What would change this

- Meta changes the India rate (it moved on 1 Oct 2026), or Dellivery negotiates volume tiers.
- More customers write things the rules miss, so the AI is asked more. Even at one call per message the
  AI stays under ₹0.03 per customer.
- Fewer NDRs a month raises the server share: at 1,200 a month it is ₹0.50 per customer.
- The desk time is the biggest line and the least known. If 1 chat in 5 needs a person, it doubles to
  ₹2.50 per contacted customer, and a rescue costs about ₹7.25 at 40%: still under ₹10. Week 1 replaces
  both assumptions with measured numbers.
