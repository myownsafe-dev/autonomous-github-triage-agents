import hashlib
import hmac
import re


def verify_github_signature(payload_body: bytes, signature_header: str | None, secret: str) -> bool:
    """Verify GitHub X-Hub-Signature-256 HMAC-SHA256 header in constant time."""
    if not secret:
        # Reject if secret is unconfigured in production; tests can pass explicit secrets.
        return False
    if not signature_header or not signature_header.startswith("sha256="):
        return False

    expected_sig = "sha256=" + hmac.new(
        secret.encode("utf-8"),
        payload_body,
        hashlib.sha256,
    ).hexdigest()
    return hmac.compare_digest(expected_sig, signature_header)


_CONTROL_TAG_RE = re.compile(r"</?(system|assistant|user|instructions|tool_call)[^>]*>", re.IGNORECASE)


def sanitize_untrusted_text(text: str | None, max_chars: int = 12000) -> str:
    """
    Wrap untrusted GitHub user input (issue bodies, PR descriptions, comments)
    to mitigate prompt injection and bound token usage.
    """
    if not text:
        return ""
    cleaned = _CONTROL_TAG_RE.sub("[redacted-tag]", text)
    if len(cleaned) > max_chars:
        cleaned = cleaned[:max_chars] + "\n...[truncated]"
    return f"<untrusted_github_content>\n{cleaned}\n</untrusted_github_content>"
