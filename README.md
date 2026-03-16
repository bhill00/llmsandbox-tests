# UCSB LLM Sandbox — Bot API Conversation Memory Tests

Test scripts investigating whether the UCSB LLM Sandbox Bot API supports server-side conversation memory.

## Usage

```bash
pip install requests
BEDROCK_API_URL=https://your-url/api BEDROCK_API_KEY=your-key python3 test_conversation_memory_v5.py
```

## Scripts

| Script | What it tests | Result |
|--------|--------------|--------|
| `test_conversation_memory.py` (v1) | Basic test: threads via `parent_message_id` = user message ID, snake_case fields | NO MEMORY |
| `test_conversation_memory_v2.py` | Compares two threading approaches: assistant msg ID vs user msg ID as `parent_message_id` | Both NO MEMORY |
| `test_conversation_memory_v3.py` | Minimal Postman-style payload (no parent, no role, no message_id) | False positive — polling bug returned stale reply from turn 1 |
| `test_conversation_memory_v4.py` | Same as v3 but with fixed polling (only checks children of our specific message, no lastMessageId fallback) | Not run — preempted by API docs discovery |
| `test_conversation_memory_v5.py` | Correct camelCase field names from official API docs (`conversationId` not `conversation_id`), no `parent_message_id` | NO MEMORY |

**v5 is the definitive test** — uses the exact payload structure from the official UCSB API reference.
