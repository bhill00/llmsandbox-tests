"""
Test v2: Does parent_message_id need to point to the ASSISTANT message?

Previous test used the user message's server ID as parent. This test tries
using the assistant message's ID instead, since trace_to_root() would need:
  system → user1 → assistant1 → user2
not:
  system → user1 → user2  (skips assistant!)

Usage:
    BEDROCK_API_URL=https://... BEDROCK_API_KEY=... python3 test_conversation_memory_v2.py
"""

import json
import os
import sys
import time
import uuid

import requests

API_URL = os.environ.get("BEDROCK_API_URL")
API_KEY = os.environ.get("BEDROCK_API_KEY")
MODEL = os.environ.get("MODEL", "claude-v4.5-sonnet")
POLL_INTERVAL = 2
POLL_TIMEOUT = 60

if not API_URL or not API_KEY:
    print("ERROR: Set BEDROCK_API_URL and BEDROCK_API_KEY environment variables")
    sys.exit(1)

HEADERS = {"x-api-key": API_KEY, "Content-Type": "application/json"}


def send_message(conversation_id: str, text: str, parent_message_id: str | None) -> dict:
    """Send a message and return the POST response."""
    message_id = str(uuid.uuid4())
    payload = {
        "conversation_id": conversation_id,
        "message": {
            "role": "user",
            "content": [{"contentType": "text", "body": text}],
            "model": MODEL,
            "parent_message_id": parent_message_id,
            "message_id": message_id,
        },
        "continue_generate": False,
        "enable_reasoning": False,
    }

    print(f"\n{'='*60}")
    print(f"SENDING: {text}")
    print(f"  conversation_id:   {conversation_id}")
    print(f"  parent_message_id: {parent_message_id}")
    print(f"  message_id:        {message_id}")

    resp = requests.post(f"{API_URL}/conversation", headers=HEADERS, json=payload)
    print(f"  POST status: {resp.status_code}")
    resp_json = resp.json()
    print(f"  POST response: {json.dumps(resp_json, indent=2)}")
    resp.raise_for_status()

    return {
        "client_message_id": message_id,
        "server_message_id": resp_json.get("messageId", message_id),
    }


def poll_for_reply(conversation_id: str, server_message_id: str) -> dict:
    """Poll until assistant reply appears. Return reply text AND assistant message ID."""
    max_attempts = max(1, POLL_TIMEOUT // max(1, POLL_INTERVAL))

    for attempt in range(max_attempts):
        time.sleep(POLL_INTERVAL)
        resp = requests.get(
            f"{API_URL}/conversation/{conversation_id}",
            headers=HEADERS,
        )
        resp.raise_for_status()
        data = resp.json()
        msg_map = data.get("messageMap", {})

        # Look for assistant reply as child of the server message
        user_msg = msg_map.get(server_message_id, {})
        children = user_msg.get("children", [])
        if children:
            assistant_id = children[0]
            assistant_msg = msg_map.get(assistant_id, {})
            if assistant_msg.get("role") == "assistant":
                body = assistant_msg.get("content", [{}])[0].get("body", "")
                parent = assistant_msg.get("parent")
                print(f"\n  Got reply (poll #{attempt+1})")
                print(f"  Assistant message ID: {assistant_id}")
                print(f"  Assistant parent:     {parent}")
                return {"reply": body, "assistant_id": assistant_id, "msg_map": msg_map}

        # Fallback: lastMessageId
        last_id = data.get("lastMessageId")
        if last_id:
            last_msg = msg_map.get(last_id, {})
            if last_msg.get("role") == "assistant":
                body = last_msg.get("content", [{}])[0].get("body", "")
                print(f"\n  Got reply via lastMessageId (poll #{attempt+1})")
                print(f"  Assistant message ID: {last_id}")
                return {"reply": body, "assistant_id": last_id, "msg_map": msg_map}

        print(f"  poll #{attempt+1}/{max_attempts} — waiting...")

    print("\n  TIMED OUT")
    return {"reply": "", "assistant_id": None, "msg_map": {}}


def dump_tree(msg_map: dict):
    """Print the message tree structure."""
    print("\n  Message tree:")
    for mid, msg in msg_map.items():
        role = msg.get("role", "?")
        parent = msg.get("parent")
        children = msg.get("children", [])
        body = ""
        content = msg.get("content", [])
        if content:
            body = content[0].get("body", "")[:80]
        print(f"    [{mid[:20]:20s}] role={role:10s} parent={str(parent)[:20]:20s} children={children}  body={body}")


def main():
    conversation_id = str(uuid.uuid4())
    print(f"Conversation: {conversation_id}")
    print(f"API: {API_URL}")
    print(f"Model: {MODEL}")

    # ================================================================
    # TEST A: Use ASSISTANT message ID as parent (the hypothesis)
    # ================================================================
    print(f"\n\n{'#'*60}")
    print("# TEST A: parent_message_id = ASSISTANT message ID")
    print(f"{'#'*60}")

    # Turn 1
    r1 = send_message(conversation_id, "My name is Brad.", None)
    p1 = poll_for_reply(conversation_id, r1["server_message_id"])
    print(f"\n  REPLY 1: {p1['reply'][:200]}")
    dump_tree(p1["msg_map"])

    # Turn 2: parent = assistant's message ID (not the user's)
    print(f"\n  Using assistant ID as parent: {p1['assistant_id']}")
    r2 = send_message(conversation_id, "What is my name?", p1["assistant_id"])
    p2 = poll_for_reply(conversation_id, r2["server_message_id"])
    print(f"\n  REPLY 2: {p2['reply'][:200]}")
    dump_tree(p2["msg_map"])

    knows_name_a = "brad" in p2["reply"].lower()

    # ================================================================
    # TEST B: Use USER message ID as parent (what we did before)
    # ================================================================
    print(f"\n\n{'#'*60}")
    print("# TEST B: parent_message_id = USER message ID (previous approach)")
    print(f"{'#'*60}")

    conversation_id_b = str(uuid.uuid4())

    r3 = send_message(conversation_id_b, "My favorite color is green.", None)
    p3 = poll_for_reply(conversation_id_b, r3["server_message_id"])
    print(f"\n  REPLY 3: {p3['reply'][:200]}")

    # Turn 2: parent = user's server message ID (old approach)
    print(f"\n  Using USER msg ID as parent: {r3['server_message_id']}")
    r4 = send_message(conversation_id_b, "What is my favorite color?", r3["server_message_id"])
    p4 = poll_for_reply(conversation_id_b, r4["server_message_id"])
    print(f"\n  REPLY 4: {p4['reply'][:200]}")
    dump_tree(p4["msg_map"])

    knows_color_b = "green" in p4["reply"].lower()

    # ================================================================
    # VERDICT
    # ================================================================
    print(f"\n\n{'='*60}")
    print("RESULTS:")
    print(f"  Test A (assistant ID as parent): {'MEMORY WORKS' if knows_name_a else 'NO MEMORY'}")
    print(f"  Test B (user ID as parent):      {'MEMORY WORKS' if knows_color_b else 'NO MEMORY'}")
    print()
    if knows_name_a and not knows_color_b:
        print("  >>> CONFIRMED: parent_message_id must point to the ASSISTANT message!")
        print("  >>> Both the proxy and extension were threading incorrectly.")
    elif knows_name_a and knows_color_b:
        print("  >>> Both approaches work. Server handles either parent correctly.")
    elif not knows_name_a and not knows_color_b:
        print("  >>> Neither approach works. Server-side memory is truly broken/disabled.")
    else:
        print("  >>> Unexpected: only user-ID approach works?")
    print(f"{'='*60}")


if __name__ == "__main__":
    main()
