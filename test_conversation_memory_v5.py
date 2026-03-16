"""
Test v5: Use the CORRECT field names from the official UCSB API reference.

The official docs use camelCase: conversationId, continueGenerate, enableReasoning
We were using snake_case: conversation_id, continue_generate, enable_reasoning

The official docs also don't show parent_message_id at all — threading
may be automatic via conversationId.

Usage:
    BEDROCK_API_URL=https://... BEDROCK_API_KEY=... python3 test_conversation_memory_v5.py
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


def send(text: str, conversation_id: str | None = None) -> dict:
    """Send using official camelCase field names. No parent_message_id (not in docs)."""
    payload = {
        "message": {
            "content": [{"contentType": "text", "body": text}],
            "model": MODEL,
        },
        "continueGenerate": False,
        "enableReasoning": False,
    }
    if conversation_id:
        payload["conversationId"] = conversation_id

    print(f"\n--- SEND: \"{text}\"")
    print(f"    Payload: {json.dumps(payload)}")

    resp = requests.post(f"{API_URL}/conversation", headers=HEADERS, json=payload)
    print(f"    Status: {resp.status_code}")
    data = resp.json()
    print(f"    Response: {json.dumps(data)}")
    resp.raise_for_status()
    return data


def poll(conversation_id: str, our_message_id: str) -> dict:
    """Poll until our message has an assistant child."""
    max_attempts = max(1, POLL_TIMEOUT // max(1, POLL_INTERVAL))

    for attempt in range(max_attempts):
        time.sleep(POLL_INTERVAL)
        resp = requests.get(f"{API_URL}/conversation/{conversation_id}", headers=HEADERS)
        resp.raise_for_status()
        data = resp.json()
        msg_map = data.get("messageMap", {})

        # Check our message's children
        our_msg = msg_map.get(our_message_id, {})
        children = our_msg.get("children", [])
        if children:
            asst = msg_map.get(children[0], {})
            if asst.get("role") == "assistant":
                body = asst.get("content", [{}])[0].get("body", "")
                return {"reply": body, "assistant_id": children[0], "msg_map": msg_map}

        if our_message_id not in msg_map:
            print(f"    poll #{attempt+1}: message not in map yet...")
        else:
            print(f"    poll #{attempt+1}: no assistant child yet...")

    return {"reply": "(TIMEOUT)", "assistant_id": None, "msg_map": {}}


def dump_map(msg_map: dict, label: str = ""):
    """Pretty-print the message tree."""
    print(f"\n  messageMap ({label}) — {len(msg_map)} entries:")
    for mid, msg in msg_map.items():
        role = msg.get("role", "?")
        parent = msg.get("parent")
        children = msg.get("children", [])
        body = (msg.get("content", [{}])[0].get("body", "") or "")[:100]
        print(f"    {mid[:26]:26s} {role:10s} parent={str(parent)[:26]:26s} body={body}")


def main():
    print(f"API: {API_URL}")
    print(f"Model: {MODEL}")
    print(f"\nUsing official camelCase field names (conversationId, not conversation_id)\n")

    # ==== Turn 1: No conversationId (let server create) ====
    r1 = send("My name is Brad and the secret code is pineapple.")
    conv_id = r1.get("conversationId") or r1.get("conversation_id")
    msg1_id = r1.get("messageId") or r1.get("message_id")
    print(f"\n    conversationId: {conv_id}")

    p1 = poll(conv_id, msg1_id)
    print(f"    REPLY 1: {p1['reply'][:200]}")
    dump_map(p1["msg_map"], "after turn 1")

    # ==== Turn 2: Same conversationId, no parent (let server thread) ====
    r2 = send("What is my name? What is the secret code?", conversation_id=conv_id)
    msg2_id = r2.get("messageId") or r2.get("message_id")

    p2 = poll(conv_id, msg2_id)
    print(f"    REPLY 2: {p2['reply'][:300]}")
    dump_map(p2["msg_map"], "after turn 2")

    # ==== Turn 3: One more turn for good measure ====
    r3 = send("List everything you know about me from our conversation so far.", conversation_id=conv_id)
    msg3_id = r3.get("messageId") or r3.get("message_id")

    p3 = poll(conv_id, msg3_id)
    print(f"    REPLY 3: {p3['reply'][:300]}")
    dump_map(p3["msg_map"], "after turn 3")

    # ==== Verdict ====
    r2_lower = p2["reply"].lower()
    r3_lower = p3["reply"].lower()

    print(f"\n{'='*60}")
    print("RESULTS (using official camelCase field names):")
    print(f"  Turn 2:")
    print(f"    Knows 'Brad':      {'YES' if 'brad' in r2_lower else 'NO'}")
    print(f"    Knows 'pineapple': {'YES' if 'pineapple' in r2_lower else 'NO'}")
    print(f"  Turn 3:")
    print(f"    Knows 'Brad':      {'YES' if 'brad' in r3_lower else 'NO'}")
    print(f"    Knows 'pineapple': {'YES' if 'pineapple' in r3_lower else 'NO'}")

    if "brad" in r2_lower or "brad" in r3_lower:
        print("\n  >>> SERVER-SIDE MEMORY WORKS!")
        print("  >>> The fix: use camelCase field names (conversationId, not conversation_id)")
    else:
        print("\n  >>> STILL NO MEMORY even with correct field names.")
        print("  >>> Server-side conversation threading is broken for Bot API.")
    print(f"{'='*60}")


if __name__ == "__main__":
    main()
