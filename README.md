# 🔔 Notification Prioritization Engine

A system that decides, for each incoming notification event, whether it should be sent **NOW**, **LATER** (deferred), or **NEVER** (suppressed).

## Problem
Users receive too many notifications. Some are repetitive, some arrive at bad times, and some low-value notifications are sent while important ones are missed.

## Solution
A 6-step decision pipeline that evaluates every notification:

1. **Pre-Filter** — Validates the notification (required fields, expiry, valid channel)
2. **Deduplication** — Prevents exact and near-duplicate notifications
3. **Rule Engine** — Applies human-configurable rules (no code changes needed)
4. **Fatigue Check** — Rate limiting, cooldowns, quiet hours, burst detection
5. **AI Scorer** — Optional ML-based value scoring (with timeout fallback)
6. **Final Decision** — Priority-based routing

## High-Level Architecture

## Component Diagram

                          ┌─────────────────────────────────┐
                          │        Notification Sources       │
                          │  (Messages, Alerts, Promos, etc.) │
                          └──────────────┬──────────────────┘
                                         │
                                         ▼
                          ┌──────────────────────────────┐
                          │     Ingestion Gateway (API)   │
                          │  - Validation & Normalization │
                          │  - Schema enforcement         │
                          │  - Assigns internal event_id  │
                          └──────────────┬───────────────┘
                                         │
                                         ▼
                          ┌──────────────────────────────┐
                          │     Event Queue (Kafka/SQS)   │
                          │  - Buffering & backpressure   │
                          │  - Partitioned by user_id     │
                          └──────────────┬───────────────┘
                                         │
                                         ▼
┌────────────────────────────────────────────────────────────────────┐
│                      Decision Pipeline Service                     │
│                                                                    │
│  ┌─────────────┐    ┌──────────────┐   ┌───────────────────────┐   │
│  │  Step 1:    │    │  Step 2:     │   │  Step 3:              │   │
│  │  Pre-Filter │──▶│  Dedup Check │──▶│  Rule Engine          │   │
│  │  (expiry,   │   │  (exact +     │   │  (human-configurable  │   │
│  │   validity) │   │   near-dup)   │   │   YAML/JSON rules)    │   │
│  └─────────────┘   └──────────────┘   └───────────┬────────────┘   │
│                                                     │              │
│  ┌─────────────┐   ┌──────────────┐   ┌────────────▼───────────┐   │
│  │  Step 6:    │   │  Step 5:     │   │  Step 4:               │   │
│  │  Final      │◀──│  AI Scorer  │◀──│  Fatigue Check         │   │
│  │  Decision   │   │  (optional, │    │  (rate limits, history,│   │
│  │  + Audit Log│   │   w/ timeout)│   │   cooldowns)           │   │
│  └──────┬──────┘   └──────────────┘   └────────────────────────┘   │
│         │                                                          │
└─────────┼──────────────────────────────────────────────────────────┘
          │
          ├──── Decision: NOW ──────▶  ┌─────────────────────┐
          │                             │   Dispatch Service  │
          │                             │  (Push/Email/SMS/   │
          │                             │   In-App adapters)  │
          │                             └─────────────────────┘
          │
          ├──── Decision: LATER ───▶  ┌─────────────────────┐
          │                            │  Scheduler Service  │
          │                            │  (Deferred queue +  │
          │                            │   cron/timer-based  │
          │                            │   re-evaluation)    │
          │                            └─────────────────────┘
          │
          └──── Decision: NEVER ───▶  ┌─────────────────────┐
                                       │  Suppression Log    │
                                       │  (Audit record only)│
                                       └─────────────────────┘

┌──────────────────────────────────────────────────────────────┐
│                     Supporting Data Stores                   │
│                                                              │
│  ┌─────────────┐  ┌──────────────┐  ┌──────────────────────┐ │
│  │  Redis      │  │  PostgreSQL  │  │  Rules Config Store  │ │
│  │  - Dedup    │  │  - Audit logs│  │  (S3/DynamoDB/       │ │
│  │    bloom    │  │  - History   │  │   Config Service)    │ │
│  │    filter   │  │  - Deferred  │  │  - YAML/JSON rules   │ │
│  │  - Rate     │  │    records   │  │  - Hot-reloadable    │ │
│  │    counters │  │  - User prefs│  │                      │ │
│  │  - Recent   │  │              │  │                      │ │
│  │    history  │  │              │  │                      │ │
│  └─────────────┘  └──────────────┘  └──────────────────────┘ │
└──────────────────────────────────────────────────────────────┘
## Data Flow Summary

Source emits a notification event → hits the Ingestion Gateway
Gateway validates, normalizes, assigns an event_id, publishes to the Event Queue
Decision Pipeline consumes events (partitioned by user_id for ordering guarantees)
Pipeline runs 6 sequential steps, short-circuiting when a definitive decision is reached
Decision is written to the Audit Log with full explanation
Event is routed to Dispatch (Now), Scheduler (Later), or Suppression Log (Never)
Scheduler re-evaluates deferred events at their scheduled time, re-entering the pipeline with a is_reeval=true flag

## Why This Architecture?

Decision	Rationale
Queue between ingestion and decision	Absorbs traffic spikes; allows backpressure; decouples producers from decision latency
User-partitioned queue	Ensures per-user ordering; allows the fatigue check to see the latest state
Redis for hot data	Sub-millisecond reads for dedup, rate counters, recent history
PostgreSQL for cold data	Durable audit trail, queryable history, rule management
Separate Scheduler service	"Later" is a fundamentally different lifecycle; needs its own retry/TTL logic
Rules in config store	Hot-reloadable without deployment; versioned for auditability
2. Decision Logic Design
Pipeline Steps (in order)
Each step can produce a terminal decision (short-circuit) or annotate the event and pass it forward.

## Step 1: PRE-FILTER
  │
  ├─ Is event malformed / missing required fields?          → NEVER (reason: "invalid_event")
  ├─ Is expires_at in the past?                             → NEVER (reason: "expired")
  ├─ Is user inactive / deleted / opted out of channel?     → NEVER (reason: "user_inactive")
  └─ Pass through with annotations
  
## Step 2: DEDUPLICATION
  │
  ├─ Exact duplicate found (by dedupe_key or computed hash)?→ NEVER (reason: "exact_duplicate")
  ├─ Near-duplicate found (similarity > threshold)?         → NEVER (reason: "near_duplicate")
  └─ Register in dedup store; pass through
  
## Step 3: RULE ENGINE (human-configurable)
  │
  ├─ Rule matches with action=SUPPRESS?                     → NEVER (reason: "rule:{rule_id}")
  ├─ Rule matches with action=DEFER?                        → LATER (reason: "rule:{rule_id}")
  ├─ Rule matches with action=FORCE_SEND?                   → NOW   (reason: "rule:{rule_id}")
  ├─ Rule matches with priority override?                   → Annotate new priority; continue
  └─ No matching rule; pass through
  
## Step 4: FATIGUE CHECK
  │
  ├─ User over per-channel rate limit?                      → LATER (reason: "rate_limit_exceeded")
  ├─ Same event_type sent to user within cooldown window?   → NEVER (reason: "cooldown_active")
  ├─ User in global quiet hours?
  │   ├─ Priority = CRITICAL?                               → NOW   (reason: "critical_override")
  │   └─ Otherwise?                                         → LATER (reason: "quiet_hours")
  ├─ Promotional during noisy period?                       → LATER (reason: "noisy_period_demotion")
  └─ Pass through with fatigue_score annotation
  
## Step 5: AI SCORER (optional, with timeout)
  │
  ├─ AI service unavailable or slow (>100ms)?               → Skip; use rule-based score
  ├─ AI returns score < suppress_threshold?                  → NEVER (reason: "ai_low_value")
  ├─ AI returns score in defer_range?                        → LATER (reason: "ai_defer")
  └─ AI returns score >= send_threshold?                     → Annotate ai_score; continue
  
## Step 6: FINAL DECISION
  │
  ├─ Priority = CRITICAL and no terminal decision yet?      → NOW
  ├─ Priority = HIGH?                                       → NOW
  ├─ Priority = MEDIUM?                                     → NOW (if under daily cap) / LATER
  ├─ Priority = LOW / PROMOTIONAL?                          → LATER (batch into digest)
  └─ Default (no priority resolved)?                        → NOW (fail-open for safety)

## Priority Classification
## Priority is resolved through a layered approach:

Effective Priority = resolve(
    1. Rule Engine override          (highest precedence)
    2. AI Scorer suggestion          (if available)
    3. event_type default mapping    (configurable table)
    4. priority_hint from source     (lowest precedence, often biased)
)
Event Type → Default Priority Mapping (configurable):

priority_defaults:
  security_alert:     CRITICAL
  two_factor_code:    CRITICAL
  payment_failure:    HIGH
  direct_message:     HIGH
  reminder:           MEDIUM
  friend_activity:    MEDIUM
  weekly_digest:      LOW
  promotion:          LOW
  feature_announcement: LOW

## Quick Start

### Prerequisites
- Python 3.8+

### Installation
git clone https://github.com/YOUR_USERNAME/notification-engine.git
cd notification-engine
python -m venv venv

# Windows:
venv\Scripts\activate
# Mac/Linux:
source venv/bin/activate

pip install -r requirements.txt