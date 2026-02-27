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

## Quick Start

### Prerequisites
- Python 3.8+

### Installation
```bash
git clone https://github.com/YOUR_USERNAME/notification-engine.git
cd notification-engine
python -m venv venv

# Windows:
venv\Scripts\activate
# Mac/Linux:
source venv/bin/activate

pip install -r requirements.txt