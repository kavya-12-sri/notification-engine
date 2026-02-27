"""
Configuration for the Notification Prioritization Engine.
All settings in one place - easy to understand and modify.
"""

# ============================================================
# PRIORITY DEFAULTS
# Maps event types to their default priority level
# You can change these without touching any other code!
# ============================================================
PRIORITY_DEFAULTS = {
    "security_alert": "CRITICAL",
    "two_factor_code": "CRITICAL",
    "payment_failure": "HIGH",
    "direct_message": "HIGH",
    "reminder": "MEDIUM",
    "friend_activity": "MEDIUM",
    "comment_reply": "MEDIUM",
    "weekly_digest": "LOW",
    "promotion": "LOW",
    "feature_announcement": "LOW",
}

# ============================================================
# RATE LIMITS
# Maximum notifications per channel per time window
# ============================================================
RATE_LIMITS = {
    "push": {"per_hour": 10, "per_day": 50},
    "email": {"per_hour": 3, "per_day": 10},
    "sms": {"per_hour": 2, "per_day": 5},
    "in_app": {"per_hour": 20, "per_day": 100},
}

# ============================================================
# COOLDOWNS (in seconds)
# Minimum time between same type of notification
# ============================================================
COOLDOWNS = {
    "promotion": 14400,          # 4 hours
    "feature_announcement": 86400,  # 24 hours
    "friend_activity": 300,      # 5 minutes
    "reminder": 1800,            # 30 minutes
    "direct_message": 0,         # No cooldown
    "security_alert": 0,         # No cooldown
    "two_factor_code": 0,        # No cooldown
}

# Default cooldown if event_type not listed above
DEFAULT_COOLDOWN = 600  # 10 minutes

# ============================================================
# DEDUPLICATION SETTINGS
# ============================================================
DEDUP_WINDOW_SECONDS = 3600  # Check duplicates within 1 hour
NEAR_DUPLICATE_THRESHOLD = 0.85  # 85% similarity = near duplicate

# ============================================================
# QUIET HOURS (default, users can override)
# ============================================================
DEFAULT_QUIET_HOURS_START = 22  # 10 PM
DEFAULT_QUIET_HOURS_END = 7     # 7 AM

# ============================================================
# AI SCORER SETTINGS
# (We simulate AI with a simple scoring function for this demo)
# ============================================================
AI_SCORER_TIMEOUT_MS = 100
AI_SUPPRESS_THRESHOLD = 0.3
AI_DEFER_THRESHOLD = 0.5

# ============================================================
# DATABASE
# ============================================================
DATABASE_PATH = "notifications.db"