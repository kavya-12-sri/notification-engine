"""
Data models - defines the structure of our data.
Think of these as templates/blueprints for our information.
"""

import uuid
import time
from dataclasses import dataclass, field
from typing import Optional, Dict, Any, List


@dataclass
class NotificationEvent:
    """
    Represents an incoming notification.
    This is what services send to our engine.
    """
    user_id: str
    event_type: str
    channel: str  # push / email / sms / in_app
    source: str
    title: str = ""
    message: str = ""
    priority_hint: str = ""  # CRITICAL / HIGH / MEDIUM / LOW
    timestamp: float = field(default_factory=time.time)
    expires_at: Optional[float] = None
    dedupe_key: Optional[str] = None
    metadata: Dict[str, Any] = field(default_factory=dict)
    
    # Auto-generated
    event_id: str = field(default_factory=lambda: str(uuid.uuid4()))
    received_at: float = field(default_factory=time.time)

    def to_dict(self):
        """Convert to dictionary (for JSON responses)."""
        return {
            "event_id": self.event_id,
            "user_id": self.user_id,
            "event_type": self.event_type,
            "channel": self.channel,
            "source": self.source,
            "title": self.title,
            "message": self.message,
            "priority_hint": self.priority_hint,
            "timestamp": self.timestamp,
            "expires_at": self.expires_at,
            "dedupe_key": self.dedupe_key,
            "metadata": self.metadata,
        }


@dataclass
class PipelineStep:
    """Records what happened at each step of the decision pipeline."""
    step_name: str
    passed: bool
    details: Dict[str, Any] = field(default_factory=dict)


@dataclass
class Decision:
    """
    The output of our engine.
    For every notification, we decide: NOW, LATER, or NEVER.
    """
    event_id: str
    user_id: str
    action: str  # "NOW" / "LATER" / "NEVER"
    reason_code: str  # Machine-readable reason
    reason_detail: str  # Human-readable explanation
    effective_priority: str
    pipeline_trace: List[Dict[str, Any]] = field(default_factory=list)
    processing_time_ms: float = 0
    defer_until: Optional[float] = None  # For LATER decisions
    fallback_used: bool = False
    rules_version: str = "1.0"

    def to_dict(self):
        """Convert to dictionary (for JSON responses)."""
        return {
            "event_id": self.event_id,
            "user_id": self.user_id,
            "decision": self.action,
            "reason_code": self.reason_code,
            "reason_detail": self.reason_detail,
            "effective_priority": self.effective_priority,
            "pipeline_trace": self.pipeline_trace,
            "processing_time_ms": round(self.processing_time_ms, 2),
            "defer_until": self.defer_until,
            "fallback_used": self.fallback_used,
        }