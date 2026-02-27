"""
Duplicate Detection Module.
Prevents sending the same notification twice.

Three layers of checking:
1. Exact match by dedupe_key (if provided)
2. Exact match by content hash (computed from notification content)
3. Near-duplicate detection (catches similar but not identical notifications)
"""

import hashlib
import re
from config import DEDUP_WINDOW_SECONDS, NEAR_DUPLICATE_THRESHOLD
from storage import db


def normalize_text(text):
    """
    Clean up text for comparison.
    Example: "  Hello, World!!  " → "hello world"
    """
    if not text:
        return ""
    text = text.lower().strip()
    text = re.sub(r'[^\w\s]', '', text)  # Remove punctuation
    text = re.sub(r'\s+', ' ', text)     # Collapse whitespace
    return text


def compute_content_hash(event):
    """
    Create a unique fingerprint for this notification's content.
    Same content → same hash. Different content → different hash.
    """
    # Combine key fields into one string
    canonical = "|".join([
        event.user_id,
        event.event_type,
        event.source,
        event.channel,
        normalize_text(event.title),
        normalize_text(event.message),
        # Bucket timestamp to 5-minute windows (catches retries)
        str(int(event.timestamp) // 300)
    ])
    
    # SHA-256 produces a unique hash
    return hashlib.sha256(canonical.encode()).hexdigest()


def text_similarity(text1, text2):
    """
    Calculate how similar two texts are (0.0 = completely different, 1.0 = identical).
    Uses a simple word-overlap method (Jaccard similarity).
    
    Example:
        "New message from Alice" vs "New message from Alice!" → 1.0 (identical after cleanup)
        "New message from Alice" vs "New message from Bob"    → 0.75 (3 of 4 words match)
        "Hello world" vs "Goodbye moon"                        → 0.0 (no words match)
    """
    words1 = set(normalize_text(text1).split())
    words2 = set(normalize_text(text2).split())
    
    if not words1 and not words2:
        return 1.0  # Both empty = same
    if not words1 or not words2:
        return 0.0  # One empty, one not = different
    
    # Jaccard similarity: size of intersection / size of union
    intersection = words1 & words2  # Words in BOTH texts
    union = words1 | words2         # Words in EITHER text
    
    return len(intersection) / len(union)


def check_duplicates(event):
    """
    Main deduplication function. Checks all three layers.
    
    Returns:
        (is_duplicate: bool, reason: str, details: dict)
    """
    computed_hash = compute_content_hash(event)
    
    # ========== LAYER 1: Check exact dedupe_key ==========
    if event.dedupe_key:
        existing = db.check_dedupe_key(event.dedupe_key, DEDUP_WINDOW_SECONDS)
        if existing:
            return True, "exact_dedupe_key", {
                "matched_event_id": existing["event_id"],
                "dedupe_key": event.dedupe_key,
                "layer": "dedupe_key"
            }
    
    # ========== LAYER 2: Check content hash ==========
    existing = db.check_exact_duplicate(computed_hash, DEDUP_WINDOW_SECONDS)
    if existing:
        return True, "content_hash_match", {
            "matched_event_id": existing["event_id"],
            "computed_hash": computed_hash[:16] + "...",
            "layer": "content_hash"
        }
    
    # ========== LAYER 3: Check near-duplicates ==========
    recent_messages = db.get_recent_messages(
        event.user_id, event.event_type, DEDUP_WINDOW_SECONDS
    )
    
    event_text = f"{event.title} {event.message}"
    
    for recent in recent_messages:
        recent_text = f"{recent.get('title', '')} {recent.get('message', '')}"
        similarity = text_similarity(event_text, recent_text)
        
        if similarity >= NEAR_DUPLICATE_THRESHOLD:
            return True, "near_duplicate", {
                "matched_event_id": recent["event_id"],
                "similarity": round(similarity, 3),
                "threshold": NEAR_DUPLICATE_THRESHOLD,
                "layer": "near_duplicate"
            }
    
    # No duplicates found!
    return False, "no_duplicate", {"computed_hash": computed_hash}