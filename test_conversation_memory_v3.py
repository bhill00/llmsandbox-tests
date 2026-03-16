"""
Test v3: Use the minimal payload from the official Postman collection.

The Postman collection shows a much simpler payload:
  {"message": {"content": [{"contentType": "text", "body": "Hello"}], "model": "..."}}

No conversation_id, no parent_message_id, no role, no message_id.
Let's see if the server manages threading automatically.

Usage:
    BEDROCK_API_URL=https://... BEDROCK_API_KEY=... python3 test_conversation_memory_v3.py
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
POLL_TIMEOUT = 60

if not API_URL or not API_KEY:
    print("ERROR: Set BEDROCK_API_URL and BEDROCK_API_KEY")
    sys.exit(1)

HEADERS = {"x-api-key": API_KEY, "Content-Type": "application/json"}


def send_minimal(text: str, conversation_id: str | None = None) -> dict:
    """Send using the minimal Postman-style payload."""
    payload = {
        "message": {
            "content": [{"contentType": "text", "body": text}],
            "model": MODEL,
        }
    }
    # Only include conversation_id if we have one (for follow-up messages)
    if conversation_id:
        payload["conversation_id"] = conversation_id

    print(f"\n{'='*60}")
    print(f"SENDING: {text}")
    print(f"Payload:\n{json.dumps(payload, indent=2)}")

    resp = requests.post(f"{API_URL}/conversation", headers=HEADERS, json=payload)
    print(f"POST status: {resp.status_code}")
    resp_json = resp.json()
    print(f"POST response: {json.dumps(resp_json, indent=2)}")
    resp.raise_for_status()
    return resp_json


def send_with_conv_and_parent(text: str, conversation_id: str, parent_message_id: str) -> dict:
    """Send with conversation_id and parent_message_id but still minimal."""
    payload = {
        "conversation_id": conversation_id,
        "message": {
            "content": [{"contentType": "text", "body": text}],
            "model": MODEL,
            "parent_message_id": parent_message_id,
        }
    }

    print(f"\n{'='*60}")
    print(f"SENDING: {text}")
    print(f"Payload:\n{json.dumps(payload, indent=2)}")

    resp = requests.post(f"{API_URL}/conversation", headers=HEADERS, json=payload)
    print(f"POST status: {resp.status_code}")
    resp_json = resp.json()
    print(f"POST response: {json.dumps(resp_json, indent=2)}")
    resp.raise_for_status()
    return resp_json


def get_conversation(conversation_id: str) -> dict:
    """GET the full conversation."""
    resp = requests.get(
        f"{API_URL}/conversation/{conversation_id}",
        headers=HEADERS,
    )
    resp.raise_for_status()
    return resp.json()


def poll_reply(conversation_id: str, server_message_id: str) -> dict:
    """Poll for reply. Returns {reply, assistant_id, msg_map}."""
    max_attempts = max(1, POLL_TIMEOUT // max(1, POLL_INTERVAL))

    for attempt in range(max_attempts):
        time.sleep(POLL_INTERVAL)
        data = get_conversation(conversation_id)
        msg_map = data.get("messageMap", {})

        # Find assistant reply
        user_msg = msg_map.get(server_message_id, {})
        children = user_msg.get("children", [])
        if children:
            asst = msg_map.get(children[0], {})
            if asst.get("role") == "assistant":
                body = asst.get("content", [{}])[0].get("body", "")
                return {"reply": body, "assistant_id": children[0], "msg_map": msg_map}

        # Fallback
        last_id = data.get("lastMessageId")
        if last_id:
            last = msg_map.get(last_id, {})
            if last.get("role") == "assistant":
                body = last.get("content", [{}])[0].get("body", "")
                return {"reply": body, "assistant_id": last_id, "msg_map": msg_map}

        print(f"  poll #{attempt+1}/{max_attempts}...")

    return {"reply": "", "assistant_id": None, "msg_map": {}}


def dump_tree(msg_map: dict, label: str = ""):
    """Print message tree."""
    print(f"\n  Message tree{' (' + label + ')' if label else ''}:")
    for mid, msg in msg_map.items():
        role = msg.get("role", "?")
        parent = msg.get("parent")
        children = msg.get("children", [])
        body = (msg.get("content", [{}])[0].get("body", "") or "")[:80]
        print(f"    [{mid[:24]:24s}] role={role:10s} parent={str(parent)[:24]:24s} body={body}")


def main():
    print(f"API: {API_URL}")
    print(f"Model: {MODEL}")

    # ================================================================
    # TEST A: Fully minimal — no conv_id on first, conv_id on second
    # ================================================================
    print(f"\n\n{'#'*60}")
    print("# TEST A: Minimal payload (Postman style)")
    print("# Turn 1: no conversation_id")
    print("# Turn 2: with conversation_id from response, no parent_message_id")
    print(f"{'#'*60}")

    r1 = send_minimal("My name is Brad.")
    conv_id = r1.get("conversationId")
    msg_id_1 = r1.get("messageId")
    print(f"\n  Got conversationId: {conv_id}")
    print(f"  Got messageId: {msg_id_1}")

    p1 = poll_reply(conv_id, msg_id_1)
    print(f"\n  REPLY 1: {p1['reply'][:200]}")
    dump_tree(p1["msg_map"], "after turn 1")

    # Turn 2: include conversation_id but NO parent_message_id
    r2 = send_minimal("What is my name?", conversation_id=conv_id)
    msg_id_2 = r2.get("messageId")

    p2 = poll_reply(conv_id, msg_id_2)
    print(f"\n  REPLY 2: {p2['reply'][:200]}")
    dump_tree(p2["msg_map"], "after turn 2")

    knows_a = "brad" in p2["reply"].lower()

    # ================================================================
    # TEST B: conv_id + parent = assistant message ID (no extra fields)
    # ================================================================
    print(f"\n\n{'#'*60}")
    print("# TEST B: conv_id + parent_message_id = assistant ID")
    print("# (minimal payload, no role/message_id/continue_generate)")
    print(f"{'#'*60}")

    r3 = send_minimal("My favorite animal is a dog.")
    conv_id_b = r3.get("conversationId")
    msg_id_3 = r3.get("messageId")

    p3 = poll_reply(conv_id_b, msg_id_3)
    print(f"\n  REPLY 3: {p3['reply'][:200]}")
    asst_id_3 = p3["assistant_id"]
    print(f"  Assistant ID: {asst_id_3}")

    # Turn 2 with explicit parent = assistant
    r4 = send_with_conv_and_parent(
        "What is my favorite animal?",
        conversation_id=conv_id_b,
        parent_message_id=asst_id_3,
    )
    msg_id_4 = r4.get("messageId")

    p4 = poll_reply(conv_id_b, msg_id_4)
    print(f"\n  REPLY 4: {p4['reply'][:200]}")
    dump_tree(p4["msg_map"], "after turn 2")

    knows_b = "dog" in p4["reply"].lower()

    # ================================================================
    # TEST C: conv_id only, no parent — does server auto-append?
    # ================================================================
    print(f"\n\n{'#'*60}")
    print("# TEST C: conv_id only, explicitly no parent_message_id")
    print("# Does the server auto-append to the last message?")
    print(f"{'#'*60}")

    r5 = send_minimal("The secret word is pineapple.")
    conv_id_c = r5.get("conversationId")
    msg_id_5 = r5.get("messageId")

    p5 = poll_reply(conv_id_c, msg_id_5)
    print(f"\n  REPLY 5: {p5['reply'][:200]}")

    # Turn 2: conv_id but no parent — does it auto-link?
    payload_c2 = {
        "conversation_id": conv_id_c,
        "message": {
            "content": [{"contentType": "text", "body": "What is the secret word?"}],
            "model": MODEL,
        }
    }
    print(f"\n{'='*60}")
    print(f"SENDING: What is the secret word?")
    print(f"Payload:\n{json.dumps(payload_c2, indent=2)}")
    resp_c2 = requests.post(f"{API_URL}/conversation", headers=HEADERS, json=payload_c2)
    print(f"POST status: {resp_c2.status_code}")
    resp_c2_json = resp_c2.json()
    print(f"POST response: {json.dumps(resp_c2_json, indent=2)}")
    msg_id_6 = resp_c2_json.get("messageId")

    p6 = poll_reply(conv_id_c, msg_id_6)
    print(f"\n  REPLY 6: {p6['reply'][:200]}")
    dump_tree(p6["msg_map"], "after turn 2")

    knows_c = "pineapple" in p6["reply"].lower()

    # ================================================================
    # FULL HISTORY CHECK — get the conversation after all turns
    # ================================================================
    print(f"\n\n{'#'*60}")
    print("# FULL HISTORY: Re-fetch conversation A after both turns")
    print(f"{'#'*60}")
    full = get_conversation(conv_id)
    dump_tree(full.get("messageMap", {}), f"full history for {conv_id}")

    # ================================================================
    # VERDICT
    # ================================================================
    print(f"\n\n{'='*60}")
    print("RESULTS:")
    print(f"  Test A (minimal, conv_id only):             {'MEMORY' if knows_a else 'NO MEMORY'}")
    print(f"  Test B (conv_id + assistant parent):        {'MEMORY' if knows_b else 'NO MEMORY'}")
    print(f"  Test C (conv_id, no parent, auto-append?):  {'MEMORY' if knows_c else 'NO MEMORY'}")
    print(f"{'='*60}")


if __name__ == "__main__":
    main()
