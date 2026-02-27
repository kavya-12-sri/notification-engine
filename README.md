# 🔔 Notification Prioritization Engine

A system that decides, for each incoming notification event, whether it should be sent:

- ✅ **NOW**
- ⏳ **LATER** (deferred)
- ❌ **NEVER** (suppressed)

---

## 📌 Problem

Users receive too many notifications.  
Some are repetitive, some arrive at bad times, and low-value notifications are sent while important ones are missed.

---

## 💡 Solution

A 6-step decision pipeline evaluates every notification:

1. **Pre-Filter** — Validates required fields, expiry, channel
2. **Deduplication** — Prevents exact and near-duplicates
3. **Rule Engine** — Human-configurable rules (no redeploy needed)
4. **Fatigue Check** — Rate limits, cooldowns, quiet hours
5. **AI Scorer** — Optional ML-based scoring (with timeout fallback)
6. **Final Decision** — Priority-based routing

---

# 🏗 High-Level Architecture

## Component Flow

```
Notification Sources
        ↓
Ingestion Gateway (Validation + Normalization)
        ↓
Event Queue (Kafka/SQS)
        ↓
Decision Pipeline Service
        ├── Pre-Filter
        ├── Deduplication
        ├── Rule Engine
        ├── Fatigue Check
        ├── AI Scorer
        └── Final Decision
                ↓
        ├── NOW → Dispatch Service
        ├── LATER → Scheduler Service
        └── NEVER → Suppression Log
```

---

# 🔄 Decision Pipeline Steps

## Step 1: PRE-FILTER

- Invalid / malformed event → `NEVER`
- Expired event → `NEVER`
- User inactive / opted out → `NEVER`
- Otherwise → Continue

---

## Step 2: DEDUPLICATION

- Exact duplicate → `NEVER`
- Near duplicate → `NEVER`
- Otherwise → Register and continue

---

## Step 3: RULE ENGINE

- SUPPRESS → `NEVER`
- DEFER → `LATER`
- FORCE_SEND → `NOW`
- Priority override → Update priority
- No rule match → Continue

---

## Step 4: FATIGUE CHECK

- Rate limit exceeded → `LATER`
- Cooldown active → `NEVER`
- Quiet hours:
  - CRITICAL → `NOW`
  - Others → `LATER`
- Otherwise → Continue

---

## Step 5: AI SCORER (Optional)

- AI timeout → Use rule-based logic
- Low score → `NEVER`
- Medium score → `LATER`
- High score → Continue

---

## Step 6: FINAL DECISION

- CRITICAL / HIGH → `NOW`
- MEDIUM → `NOW` (under cap) or `LATER`
- LOW / PROMO → `LATER`
- Default → `NOW` (fail-safe)

---

# 🎯 Priority Resolution

Priority is resolved using:

1. Rule override (highest)
2. AI suggestion
3. Default event type mapping
4. Source priority hint (lowest)

---

# 🗂 Default Event Priority Mapping

```yaml
priority_defaults:
  security_alert: CRITICAL
  two_factor_code: CRITICAL
  payment_failure: HIGH
  direct_message: HIGH
  reminder: MEDIUM
  friend_activity: MEDIUM
  weekly_digest: LOW
  promotion: LOW
  feature_announcement: LOW
```

---

# 🛠 Tech Stack

- Python 3.8+
- Redis
- PostgreSQL
- Kafka / SQS
- YAML / JSON rules
- Optional AI Scoring Service

---

# 🚀 Quick Start

## 1️⃣ Clone Repository

```bash
git clone https://github.com/YOUR_USERNAME/notification-engine.git
cd notification-engine
```

## 2️⃣ Create Virtual Environment

### Windows
```bash
python -m venv venv
venv\Scripts\activate
```

### Mac/Linux
```bash
python3 -m venv venv
source venv/bin/activate
```

## 3️⃣ Install Dependencies

```bash
pip install -r requirements.txt
```

## 4️⃣ Run Application

```bash
python app.py
```

---

# 📊 Key Design Benefits

| Design Choice | Why |
|--------------|------|
| Queue between ingestion & decision | Handles traffic spikes |
| User-partitioned queue | Maintains ordering |
| Redis | Fast rate limit & dedup checks |
| PostgreSQL | Durable audit trail |
| Config-based rules | Hot reload without deploy |

---

# ✅ Output

Every notification results in:

- Decision: NOW / LATER / NEVER
- Clear reason
- Full audit trail
- Explainable pipeline path

---

## 📌 Future Enhancements

- Reinforcement learning feedback loop
- Multi-armed bandit optimization
- Cross-channel coordination
- Real-time analytics dashboard

---

👨‍💻 Built as a scalable, explainable notification control system.