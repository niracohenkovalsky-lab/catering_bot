# ADR 0004 — Lambda + SQS; no workflow engine yet

**Status:** accepted

## Hosting
| | Lambda + SQS | Single EC2 / container |
|---|---|---|
| Cost at low volume | about $0 (free tier) | about $8–12/month, always on |
| Operations | no servers; retries and a dead-letter queue built in | patch, restart and monitor the box |
| Latency | 1–3 s cold start after idle | always warm |
| Complexity | more parts (API Gateway, SQS, IAM) | one `docker compose up` |

**Decision:** MVP runs locally ($0: FastAPI, Docker Postgres, a `cloudflared` tunnel for the webhook). Production uses Lambda + SQS + Neon. The code depends on a queue interface, so moving to a container on EC2 stays easy.

## Workflow state
Conversation state is a row in Postgres, changed by the pure dialog function. The only timers are short and simple:
- a debounce of about 30 s
- a 10 s holding message
- an optional follow-up

SQS `DelaySeconds` and EventBridge Scheduler handle these at near-zero cost.

**Temporal / AWS Step Functions** are deferred. Revisit when long, multi-day business workflows appear, such as quote → approval → deposit → event-day reminders.
