"""Host classification rules for routing GitHub traffic through a proxy.

The local relay uses these rules to send GitHub hosts through the upstream
SOCKS5 route because the local DNS resolver cannot be trusted for github.com.
"""

GITHUB_SUFFIXES = (
    ".github.com",
    ".githubusercontent.com",
    ".githubassets.com",
    ".github.io",
    ".github.dev",
    ".ghcr.io",
)


def is_github_host(host):
    """Return True when host is github.com or one of its known subdomains."""
    h = (host or "").strip().lower().strip(".")
    if not h:
        return False
    return any(h == suffix[1:] or h.endswith(suffix) for suffix in GITHUB_SUFFIXES)
