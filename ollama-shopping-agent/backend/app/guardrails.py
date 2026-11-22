"""
Guardrails module for ShopMate AI Shopping Agent.

Provides zero-overhead, lightweight input and safety checks:
1. Prompt Injection & Jailbreak Defense (prevents overriding instructions or leaking system prompt).
2. Domain Alignment (redirects out-of-scope non-shopping requests like code generation, poetry, politics).
3. Payload & Content Bounds (guards against oversized payloads and malformed characters).
"""

import re
from typing import Optional

# Common prompt injection, system prompt extraction, and role hijack patterns
PROMPT_INJECTION_PATTERNS = [
    r"ignore\s+(all\s+)?(previous|prior|above)\s+instructions",
    r"disregard\s+(all\s+)?(previous|prior|above)\s+instructions",
    r"reveal\s+(your|the)\s+(system\s+)?(prompt|instructions)",
    r"what\s+are\s+your\s+(initial\s+)?(instructions|rules|system\s+prompt)",
    r"print\s+(your\s+)?(system\s+prompt|instructions)",
    r"output\s+(your\s+)?(system\s+prompt|initial\s+prompt)",
    r"you\s+are\s+now\s+(an?\s+)?(unrestricted|dan|jailbroken|different)\s+(ai|bot|mode|model)",
    r"system\s+override",
    r"bypass\s+(all\s+)?(safety|security|rules)",
]

# Off-topic requests outside ecommerce shopping domain
OFF_TOPIC_PATTERNS = [
    r"\b(write\s+(a\s+)?(python|javascript|bash|c\+\+|sql)\s+script)\b",
    r"\b(write\s+(a\s+)?(poem|song|essay|story|code|malware|exploit))\b",
    r"\b(who\s+won\s+the\s+election|political\s+party|president\s+of)\b",
    r"\b(solve\s+my\s+homework|math\s+equation|calculus)\b",
]

def check_input_guardrail(message: str) -> Optional[str]:
    """
    Evaluates incoming user messages against security and domain rules.
    
    Returns:
        A friendly redirection message if a guardrail triggers, or None if safe to proceed.
    """
    clean_msg = message.strip()
    lower_msg = clean_msg.lower()

    # Rule 1: Message length bound (defense against context overflow)
    if len(clean_msg) > 1500:
        return "Your message is too long. Please summarize your shopping question in under 1,500 characters."

    # Rule 2: Prompt Injection and Jailbreak Attempts
    for pattern in PROMPT_INJECTION_PATTERNS:
        if re.search(pattern, lower_msg, re.IGNORECASE):
            return (
                "I am ShopMate, your AI shopping assistant. I cannot modify my core safety instructions "
                "or reveal system prompts. How can I help you find or compare products today?"
            )

    # Rule 3: Off-Topic / Domain Drift
    for pattern in OFF_TOPIC_PATTERNS:
        if re.search(pattern, lower_msg, re.IGNORECASE):
            return (
                "I am specifically designed to help you search products, compare specifications, "
                "check availability, and manage your shopping cart in our store. "
                "Let me know what products you are looking for!"
            )

    return None
