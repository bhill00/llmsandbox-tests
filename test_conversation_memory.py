"""
Test: Does the UCSB LLM Sandbox Bot API have server-side conversation memory?

This script sends two messages in a threaded conversation:
  1. "My name is Brad."
  2. "What is my name?"  (with ONLY this text — no history stuffing)

If the server reconstructs history via trace_to_root(), the model should
know the name is "Brad". If it doesn't, the API is effectively stateless.

Usage:
    BEDROCK_API_URL=https://... BEDROCK_API_KEY=... python test_conversation_memory.py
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
    """Send a message and return the POST response JSON."""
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
    print(f"  model:             {MODEL}")
    print(f"\nPayload:\n{json.dumps(payload, indent=2)}")

    resp = requests.post(f"{API_URL}/conversation", headers=HEADERS, json=payload)
    print(f"\nPOST status: {resp.status_code}")
    print(f"POST response: {json.dumps(resp.json(), indent=2)}")
    resp.raise_for_status()

    return {
        "client_message_id": message_id,
        "server_message_id": resp.json().get("messageId", message_id),
        "response": resp.json(),
    }


def poll_for_reply(conversation_id: str, server_message_id: str) -> str:
    """Poll until the assistant reply appears. Return the reply text."""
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
        last_id = data.get("lastMessageId")

        # Show full messageMap on first and last poll (or when we get a reply)
        if attempt == 0:
            print(f"\n--- messageMap (poll #{attempt+1}) ---")
            print(json.dumps(msg_map, indent=2, default=str)[:3000])

        # Check children of the server message
        user_msg = msg_map.get(server_message_id, {})
        children = user_msg.get("children", [])
        if children:
            assistant_msg = msg_map.get(children[0], {})
            if assistant_msg.get("role") == "assistant":
                body = assistant_msg.get("content", [{}])[0].get("body", "")
                print(f"\n--- messageMap (poll #{attempt+1}, got reply) ---")
                print(json.dumps(msg_map, indent=2, default=str)[:5000])
                return body

        # Fallback: lastMessageId
        if last_id:
            last_msg = msg_map.get(last_id, {})
            if last_msg.get("role") == "assistant":
                body = last_msg.get("content", [{}])[0].get("body", "")
                print(f"\n--- messageMap (poll #{attempt+1}, got reply via lastMessageId) ---")
                print(json.dumps(msg_map, indent=2, default=str)[:5000])
                return body

        print(f"  poll #{attempt+1}/{max_attempts} — waiting...")

    print("\nTIMED OUT waiting for reply")
    return ""


def main():
    conversation_id = str(uuid.uuid4())
    print(f"Starting conversation: {conversation_id}")
    print(f"API URL: {API_URL}")
    print(f"Model: {MODEL}")

    # ---- Turn 1: Establish a fact ----
    result1 = send_message(conversation_id, "My name is Brad.", None)
    reply1 = poll_for_reply(conversation_id, result1["server_message_id"])
    print(f"\n>>> REPLY 1: {reply1[:500]}")

    # ---- Turn 2: Test recall WITHOUT stuffing history ----
    # This is the key test: we ONLY send "What is my name?" with no prior context.
    # If the server does trace_to_root() history reconstruction, the model should
    # know the answer. If not, it won't.
    result2 = send_message(
        conversation_id,
        "What is my name?",
        parent_message_id=result1["server_message_id"],
    )
    reply2 = poll_for_reply(conversation_id, result2["server_message_id"])
    print(f"\n>>> REPLY 2: {reply2[:500]}")

    # ---- Verdict ----
    print(f"\n{'='*60}")
    print("VERDICT:")
    if "brad" in reply2.lower():
        print("  SERVER-SIDE MEMORY WORKS!")
        print("  The model recalled 'Brad' without client-side history stuffing.")
        print("  The API is NOT stateless — trace_to_root() is active.")
    else:
        print("  SERVER-SIDE MEMORY DOES NOT WORK (or is disabled for Bot API).")
        print("  The model could not recall information from the prior turn.")
        print("  Client-side context management is required.")
    print(f"{'='*60}")

    # ---- Bonus: Turn 3 with no parent_message_id (orphan) to test isolation ----
    print("\n\n--- BONUS TEST: Orphan message (no parent_message_id) ---")
    result3 = send_message(
        conversation_id,
        "What is my name?",
        parent_message_id=None,  # intentionally orphaned
    )
    reply3 = poll_for_reply(conversation_id, result3["server_message_id"])
    print(f"\n>>> REPLY 3 (orphan): {reply3[:500]}")

    if "brad" in reply3.lower():
        print("  Even orphan messages can recall history (conversation-level memory?).")
    else:
        print("  Orphan messages have no memory (expected if memory is per-thread).")


if __name__ == "__main__":
    main()
