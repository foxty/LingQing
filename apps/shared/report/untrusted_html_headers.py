"""HTTP response headers for untrusted HTML served in sandboxed iframes."""

# CSP `sandbox` forces an opaque origin even when the parent iframe sets
# `allow-same-origin`, blocking access to the portal's localStorage/DOM.
REPORT_WORKSPACE_ASSET_RESPONSE_HEADERS: dict[str, str] = {
    "Cache-Control": "private, max-age=60",
    "Content-Security-Policy": "sandbox allow-scripts allow-forms allow-popups",
    "X-Content-Type-Options": "nosniff",
}
