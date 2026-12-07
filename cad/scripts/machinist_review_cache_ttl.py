"""Prompt-cache lifetimes for the machinist-review transports.

Deliberately NOT a review cache-key input: dodo's ``_MACHINIST_REVIEW_MODULES``
leaves it out, so changing a lifetime re-keys no review. A lifetime decides
only how long the provider keeps an already-identical prompt prefix and what a
cache write costs; "Prompt caching has no effect on output token generation"
(platform.claude.com/docs/en/build-with-claude/prompt-caching). The verdict
inputs (prompts, placement, model, effort, tools) stay in the hashed modules.

Only these two literal settings may live here; ``test_machinist_review_leaf``
pins the module to exactly them so it cannot grow into an unkeyed home for
anything a reviewer reads. Owner ruling 2026-12-06: 5 minutes everywhere.
"""

# OMP ``providers.cacheRetention`` for every breakpoint: "short" (5 min) or
# "long" (1 h). The OAuth default ("auto") is "long".
OMP_CACHE_RETENTION = "short"

# Claude Code TTLs for the SDK route: system prompt and tools, then messages.
CLAUDE_CODE_CACHE_TTL_ENV = {
    "CLAUDE_CODE_PROMPT_CACHE_TTL": "5m",
    "CLAUDE_CODE_MESSAGES_PROMPT_CACHE_TTL": "5m",
}
