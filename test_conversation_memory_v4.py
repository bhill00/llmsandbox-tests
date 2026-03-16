"""
Test v4: Clean conversation memory test with fixed polling.

Fixes the lastMessageId fallback that caused false positives in v3.
Also dumps full conversation history after all turns to see what's retained.

Usage:
    BEDROCK_API_URL=https://... BEDROCK_API_KEY=... python3 test_conversation_memory_v4.py
"""

import json
import os
import sys
import time

import requests

API_URL = os.environ.get("BEDROCK_API_URL")
API_KEY = os.environ.get("BEDROCK_API_KEY")
MODEL = os.environ.get("MODEL", "claude-v4.5-sonnet")
POLL_INTERVAL = 2
POLL_TIMEOUT = 90

if not API_URL or not API_KEY:
    print("ERROR: Set BEDROCK_API_URL and BEDROCK_API_KEY")
    sys.exit(1)

HEADERS = {"x-api-key": API_KEY, "Content-Type": "application/json"}


def send(text: str, conversation_id: str | None = None, parent_message_id: str | None = None) -> dict:
    """Send a message. Returns {conversationId, messageId}."""
    payload = {
        "message": {
            "content": [{"contentType": "text", "body": text}],
            "model": MODEL,
        }
    }
    if conversation_id:
        payload["conversation_id"] = conversation_id
    if parent_message_id:
        payload["message"]["parent_message_id"] = parent_message_id

    print(f"\n--- SEND: \"{text}\"")
    print(f"    conv_id={conversation_id or '(auto)'}  parent={parent_message_id or '(none)'}")

    resp = requests.post(f"{API_URL}/conversation", headers=HEADERS, json=payload)
    resp.raise_for_status()
    data = resp.json()
    print(f"    → conversationId={data.get('conversationId')}  messageId={data.get('messageId')}")
    return data


def poll(conversation_id: str, our_message_id: str) -> dict:
    """Poll until OUR message has an assistant child. No lastMessageId fallback."""
    max_attempts = max(1, POLL_TIMEOUT // max(1, POLL_INTERVAL))

    for attempt in range(max_attempts):
        time.sleep(POLL_INTERVAL)
        resp = requests.get(f"{API_URL}/conversation/{conversation_id}", headers=HEADERS)
        resp.raise_for_status()
        data = resp.json()
        msg_map = data.get("messageMap", {})

        # ONLY check for children of OUR specific message — no fallback
        our_msg = msg_map.get(our_message_id, {})
        children = our_msg.get("children", [])
        if children:
            asst = msg_map.get(children[0], {})
            if asst.get("role") == "assistant":
                body = asst.get("content", [{}])[0].get("body", "")
                return {
                    "reply": body,
                    "assistant_id": children[0],
                    "msg_map": msg_map,
                    "polls": attempt + 1,
                }

        # Show what we see
        if our_message_id not in msg_map:
            print(f"    poll #{attempt+1}: our message {our_message_id[:16]}... not in messageMap yet")
        else:
            print(f"    poll #{attempt+1}: our message found but no assistant child yet")

    return {"reply": "(TIMEOUT)", "assistant_id": None, "msg_map": {}, "polls": max_attempts}


def dump_full(conversation_id: str, label: str):
    """Fetch and dump the full conversation."""
    resp = requests.get(f"{API_URL}/conversation/{conversation_id}", headers=HEADERS)
    resp.raise_for_status()
    data = resp.json()
    msg_map = data.get("messageMap", {})
    last = data.get("lastMessageId", "?")

    print(f"\n  Full conversation ({label}) — lastMessageId={last}")
    print(f"  {len(msg_map)} messages in map:")
    for mid, msg in msg_map.items():
        role = msg.get("role", "?")
        parent = msg.get("parent")
        children = msg.get("children", [])
        body = (msg.get("content", [{}])[0].get("body", "") or "")[:100]
        tag = " ← LAST" if mid == last else ""
        print(f"    {mid[:26]:26s}  {role:10s}  parent={str(parent)[:26]:26s}  body={body}{tag}")
    return msg_map


def main():
    print(f"API: {API_URL}")
    print(f"Model: {MODEL}\n")

    # ==== Turn 1 ====
    r1 = send("My name is Brad and the secret word is pineapple.")
    conv_id = r1["conversationId"]
    p1 = poll(conv_id, r1["messageId"])
    print(f"    REPLY: {p1['reply'][:200]}")
    asst1_id = p1["assistant_id"]

    dump_full(conv_id, "after turn 1")

    # ==== Turn 2: conv_id + parent=assistant (the most correct threading) ====
    r2 = send("What is my name and what is the secret word?",
              conversation_id=conv_id,
              parent_message_id=asst1_id)
    p2 = poll(conv_id, r2["messageId"])
    print(f"    REPLY: {p2['reply'][:300]}")

    dump_full(conv_id, "after turn 2")

    # ==== Turn 3: conv_id only, no parent (does server auto-thread?) ====
    r3 = send("Repeat back everything you know about me from this conversation.",
              conversation_id=conv_id)
    p3 = poll(conv_id, r3["messageId"])
    print(f"    REPLY: {p3['reply'][:300]}")

    dump_full(conv_id, "after turn 3")

    # ==== Verdict ====
    r2_text = p2["reply"].lower()
    r3_text = p3["reply"].lower()

    print(f"\n{'='*60}")
    print("RESULTS:")
    print(f"  Turn 2 (with parent_message_id):")
    print(f"    Knows 'Brad':      {'YES' if 'brad' in r2_text else 'NO'}")
    print(f"    Knows 'pineapple': {'YES' if 'pineapple' in r2_text else 'NO'}")
    print(f"  Turn 3 (no parent, auto-thread?):")
    print(f"    Knows 'Brad':      {'YES' if 'brad' in r3_text else 'NO'}")
    print(f"    Knows 'pineapple': {'YES' if 'pineapple' in r3_text else 'NO'}")

    if "brad" in r2_text or "brad" in r3_text:
        print("\n  >>> SERVER-SIDE MEMORY WORKS in at least one mode!")
    else:
        print("\n  >>> SERVER-SIDE MEMORY DOES NOT WORK.")
        print("  >>> parent_message_id is ignored; each turn is isolated.")
    print(f"{'='*60}")


if __name__ == "__main__":
    main()
