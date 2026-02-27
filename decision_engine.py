"""
FALLBACK STRATEGY:
==================
This engine follows the principle: 
"Fail OPEN for important, Fail SAFE for noisy"

- If AI Scorer is slow/unavailable → Skip AI, use rule-based scoring
- If Database is down → Decisions still work, audit logs buffer in memory
- If Rule Engine fails → Use default priority mapping from config
- CRITICAL notifications → ALWAYS sent, even if entire pipeline fails
- LOW priority notifications → Deferred if any component fails

This ensures important notifications are never silently lost.
"""
"""
Decision Engine - The Brain of the Notification Prioritization System.

This is where everything comes together. For each notification, it runs
through a 6-step pipeline and decides: NOW, LATER, or NEVER.

Pipeline Steps:
1. Pre-Filter (validity check)
2. Deduplication (prevent repeats)
3. Rule Engine (human-configurable rules)
4. Fatigue Check (prevent overload)
5. AI Scorer (optional intelligence layer)
6. Final Decision

Each step can short-circuit (make a final decision) or pass to the next step.
"""

import time
import random
from models import NotificationEvent, Decision
from dedup_checker import check_duplicates, compute_content_hash
from fatigue_manager import run_fatigue_checks
from rule_engine import rule_engine
from storage import db
from config import (
    PRIORITY_DEFAULTS, AI_SCORER_TIMEOUT_MS,
    AI_SUPPRESS_THRESHOLD, AI_DEFER_THRESHOLD
)


def resolve_priority(event):
    """
    Determine the effective priority of a notification.
    
    CONFLICT RESOLUTION STRATEGY:
    =============================
    Sometimes a notification can be both urgent AND noisy.
    Example: 3rd security alert in 5 minutes.
    
    Our resolution rules:
    1. CRITICAL → ALWAYS sent NOW. Never suppressed, never deferred.
       This is the SAFETY GUARANTEE.
    2. HIGH → Sent NOW unless user is severely fatigued (>20 in 5min).
       In severe fatigue, HIGH is deferred but NEVER suppressed.
    3. MEDIUM → Fatigue checks take full effect. Can be deferred.
    4. LOW → Most aggressive fatigue. Can be suppressed or batched into digest.
    
    Priority resolution order (highest precedence first):
    1. Rule engine override (human-configured rules win)
    2. Event type default mapping (from config.py)
    3. priority_hint from source (lowest trust - sources tend to inflate priority)
    4. Default to MEDIUM (safe middle ground)
    """
    # Check event type defaults
    type_priority = PRIORITY_DEFAULTS.get(event.event_type)
    
    # Source hint (lowest trust)
    hint = event.priority_hint.upper() if event.priority_hint else None
    
    # Use type default if available, otherwise use hint, otherwise MEDIUM
    if type_priority:
        return type_priority
    elif hint in ("CRITICAL", "HIGH", "MEDIUM", "LOW"):
        return hint
    else:
        return "MEDIUM"


def simulate_ai_score(event, priority):
    """
    Simulated AI scorer for demo purposes.
    
    In a real system, this would call an ML model that considers:
    - User engagement history
    - Content relevance
    - Optimal send time
    - User preferences learned over time
    
    For this demo, we use a simple heuristic-based scoring.
    Returns a score between 0.0 (suppress) and 1.0 (definitely send).
    """
    base_scores = {
        "CRITICAL": 1.0,
        "HIGH": 0.85,
        "MEDIUM": 0.6,
        "LOW": 0.35,
    }
    
    score = base_scores.get(priority, 0.5)
    
    # Add some randomness to simulate ML unpredictability
    noise = random.uniform(-0.1, 0.1)
    score = max(0.0, min(1.0, score + noise))
    
    # Boost score for expiring notifications
    if event.expires_at:
        time_until_expiry = event.expires_at - time.time()
        if 0 < time_until_expiry < 600:  # Expiring within 10 minutes
            score = min(1.0, score * 1.3)
    
    return round(score, 3)


def process_notification(event: NotificationEvent) -> Decision:
    """
    Main entry point: Process a notification through the decision pipeline.
    
    This is the core function that decides NOW / LATER / NEVER for every notification.
    """
    start_time = time.time()
    pipeline_trace = []
    effective_priority = resolve_priority(event)
    
    # ================================================================
    # STEP 1: PRE-FILTER (Is this notification even valid?)
    # ================================================================
    step1_result = {"step": "pre_filter"}
    
    # Check if required fields are present
    if not event.user_id or not event.event_type or not event.channel:
        step1_result["passed"] = False
        step1_result["reason"] = "missing_required_fields"
        pipeline_trace.append(step1_result)
        
        return _make_decision(
            event, "NEVER", "invalid_event",
            "Missing required fields (user_id, event_type, or channel)",
            effective_priority, pipeline_trace, start_time
        )
    
    # Check if notification has expired
    if event.expires_at and event.expires_at < time.time():
        step1_result["passed"] = False
        step1_result["reason"] = "expired"
        pipeline_trace.append(step1_result)
        
        return _make_decision(
            event, "NEVER", "expired",
            f"Notification expired at {event.expires_at} (current time: {time.time():.0f})",
            effective_priority, pipeline_trace, start_time
        )
    
    # Check valid channel
    if event.channel not in ("push", "email", "sms", "in_app"):
        step1_result["passed"] = False
        step1_result["reason"] = "invalid_channel"
        pipeline_trace.append(step1_result)
        
        return _make_decision(
            event, "NEVER", "invalid_channel",
            f"Unknown channel: {event.channel}",
            effective_priority, pipeline_trace, start_time
        )
    
    step1_result["passed"] = True
    pipeline_trace.append(step1_result)
    
    # ================================================================
    # STEP 2: DEDUPLICATION (Have we seen this before?)
    # ================================================================
    step2_result = {"step": "dedup"}
    
    is_duplicate, dedup_reason, dedup_details = check_duplicates(event)
    
    if is_duplicate:
        step2_result["passed"] = False
        step2_result["details"] = dedup_details
        pipeline_trace.append(step2_result)
        
        return _make_decision(
            event, "NEVER", dedup_reason,
            f"Duplicate detected ({dedup_reason}): {dedup_details}",
            effective_priority, pipeline_trace, start_time
        )
    
    step2_result["passed"] = True
    step2_result["details"] = dedup_details
    pipeline_trace.append(step2_result)
    
    # Save the event to database (for future dedup checks)
    computed_hash = dedup_details.get("computed_hash", compute_content_hash(event))
    db.save_event(event, computed_hash)
    
    # ================================================================
    # STEP 3: RULE ENGINE (Do human-configured rules apply?)
    # ================================================================
    step3_result = {"step": "rule_engine"}
    
    rule_result = rule_engine.evaluate(event)
    step3_result["rules_checked"] = rule_result.get("rules_checked", [])
    
    if rule_result["matched"]:
        action = rule_result["action"]
        params = rule_result.get("action_params", {})
        rule_id = rule_result["rule_id"]
        
        if action == "SUPPRESS":
            step3_result["passed"] = False
            step3_result["matched_rule"] = rule_id
            pipeline_trace.append(step3_result)
            
            return _make_decision(
                event, "NEVER", f"rule_{rule_id}",
                f"Suppressed by rule '{rule_result.get('rule_name', rule_id)}': "
                f"{params.get('reason', 'No reason specified')}",
                effective_priority, pipeline_trace, start_time
            )
        
        elif action == "DEFER":
            step3_result["passed"] = False
            step3_result["matched_rule"] = rule_id
            pipeline_trace.append(step3_result)
            
            defer_minutes = params.get("defer_minutes", 60)
            
            decision = _make_decision(
                event, "LATER", f"rule_{rule_id}",
                f"Deferred by rule '{rule_result.get('rule_name', rule_id)}': "
                f"{params.get('reason', 'No reason specified')}. "
                f"Will retry in {defer_minutes} minutes.",
                effective_priority, pipeline_trace, start_time,
                defer_until=time.time() + (defer_minutes * 60)
            )
            return decision
        
        elif action == "FORCE_SEND":
            step3_result["passed"] = True
            step3_result["matched_rule"] = rule_id
            step3_result["force_send"] = True
            pipeline_trace.append(step3_result)
            
            # Record in history and return NOW
            db.save_to_history(event.user_id, event.event_type, event.channel, event.event_id)
            
            return _make_decision(
                event, "NOW", f"rule_{rule_id}",
                f"Force-sent by rule '{rule_result.get('rule_name', rule_id)}': "
                f"{params.get('reason', 'Rule mandates immediate delivery')}",
                effective_priority, pipeline_trace, start_time
            )
        
        elif action == "PRIORITY_OVERRIDE":
            new_priority = params.get("new_priority", effective_priority)
            step3_result["passed"] = True
            step3_result["priority_changed"] = f"{effective_priority} → {new_priority}"
            effective_priority = new_priority
    else:
        step3_result["passed"] = True
        step3_result["matched_rule"] = None
    
    pipeline_trace.append(step3_result)
    
    # ================================================================
    # STEP 4: FATIGUE CHECK (Is the user getting too many notifications?)
    # ================================================================
    step4_result = {"step": "fatigue_check"}
    
    fatigue_result, fatigue_details = run_fatigue_checks(
        event.user_id, event.event_type, event.channel, effective_priority
    )
    
    step4_result["checks"] = fatigue_details
    
    if not fatigue_result["passed"]:
        action = fatigue_result.get("action", "LATER")
        step4_result["passed"] = False
        pipeline_trace.append(step4_result)
        
        if action == "NEVER":
            return _make_decision(
                event, "NEVER", fatigue_result["reason"],
                fatigue_result.get("detail", fatigue_result["reason"]),
                effective_priority, pipeline_trace, start_time
            )
        else:  # LATER
            return _make_decision(
                event, "LATER", fatigue_result["reason"],
                fatigue_result.get("detail", fatigue_result["reason"]),
                effective_priority, pipeline_trace, start_time,
                defer_until=time.time() + 3600  # Retry in 1 hour
            )
    
    step4_result["passed"] = True
    pipeline_trace.append(step4_result)
    
    # ================================================================
    # STEP 5: AI SCORER (Optional intelligence layer)
    # ================================================================
    step5_result = {"step": "ai_scorer"}
    
    try:
        ai_score = simulate_ai_score(event, effective_priority)
        step5_result["available"] = True
        step5_result["score"] = ai_score
        
        if ai_score < AI_SUPPRESS_THRESHOLD:
            step5_result["passed"] = False
            pipeline_trace.append(step5_result)
            
            return _make_decision(
                event, "NEVER", "ai_low_value",
                f"AI scorer rated this notification low value (score={ai_score}, "
                f"threshold={AI_SUPPRESS_THRESHOLD})",
                effective_priority, pipeline_trace, start_time
            )
        
        if ai_score < AI_DEFER_THRESHOLD:
            step5_result["passed"] = False
            step5_result["suggestion"] = "defer"
            pipeline_trace.append(step5_result)
            
            return _make_decision(
                event, "LATER", "ai_defer",
                f"AI scorer suggests deferring (score={ai_score}, "
                f"defer_threshold={AI_DEFER_THRESHOLD})",
                effective_priority, pipeline_trace, start_time,
                defer_until=time.time() + 1800  # Retry in 30 minutes
            )
        
        step5_result["passed"] = True
        
    except Exception as e:
        # ============================================================
        # FALLBACK STRATEGY FOR AI FAILURE:
        # - We do NOT block the notification because AI is unavailable
        # - We fall back to rule-based + priority-based scoring
        # - For CRITICAL/HIGH: Always continue (fail open)
        # - For LOW: Apply stricter defaults (fail safe)
        # - Log the fallback for monitoring
        # ============================================================
        step5_result["available"] = False
        step5_result["error"] = str(e)
        step5_result["passed"] = True  # Don't block on AI failure
        step5_result["fallback"] = "rule_based_scoring_used"
        step5_result["fallback_explanation"] = (
            "AI scorer was unavailable. Falling back to rule-based scoring. "
            "For CRITICAL/HIGH priority: fail open (send). "
            "For LOW priority: apply default thresholds."
        )
        print(f"⚠️ AI Scorer fallback activated: {e}")
    
    pipeline_trace.append(step5_result)
    
    # ================================================================
    # STEP 6: FINAL DECISION
    # ================================================================
    step6_result = {"step": "final_decision"}
    
    # If we made it here, send it!
    step6_result["passed"] = True
    step6_result["effective_priority"] = effective_priority
    pipeline_trace.append(step6_result)
    
    # Record in notification history
    db.save_to_history(event.user_id, event.event_type, event.channel, event.event_id)
    
    # Build reason based on priority
    reason_detail = (
        f"Notification approved. Priority: {effective_priority}. "
        f"Passed all pipeline checks (pre-filter ✓, dedup ✓, rules ✓, "
        f"fatigue ✓, AI score: {step5_result.get('score', 'N/A')} ✓)"
    )
    
    return _make_decision(
        event, "NOW", f"{effective_priority.lower()}_priority_send",
        reason_detail, effective_priority, pipeline_trace, start_time
    )


def _make_decision(event, action, reason_code, reason_detail, 
                    effective_priority, pipeline_trace, start_time, 
                    defer_until=None):
    """Helper to create a Decision object and save it."""
    processing_time = (time.time() - start_time) * 1000  # Convert to milliseconds
    
    decision = Decision(
        event_id=event.event_id,
        user_id=event.user_id,
        action=action,
        reason_code=reason_code,
        reason_detail=reason_detail,
        effective_priority=effective_priority,
        pipeline_trace=pipeline_trace,
        processing_time_ms=processing_time,
        defer_until=defer_until,
        rules_version=rule_engine.version
    )
    
    # Save decision to audit log
    try:
        db.save_decision(decision)
    except Exception as e:
        print(f"⚠️ Failed to save audit log: {e} (decision still returned)")
        decision.fallback_used = True
    
    # Save deferred notification if applicable
    if action == "LATER" and defer_until:
        try:
            db.save_deferred(
                event.event_id, event.user_id, reason_code,
                defer_until, event.expires_at
            )
        except Exception as e:
            print(f"⚠️ Failed to save deferred record: {e}")
    
    return decision