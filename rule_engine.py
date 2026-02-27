"""
Rule Engine Module.
Allows humans to configure notification behavior WITHOUT changing code.

Rules are stored in a JSON file (rules.json) that can be edited anytime.
The engine reloads rules automatically when the file changes.
"""

import json
import os
import time

RULES_FILE = "rules.json"


def create_default_rules():
    """Create the default rules file if it doesn't exist."""
    default_rules = {
        "version": "1.0",
        "description": "Notification routing rules - edit this file to change behavior!",
        "rules": [
            {
                "rule_id": "suppress_promos_night",
                "name": "Suppress promotions at night",
                "description": "Don't send promotional notifications between 10 PM and 7 AM",
                "enabled": True,
                "priority_order": 10,
                "conditions": {
                    "event_type": {"in": ["promotion", "feature_announcement"]},
                    "channel": {"in": ["push", "sms"]}
                },
                "time_condition": {
                    "not_between_hours": [7, 22]
                },
                "action": "DEFER",
                "action_params": {
                    "defer_minutes": 480,
                    "reason": "Promotional content deferred to daytime hours"
                }
            },
            {
                "rule_id": "always_send_security",
                "name": "Always send security alerts immediately",
                "description": "Security alerts bypass all other rules",
                "enabled": True,
                "priority_order": 1,
                "conditions": {
                    "event_type": {"in": ["security_alert", "two_factor_code"]}
                },
                "action": "FORCE_SEND",
                "action_params": {
                    "reason": "Security notifications always sent immediately"
                }
            },
            {
                "rule_id": "suppress_excessive_friend_activity",
                "name": "Suppress excessive friend activity notifications",
                "description": "If friend activity notifications are too frequent, suppress them",
                "enabled": True,
                "priority_order": 20,
                "conditions": {
                    "event_type": {"eq": "friend_activity"},
                    "channel": {"eq": "push"}
                },
                "action": "SUPPRESS",
                "action_params": {
                    "reason": "Friend activity notifications suppressed to reduce noise"
                }
            },
            {
                "rule_id": "upgrade_payment_priority",
                "name": "Upgrade payment notifications to HIGH priority",
                "description": "Payment-related notifications should be treated as high priority",
                "enabled": True,
                "priority_order": 5,
                "conditions": {
                    "event_type": {"in": ["payment_failure", "payment_success", "subscription_expiring"]}
                },
                "action": "PRIORITY_OVERRIDE",
                "action_params": {
                    "new_priority": "HIGH",
                    "reason": "Payment notifications elevated to HIGH priority"
                }
            }
        ]
    }
    
    with open(RULES_FILE, 'w') as f:
        json.dump(default_rules, f, indent=2)
    
    print(f"✅ Created default rules file: {RULES_FILE}")
    return default_rules


class RuleEngine:
    """
    Evaluates notification events against configurable rules.
    Rules are loaded from a JSON file and can be changed without restarting.
    """
    
    def __init__(self):
        self.rules = []
        self.version = "unknown"
        self.last_loaded = 0
        self.file_mtime = 0
        self._load_rules()
    
    def _load_rules(self):
        """Load rules from the JSON file."""
        if not os.path.exists(RULES_FILE):
            data = create_default_rules()
        else:
            try:
                with open(RULES_FILE, 'r') as f:
                    data = json.load(f)
            except (json.JSONDecodeError, IOError) as e:
                print(f"⚠️ Error loading rules: {e}. Using empty ruleset.")
                self.rules = []
                return
        
        self.rules = [r for r in data.get("rules", []) if r.get("enabled", True)]
        self.rules.sort(key=lambda r: r.get("priority_order", 100))
        self.version = data.get("version", "unknown")
        self.last_loaded = time.time()
        self.file_mtime = os.path.getmtime(RULES_FILE) if os.path.exists(RULES_FILE) else 0
        
        print(f"📋 Loaded {len(self.rules)} active rules (version: {self.version})")
    
    def _maybe_reload(self):
        """Reload rules if the file has been modified."""
        if os.path.exists(RULES_FILE):
            current_mtime = os.path.getmtime(RULES_FILE)
            if current_mtime > self.file_mtime:
                print("🔄 Rules file changed, reloading...")
                self._load_rules()
    
    def _match_condition(self, condition_value, event_value):
        """
        Check if an event field matches a condition.
        
        Supports:
            {"eq": "value"}          → exact match
            {"in": ["a", "b"]}       → is one of
            {"not_in": ["a", "b"]}   → is not one of
        """
        if isinstance(condition_value, dict):
            if "eq" in condition_value:
                return event_value == condition_value["eq"]
            if "in" in condition_value:
                return event_value in condition_value["in"]
            if "not_in" in condition_value:
                return event_value not in condition_value["not_in"]
        
        # Direct comparison
        return event_value == condition_value
    
    def _check_time_condition(self, time_cond):
        """Check time-based conditions."""
        import datetime
        current_hour = datetime.datetime.now().hour
        
        if "between_hours" in time_cond:
            start, end = time_cond["between_hours"]
            if start <= end:
                return start <= current_hour < end
            else:
                return current_hour >= start or current_hour < end
        
        if "not_between_hours" in time_cond:
            start, end = time_cond["not_between_hours"]
            if start <= end:
                in_range = start <= current_hour < end
            else:
                in_range = current_hour >= start or current_hour < end
            return not in_range
        
        return True
    
    def evaluate(self, event):
        """
        Evaluate an event against all rules.
        Returns the first matching rule's action, or None if no rules match.
        
        Returns:
            {
                "matched": True/False,
                "rule_id": "...",
                "action": "SUPPRESS" / "DEFER" / "FORCE_SEND" / "PRIORITY_OVERRIDE",
                "action_params": {...},
                "matched_rules_checked": [...]
            }
        """
        self._maybe_reload()  # Check if rules file changed
        
        rules_checked = []
        
        for rule in self.rules:
            rule_id = rule.get("rule_id", "unknown")
            conditions = rule.get("conditions", {})
            
            # Check all conditions (AND logic - all must match)
            all_match = True
            
            for field_name, condition_value in conditions.items():
                event_value = getattr(event, field_name, None)
                if event_value is None:
                    event_value = event.metadata.get(field_name)
                
                if not self._match_condition(condition_value, event_value):
                    all_match = False
                    break
            
            # Check time conditions if present
            if all_match and "time_condition" in rule:
                all_match = self._check_time_condition(rule["time_condition"])
            
            rules_checked.append({
                "rule_id": rule_id,
                "matched": all_match
            })
            
            if all_match:
                return {
                    "matched": True,
                    "rule_id": rule_id,
                    "rule_name": rule.get("name", ""),
                    "action": rule["action"],
                    "action_params": rule.get("action_params", {}),
                    "rules_checked": rules_checked
                }
        
        # No rules matched
        return {
            "matched": False,
            "rules_checked": rules_checked
        }
    
    def get_all_rules(self):
        """Return all rules (for the API)."""
        self._maybe_reload()
        if os.path.exists(RULES_FILE):
            with open(RULES_FILE, 'r') as f:
                return json.load(f)
        return {"rules": []}
    
    def update_rule(self, rule_id, updated_rule):
        """Update a specific rule in the rules file."""
        data = self.get_all_rules()
        
        for i, rule in enumerate(data.get("rules", [])):
            if rule.get("rule_id") == rule_id:
                data["rules"][i] = {**rule, **updated_rule}
                break
        else:
            # Rule not found, add it
            data["rules"].append(updated_rule)
        
        with open(RULES_FILE, 'w') as f:
            json.dump(data, f, indent=2)
        
        self._load_rules()
        return True
    
    def add_rule(self, new_rule):
        """Add a new rule."""
        data = self.get_all_rules()
        data["rules"].append(new_rule)
        
        with open(RULES_FILE, 'w') as f:
            json.dump(data, f, indent=2)
        
        self._load_rules()
        return True


# Single instance
rule_engine = RuleEngine()