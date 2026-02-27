"""
Alert Fatigue Management Module.
Prevents users from being overwhelmed by too many notifications.

Layers:
1. Rate Limiting - Hard caps per time window
2. Cooldowns - Minimum spacing between same-type notifications  
3. Quiet Hours - Don't disturb during sleep hours
4. Noisy Period Detection - Reduce volume during bursts
"""

import time
from config import (
    RATE_LIMITS, COOLDOWNS, DEFAULT_COOLDOWN,
    DEFAULT_QUIET_HOURS_START, DEFAULT_QUIET_HOURS_END
)
from storage import db


def check_rate_limit(user_id, channel, priority):
    """
    Layer 1: Check if user has hit their notification cap.
    
    Example: Push notifications limited to 10/hour and 50/day.
    CRITICAL notifications bypass rate limits.
    """
    # CRITICAL notifications ALWAYS get through
    if priority == "CRITICAL":
        return {
            "passed": True,
            "reason": "critical_exempt_from_rate_limit"
        }
    
    limits = RATE_LIMITS.get(channel, {"per_hour": 10, "per_day": 50})
    
    # Check hourly limit
    hourly_count = db.count_recent_notifications(user_id, channel, 3600)
    if hourly_count >= limits["per_hour"]:
        return {
            "passed": False,
            "action": "LATER",
            "reason": f"hourly_rate_limit_exceeded",
            "detail": f"Sent {hourly_count}/{limits['per_hour']} in last hour on {channel}",
            "current": hourly_count,
            "limit": limits["per_hour"],
            "window": "1_hour"
        }
    
    # Check daily limit
    daily_count = db.count_recent_notifications(user_id, channel, 86400)
    if daily_count >= limits["per_day"]:
        # HIGH priority gets a 20% bonus allowance
        if priority == "HIGH" and daily_count < limits["per_day"] * 1.2:
            return {
                "passed": True,
                "reason": "high_priority_daily_allowance",
                "detail": f"HIGH priority allowed despite {daily_count}/{limits['per_day']} daily cap"
            }
        return {
            "passed": False,
            "action": "LATER",
            "reason": f"daily_rate_limit_exceeded",
            "detail": f"Sent {daily_count}/{limits['per_day']} today on {channel}",
            "current": daily_count,
            "limit": limits["per_day"],
            "window": "24_hours"
        }
    
    return {
        "passed": True,
        "reason": "within_rate_limits",
        "detail": f"Hourly: {hourly_count}/{limits['per_hour']}, Daily: {daily_count}/{limits['per_day']}",
        "headroom_hourly": limits["per_hour"] - hourly_count,
        "headroom_daily": limits["per_day"] - daily_count
    }


def check_cooldown(user_id, event_type):
    """
    Layer 2: Ensure minimum spacing between same-type notifications.
    
    Example: Don't send promotions more than once every 4 hours.
    """
    cooldown_seconds = COOLDOWNS.get(event_type, DEFAULT_COOLDOWN)
    
    # No cooldown for this type
    if cooldown_seconds == 0:
        return {
            "passed": True,
            "reason": "no_cooldown_for_type",
            "event_type": event_type
        }
    
    last_sent = db.get_last_notification_time(user_id, event_type)
    
    if last_sent:
        elapsed = time.time() - last_sent
        if elapsed < cooldown_seconds:
            remaining = cooldown_seconds - elapsed
            return {
                "passed": False,
                "action": "NEVER",  # Don't defer, suppress
                "reason": "cooldown_active",
                "detail": f"Same type '{event_type}' sent {elapsed:.0f}s ago. "
                         f"Cooldown: {cooldown_seconds}s. Remaining: {remaining:.0f}s",
                "elapsed": round(elapsed),
                "cooldown": cooldown_seconds,
                "remaining": round(remaining)
            }
    
    return {
        "passed": True,
        "reason": "cooldown_clear",
        "detail": f"No recent '{event_type}' notification found"
    }


def check_quiet_hours(user_id, priority):
    """
    Layer 3: Don't send non-critical notifications during sleep hours.
    
    Example: No push notifications between 10 PM and 7 AM.
    CRITICAL notifications override quiet hours.
    """
    # CRITICAL always gets through
    if priority == "CRITICAL":
        return {
            "passed": True,
            "reason": "critical_override_quiet_hours"
        }
    
    # Get current hour (in a real system, this would use user's timezone)
    import datetime
    current_hour = datetime.datetime.now().hour
    
    # Check if current time is in quiet hours
    start = DEFAULT_QUIET_HOURS_START  # 22 (10 PM)
    end = DEFAULT_QUIET_HOURS_END      # 7 (7 AM)
    
    in_quiet_hours = False
    if start > end:  # Crosses midnight (e.g., 22:00 to 07:00)
        in_quiet_hours = current_hour >= start or current_hour < end
    else:
        in_quiet_hours = start <= current_hour < end
    
    if in_quiet_hours:
        return {
            "passed": False,
            "action": "LATER",
            "reason": "quiet_hours",
            "detail": f"Current hour: {current_hour}:00. Quiet hours: {start}:00-{end}:00",
            "current_hour": current_hour,
            "quiet_start": start,
            "quiet_end": end
        }
    
    return {
        "passed": True,
        "reason": "outside_quiet_hours",
        "detail": f"Current hour: {current_hour}:00"
    }


def check_noisy_period(user_id, channel, priority):
    """
    Layer 4: Detect when user is receiving an unusual burst.
    During noisy periods, only HIGH+ priority gets through.
    
    Example: If user got 8 notifications in 5 minutes (normally gets ~2),
    defer non-urgent ones.
    """
    recent_5min = db.count_recent_notifications(user_id, channel, 300)
    
    # Simple threshold: more than 5 notifications in 5 minutes = noisy
    noise_threshold = 5
    
    if recent_5min > noise_threshold:
        if priority in ("CRITICAL", "HIGH"):
            return {
                "passed": True,
                "reason": "high_priority_during_noisy_period",
                "detail": f"{recent_5min} notifications in last 5 min (threshold: {noise_threshold})"
            }
        
        return {
            "passed": False,
            "action": "LATER",
            "reason": "noisy_period",
            "detail": f"{recent_5min} notifications in last 5 min exceeds "
                     f"threshold of {noise_threshold}. Deferring non-urgent notification.",
            "recent_count": recent_5min,
            "threshold": noise_threshold
        }
    
    return {
        "passed": True,
        "reason": "normal_volume",
        "detail": f"{recent_5min} notifications in last 5 min (threshold: {noise_threshold})"
    }


def run_fatigue_checks(user_id, event_type, channel, priority):
    """
    Run all fatigue checks in order.
    Returns the first failure, or success if all pass.
    """
    checks = [
        ("rate_limit", lambda: check_rate_limit(user_id, channel, priority)),
        ("cooldown", lambda: check_cooldown(user_id, event_type)),
        ("quiet_hours", lambda: check_quiet_hours(user_id, priority)),
        ("noisy_period", lambda: check_noisy_period(user_id, channel, priority)),
    ]
    
    results = []
    
    for check_name, check_func in checks:
        result = check_func()
        result["check_name"] = check_name
        results.append(result)
        
        # Short-circuit: if any check fails, return immediately
        if not result["passed"]:
            return result, results
    
    # All checks passed!
    return {"passed": True, "reason": "all_fatigue_checks_passed"}, results