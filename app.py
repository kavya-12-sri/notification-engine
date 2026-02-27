"""
Notification Prioritization Engine - API Server

This is the main entry point. It creates a web server with
endpoints that other services can call to submit notifications
and query decisions.

Run with: python app.py
Then open: http://localhost:5000
"""

from flask import Flask, request, jsonify, render_template
from flask_cors import CORS
import time
import uuid

from models import NotificationEvent
from decision_engine import process_notification
from rule_engine import rule_engine
from storage import db

# ============================================================
# Create the Flask application
# ============================================================
app = Flask(__name__)
CORS(app)  # Allow requests from any origin (for dashboard)

# Track metrics in memory (simple approach for demo)
metrics = {
    "total_processed": 0,
    "decisions": {"NOW": 0, "LATER": 0, "NEVER": 0},
    "errors": 0,
    "start_time": time.time(),
    "avg_processing_ms": 0,
    "total_processing_ms": 0,
}


# ============================================================
# ENDPOINT 1: Submit a Notification (Synchronous)
# POST /v1/notifications/evaluate
# ============================================================
@app.route('/v1/notifications/evaluate', methods=['POST'])
def evaluate_notification():
    """
    Submit a notification and get an immediate decision.
    
    This is the MAIN endpoint. Services send notifications here
    and get back: NOW, LATER, or NEVER.
    """
    try:
        data = request.get_json()

        if not data:
            return jsonify({
                "error": "invalid_request",
                "message": "Request body must be valid JSON"
            }), 400

        # Validate required fields
        required_fields = ["user_id", "event_type", "channel", "source"]
        missing = [f for f in required_fields if not data.get(f)]
        if missing:
            return jsonify({
                "error": "validation_failed",
                "message": f"Missing required fields: {', '.join(missing)}",
                "details": [{"field": f, "message": "required"} for f in missing]
            }), 400

        # Create NotificationEvent from request data
        event = NotificationEvent(
            user_id=data["user_id"],
            event_type=data["event_type"],
            channel=data["channel"],
            source=data["source"],
            title=data.get("title", ""),
            message=data.get("message", ""),
            priority_hint=data.get("priority_hint", ""),
            timestamp=data.get("timestamp", time.time()),
            expires_at=data.get("expires_at"),
            dedupe_key=data.get("dedupe_key"),
            metadata=data.get("metadata", {}),
        )

        # Process through the decision pipeline!
        decision = process_notification(event)

        # Update metrics
        metrics["total_processed"] += 1
        metrics["decisions"][decision.action] = metrics["decisions"].get(decision.action, 0) + 1
        metrics["total_processing_ms"] += decision.processing_time_ms
        metrics["avg_processing_ms"] = (
            metrics["total_processing_ms"] / metrics["total_processed"]
        )

        # Return the decision
        response = decision.to_dict()
        response["event"] = event.to_dict()

        return jsonify(response), 200

    except Exception as e:
        metrics["errors"] += 1
        print(f"❌ Error processing notification: {e}")
        import traceback
        traceback.print_exc()

        return jsonify({
            "error": "internal_error",
            "message": str(e),
            "fallback_decision": "NOW",
            "fallback_reason": "Pipeline error - failing open for safety"
        }), 500


# ============================================================
# ENDPOINT 2: Submit a Notification (Asynchronous)
# POST /v1/notifications
# ============================================================
@app.route('/v1/notifications', methods=['POST'])
def submit_notification():
    """
    Submit a notification for async processing.
    Returns immediately with an event_id.
    (In this demo, processing is still synchronous but the
    response format follows the async pattern.)
    """
    try:
        data = request.get_json()

        if not data:
            return jsonify({"error": "invalid_request"}), 400

        required_fields = ["user_id", "event_type", "channel", "source"]
        missing = [f for f in required_fields if not data.get(f)]
        if missing:
            return jsonify({
                "error": "validation_failed",
                "missing_fields": missing
            }), 400

        event = NotificationEvent(
            user_id=data["user_id"],
            event_type=data["event_type"],
            channel=data["channel"],
            source=data["source"],
            title=data.get("title", ""),
            message=data.get("message", ""),
            priority_hint=data.get("priority_hint", ""),
            timestamp=data.get("timestamp", time.time()),
            expires_at=data.get("expires_at"),
            dedupe_key=data.get("dedupe_key"),
            metadata=data.get("metadata", {}),
        )

        # Process it (in production, this would go to a queue)
        decision = process_notification(event)

        metrics["total_processed"] += 1
        metrics["decisions"][decision.action] = metrics["decisions"].get(decision.action, 0) + 1

        return jsonify({
            "event_id": event.event_id,
            "status": "processed",
            "decision": decision.action,
            "reason": decision.reason_code
        }), 202

    except Exception as e:
        metrics["errors"] += 1
        return jsonify({"error": str(e)}), 500


# ============================================================
# ENDPOINT 3: Rules Management
# GET/POST/PUT /v1/rules
# ============================================================
@app.route('/v1/rules', methods=['GET'])
def get_rules():
    """Get all configured rules."""
    rules_data = rule_engine.get_all_rules()
    return jsonify(rules_data), 200


@app.route('/v1/rules', methods=['POST'])
def create_rule():
    """Create a new rule."""
    try:
        new_rule = request.get_json()

        if not new_rule:
            return jsonify({"error": "Request body required"}), 400

        required = ["rule_id", "name", "conditions", "action"]
        missing = [f for f in required if not new_rule.get(f)]
        if missing:
            return jsonify({"error": f"Missing fields: {', '.join(missing)}"}), 400

        if new_rule["action"] not in ("SUPPRESS", "DEFER", "FORCE_SEND", "PRIORITY_OVERRIDE"):
            return jsonify({"error": "action must be SUPPRESS, DEFER, FORCE_SEND, or PRIORITY_OVERRIDE"}), 400

        new_rule.setdefault("enabled", True)
        new_rule.setdefault("priority_order", 100)
        new_rule.setdefault("action_params", {})

        rule_engine.add_rule(new_rule)

        return jsonify({
            "status": "created",
            "rule_id": new_rule["rule_id"],
            "message": f"Rule '{new_rule['name']}' created successfully"
        }), 201

    except Exception as e:
        return jsonify({"error": str(e)}), 500


@app.route('/v1/rules/<rule_id>', methods=['PUT'])
def update_rule(rule_id):
    """Update an existing rule."""
    try:
        updated = request.get_json()
        if not updated:
            return jsonify({"error": "Request body required"}), 400

        updated["rule_id"] = rule_id
        rule_engine.update_rule(rule_id, updated)

        return jsonify({
            "status": "updated",
            "rule_id": rule_id
        }), 200

    except Exception as e:
        return jsonify({"error": str(e)}), 500


@app.route('/v1/rules/validate', methods=['POST'])
def validate_rule():
    """Dry-run: test a rule against sample events."""
    try:
        data = request.get_json()
        rule = data.get("rule")
        test_events = data.get("test_events", [])

        if not rule or not test_events:
            return jsonify({"error": "Provide 'rule' and 'test_events'"}), 400

        results = []
        for i, evt_data in enumerate(test_events):
            event = NotificationEvent(
                user_id=evt_data.get("user_id", "test_user"),
                event_type=evt_data.get("event_type", "unknown"),
                channel=evt_data.get("channel", "push"),
                source=evt_data.get("source", "test"),
                title=evt_data.get("title", ""),
                message=evt_data.get("message", ""),
                priority_hint=evt_data.get("priority_hint", ""),
            )

            # Temporarily add rule and evaluate
            from rule_engine import RuleEngine
            temp_engine = RuleEngine.__new__(RuleEngine)
            temp_engine.rules = [rule] if rule.get("enabled", True) else []
            temp_engine.version = "test"

            match_result = temp_engine.evaluate(event)

            results.append({
                "event_index": i,
                "would_match": match_result["matched"],
                "action": match_result.get("action") if match_result["matched"] else None
            })

        return jsonify({"results": results}), 200

    except Exception as e:
        return jsonify({"error": str(e)}), 500


# ============================================================
# ENDPOINT 4: Decision Query / Audit
# GET /v1/decisions
# ============================================================
@app.route('/v1/decisions', methods=['GET'])
def query_decisions():
    """
    Query decision history.
    Supports filtering by user_id and decision type.
    """
    user_id = request.args.get('user_id')
    decision_filter = request.args.get('decision')  # NOW / LATER / NEVER
    limit = request.args.get('limit', 50, type=int)

    decisions = db.get_decisions(
        user_id=user_id,
        decision_filter=decision_filter,
        limit=min(limit, 200)
    )

    return jsonify({
        "decisions": decisions,
        "total_returned": len(decisions),
        "filters": {
            "user_id": user_id,
            "decision": decision_filter,
            "limit": limit
        }
    }), 200


@app.route('/v1/decisions/<event_id>', methods=['GET'])
def get_decision(event_id):
    """Get a specific decision by event_id."""
    decisions = db.get_decisions()

    for d in decisions:
        if d.get("event_id") == event_id:
            return jsonify(d), 200

    return jsonify({"error": "Decision not found", "event_id": event_id}), 404


# ============================================================
# ENDPOINT 5: Metrics & Health
# GET /v1/metrics
# GET /v1/health
# ============================================================
@app.route('/v1/metrics', methods=['GET'])
def get_metrics():
    """Get system metrics."""
    uptime = time.time() - metrics["start_time"]

    return jsonify({
        "total_processed": metrics["total_processed"],
        "decision_breakdown": metrics["decisions"],
        "errors": metrics["errors"],
        "avg_processing_time_ms": round(metrics["avg_processing_ms"], 2),
        "uptime_seconds": round(uptime),
        "uptime_human": f"{uptime/3600:.1f} hours",
        "rules_version": rule_engine.version,
        "rules_count": len(rule_engine.rules),
    }), 200


@app.route('/v1/health', methods=['GET'])
def health_check():
    """Health check endpoint."""
    return jsonify({
        "status": "healthy",
        "timestamp": time.time(),
        "components": {
            "api": "up",
            "database": "up",
            "rule_engine": "up",
            "rules_loaded": len(rule_engine.rules),
        }
    }), 200


@app.route('/v1/stats', methods=['GET'])
def get_stats():
    """Get detailed statistics from the database."""
    stats = db.get_stats()
    return jsonify(stats), 200


@app.route('/v1/deferred', methods=['GET'])
def get_deferred():
    """Get deferred notifications."""
    deferred = db.get_deferred()
    return jsonify({"deferred": deferred, "count": len(deferred)}), 200


# ============================================================
# WEB DASHBOARD
# GET /
# ============================================================
@app.route('/')
def dashboard():
    """Serve the web dashboard."""
    return render_template('dashboard.html')


# ============================================================
# START THE SERVER
# ============================================================

# ============================================================
# ENDPOINT: Detailed Monitoring Metrics
# GET /v1/monitoring
# ============================================================
@app.route('/v1/monitoring', methods=['GET'])
def get_monitoring():
    """
    Detailed monitoring metrics for production observability.
    
    In production, these would feed into Grafana/Datadog/Prometheus.
    
    METRICS WE TRACK:
    1. Decision Metrics - Count of NOW/LATER/NEVER by event_type, channel
    2. Latency Metrics - Processing time percentiles (P50, P95, P99)
    3. Dedup Metrics - How many duplicates caught per layer
    4. Fatigue Metrics - How often each fatigue check triggers
    5. Reliability Metrics - Fallback activations, errors, circuit breaker states
    6. Business Metrics - Engagement rates, unsubscribe rates
    
    ALERTS WE WOULD SET:
    - High suppression rate (>40%) → Warning
    - AI scorer fallback rate elevated → High severity
    - Pipeline latency P99 > 500ms → High severity  
    - CRITICAL notification delayed → Critical alert (should never happen)
    - Audit log buffer growing → Database may be down
    - User unsubscribe spike → Possible alert fatigue issue
    """
    stats = db.get_stats()
    
    total = metrics["total_processed"] or 1
    now_count = metrics["decisions"].get("NOW", 0)
    later_count = metrics["decisions"].get("LATER", 0)
    never_count = metrics["decisions"].get("NEVER", 0)
    
    return jsonify({
        "decision_metrics": {
            "total_processed": metrics["total_processed"],
            "now_count": now_count,
            "now_percentage": round(now_count / total * 100, 1),
            "later_count": later_count,
            "later_percentage": round(later_count / total * 100, 1),
            "never_count": never_count,
            "never_percentage": round(never_count / total * 100, 1),
        },
        "latency_metrics": {
            "avg_processing_ms": round(metrics["avg_processing_ms"], 2),
            "note": "In production: track P50, P95, P99 percentiles"
        },
        "dedup_metrics": {
            "top_suppression_reasons": stats.get("top_suppression_reasons", {}),
        },
        "reliability_metrics": {
            "errors": metrics["errors"],
            "error_rate_percent": round(metrics["errors"] / total * 100, 2),
            "ai_fallbacks": "tracked_per_request",
            "note": "In production: track circuit breaker states, fallback rates"
        },
        "fatigue_metrics": {
            "note": "In production: track rate_limit_hits, cooldown_triggers, quiet_hour_deferrals, burst_detections"
        },
        "alerting_rules": {
            "high_suppression_rate": "Alert if NEVER > 40% of total",
            "ai_scorer_degraded": "Alert if fallback rate > 100/min for 5 min",
            "pipeline_latency_high": "Alert if P99 > 500ms",
            "critical_delayed": "Alert if any CRITICAL gets LATER (should never happen)",
            "audit_buffer_growing": "Alert if buffered logs > 10000",
            "user_unsubscribe_spike": "Alert if opt-out rate increases 50% week-over-week"
        }
    }), 200

if __name__ == '__main__':
    print("=" * 60)
    print("🔔 Notification Prioritization Engine")
    print("=" * 60)
    print(f"📋 Rules loaded: {len(rule_engine.rules)}")
    print(f"🌐 Dashboard: http://localhost:5000")
    print(f"📡 API Base:   http://localhost:5000/v1")
    print("=" * 60)
    print()
    print("Available Endpoints:")
    print("  POST /v1/notifications/evaluate  - Evaluate a notification")
    print("  POST /v1/notifications           - Submit (async-style)")
    print("  GET  /v1/decisions               - Query decisions")
    print("  GET  /v1/rules                   - View rules")
    print("  POST /v1/rules                   - Create rule")
    print("  GET  /v1/metrics                 - View metrics")
    print("  GET  /v1/health                  - Health check")
    print("  GET  /                           - Web Dashboard")
    print("=" * 60)

    app.run(debug=True, host='0.0.0.0', port=5000)