"""
Automated Demo Script for the Notification Prioritization Engine.

Run this AFTER starting the server (python app.py).
It sends various test notifications and shows the results.

Usage: python test_demo.py
"""

import requests
import time
import json
import sys

BASE_URL = "http://localhost:5000"
EVALUATE_URL = f"{BASE_URL}/v1/notifications/evaluate"


def send(description, payload):
    """Send a notification and print the result."""
    print(f"\n{'='*60}")
    print(f"📤 TEST: {description}")
    print(f"{'='*60}")

    try:
        response = requests.post(
            EVALUATE_URL,
            json=payload,
            timeout=5
        )
        data = response.json()

        decision = data.get("decision", "ERROR")
        reason = data.get("reason_code", "unknown")
        detail = data.get("reason_detail", "")
        priority = data.get("effective_priority", "")
        proc_time = data.get("processing_time_ms", 0)

        # Color the decision
        colors = {"NOW": "✅", "LATER": "⏰", "NEVER": "🚫"}
        icon = colors.get(decision, "❓")

        print(f"\n  {icon} Decision: {decision}")
        print(f"  📋 Reason:   {reason}")
        print(f"  💬 Detail:   {detail}")
        print(f"  🎯 Priority: {priority}")
        print(f"  ⚡ Time:     {proc_time:.2f}ms")

        return data

    except requests.exceptions.ConnectionError:
        print(f"\n  ❌ ERROR: Cannot connect to server!")
        print(f"  Make sure you run 'python app.py' first in another terminal.")
        sys.exit(1)
    except Exception as e:
        print(f"\n  ❌ ERROR: {e}")
        return None


def run_demo():
    """Run the complete demo."""
    print("\n" + "🔔" * 30)
    print("  NOTIFICATION PRIORITIZATION ENGINE - DEMO")
    print("🔔" * 30)

    # Check server is running
    print("\n⏳ Checking server connection...")
    try:
        r = requests.get(f"{BASE_URL}/v1/health", timeout=3)
        print(f"✅ Server is running! Health: {r.json()['status']}")
    except:
        print("❌ Server is not running! Please start it first:")
        print("   Open a NEW terminal and run: python app.py")
        sys.exit(1)

    time.sleep(0.5)

    # ============================================================
    # TEST 1: Critical Security Alert (should always be NOW)
    # ============================================================
    send("1️⃣  Critical Security Alert → Should be NOW", {
        "user_id": "user_100",
        "event_type": "security_alert",
        "channel": "push",
        "source": "security_service",
        "title": "Suspicious login detected",
        "message": "Someone logged into your account from Tokyo, Japan",
        "priority_hint": "CRITICAL",
        "timestamp": time.time(),
    })
    time.sleep(0.3)

    # ============================================================
    # TEST 2: Direct Message (should be NOW)
    # ============================================================
    send("2️⃣  Direct Message → Should be NOW", {
        "user_id": "user_100",
        "event_type": "direct_message",
        "channel": "push",
        "source": "messaging_service",
        "title": "New message from Alice",
        "message": "Hey, are you coming to the meeting today?",
        "priority_hint": "HIGH",
        "timestamp": time.time(),
        "dedupe_key": "dm_alice_100_meeting",
    })
    time.sleep(0.3)

    # ============================================================
    # TEST 3: Exact Duplicate (should be NEVER)
    # ============================================================
    send("3️⃣  Exact Duplicate (same dedupe_key) → Should be NEVER", {
        "user_id": "user_100",
        "event_type": "direct_message",
        "channel": "push",
        "source": "messaging_service",
        "title": "New message from Alice",
        "message": "Hey, are you coming to the meeting today?",
        "priority_hint": "HIGH",
        "timestamp": time.time(),
        "dedupe_key": "dm_alice_100_meeting",
    })
    time.sleep(0.3)

    # ============================================================
    # TEST 4: Near Duplicate (slightly different message)
    # ============================================================
    send("4️⃣  Near-Duplicate (similar message) → Should be NEVER", {
        "user_id": "user_100",
        "event_type": "direct_message",
        "channel": "push",
        "source": "messaging_service",
        "title": "New message from Alice",
        "message": "Hey are you coming to the meeting today",
        "priority_hint": "HIGH",
        "timestamp": time.time(),
    })
    time.sleep(0.3)

    # ============================================================
    # TEST 5: Expired Notification (should be NEVER)
    # ============================================================
    send("5️⃣  Expired Notification → Should be NEVER", {
        "user_id": "user_100",
        "event_type": "reminder",
        "channel": "push",
        "source": "calendar_service",
        "title": "Meeting started!",
        "message": "Your meeting started 2 hours ago.",
        "priority_hint": "MEDIUM",
        "timestamp": time.time(),
        "expires_at": time.time() - 7200,  # Expired 2 hours ago
    })
    time.sleep(0.3)

    # ============================================================
    # TEST 6: Low Priority Promotion
    # ============================================================
    send("6️⃣  Low Priority Promotion → Depends on time/rules", {
        "user_id": "user_100",
        "event_type": "promotion",
        "channel": "email",
        "source": "marketing_service",
        "title": "50% off Premium!",
        "message": "Upgrade to premium today and save big!",
        "priority_hint": "LOW",
        "timestamp": time.time(),
    })
    time.sleep(0.3)

    # ============================================================
    # TEST 7: Payment Failure (priority should be upgraded by rule)
    # ============================================================
    send("7️⃣  Payment Failure → Rule upgrades to HIGH", {
        "user_id": "user_200",
        "event_type": "payment_failure",
        "channel": "email",
        "source": "billing_service",
        "title": "Payment failed",
        "message": "Your monthly subscription payment of \$9.99 was declined.",
        "priority_hint": "",
        "timestamp": time.time(),
    })
    time.sleep(0.3)

    # ============================================================
    # TEST 8: Invalid Notification (missing fields)
    # ============================================================
    send("8️⃣  Invalid Notification (missing fields) → Should be NEVER or 400", {
        "user_id": "",
        "event_type": "",
        "channel": "push",
        "source": "test",
        "title": "Invalid",
        "message": "This should fail validation",
    })
    time.sleep(0.3)

    # ============================================================
    # TEST 9: Burst Test (send many quickly to trigger fatigue)
    # ============================================================
    print(f"\n{'='*60}")
    print("9️⃣  BURST TEST: Sending 12 notifications rapidly...")
    print(f"{'='*60}")

    burst_results = []
    for i in range(12):
        result = send(f"   Burst #{i+1}/12", {
            "user_id": "user_300",
            "event_type": "friend_activity",
            "channel": "push",
            "source": "social_service",
            "title": f"Friend update #{i+1}",
            "message": f"Your friend did something cool (event {i+1})",
            "priority_hint": "LOW",
            "timestamp": time.time(),
        })
        if result:
            burst_results.append(result.get("decision", "ERROR"))
        time.sleep(0.1)

    print(f"\n📊 Burst Test Summary:")
    print(f"   NOW:   {burst_results.count('NOW')}")
    print(f"   LATER: {burst_results.count('LATER')}")
    print(f"   NEVER: {burst_results.count('NEVER')}")

    # ============================================================
    # FINAL: Show overall statistics
    # ============================================================
    print(f"\n\n{'🎯' * 30}")
    print("  DEMO COMPLETE - FETCHING STATISTICS")
    print(f"{'🎯' * 30}")

    try:
        metrics = requests.get(f"{BASE_URL}/v1/metrics").json()
        print(f"\n📊 Overall Metrics:")
        print(f"   Total Processed: {metrics.get('total_processed', 0)}")
        print(f"   Decisions: {json.dumps(metrics.get('decision_breakdown', {}), indent=6)}")
        print(f"   Avg Processing Time: {metrics.get('avg_processing_time_ms', 0):.2f}ms")
        print(f"   Rules Loaded: {metrics.get('rules_count', 0)}")

        stats = requests.get(f"{BASE_URL}/v1/stats").json()
        if stats.get("top_suppression_reasons"):
            print(f"\n🚫 Top Suppression Reasons:")
            for reason, count in stats["top_suppression_reasons"].items():
                print(f"   {reason}: {count}")

    except Exception as e:
        print(f"   Could not fetch stats: {e}")

    print(f"\n\n🌐 Open the dashboard in your browser: http://localhost:5000")
    print(f"📡 API documentation: See README.md")
    print(f"\n✅ All tests complete!")


if __name__ == "__main__":
    run_demo()