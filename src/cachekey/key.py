"""Cache key construction for a shared HTTP cache.

Every response that is allowed into the shared cache is stored under the key
of the request that produced it, so the key has to describe the whole request
and the response has to be checked before it is stored.
"""

from __future__ import annotations

import re
from urllib.parse import quote, unquote_plus

CACHEABLE_STATUS = frozenset({200, 203, 204, 206, 300, 301, 308, 404, 410})

CREDENTIAL_HEADERS = ("cookie", "authorization", "proxy-authorization", "x-api-key")

# RFC 9110 tchar: the only legal characters of an HTTP field name.
_FIELD_NAME_RE = re.compile(r"^[!#$%&'*+.^_`|~0-9A-Za-z-]+$")


def _lower_headers(headers):
    """Return a copy of the headers with lower-case names and string values."""
    lowered = {}
    for name, value in (headers or {}).items():
        lowered[str(name).lower()] = "" if value is None else str(value)
    return lowered


def _vary_tokens(raw):
    """Split a Vary header into lower-case field names."""
    return [
        token.strip().lower()
        for token in str(raw or "").split(",")
        if token.strip()
    ]


def _encode(text):
    """Re-encode text with the RFC 3986 unreserved set and upper-case hex."""
    return quote(str(text), safe="")


def _decode_pair(chunk):
    """Split one form-encoded pair on the first '=' and form-decode both sides."""
    if "=" in chunk:
        name, value = chunk.split("=", 1)
    else:
        name, value = chunk, ""
    return unquote_plus(name), unquote_plus(value)


def parse_request(req):
    """Split a request into method, host, path, query and headers."""
    req = req or {}
    headers = _lower_headers(req.get("headers"))
    method = str(req.get("method") or "GET").upper()
    path = str(req.get("path") or "/")
    if not path.startswith("/"):
        path = "/" + path
    query = str(req.get("query") or "")
    if query.startswith("?"):
        query = query[1:]
    # A top-level host wins over the Host header; both are normalized the same.
    host = str(req.get("host") or headers.get("host", "")).strip().lower()
    return {
        "method": method,
        "host": host,
        "path": path,
        "query": query,
        "headers": headers,
    }


def normalize_query(query, allow=None):
    """Canonicalize a query string.

    Pairs are form-decode, re-encoded with the RFC 3986 unreserved character
    set, and sorted by name and then by value. When ``allow`` is given, only
    parameters whose decoded name is in it participate.
    """
    text = str(query or "")
    if text.startswith("?"):
        text = text[1:]
    allowed = None if allow is None else set(allow)
    pairs = []
    for chunk in text.split("&"):
        if not chunk:
            continue
        name, value = _decode_pair(chunk)
        if allowed is not None and name not in allowed:
            continue
        pairs.append((name, value))
    pairs.sort()
    return "&".join(f"{_encode(name)}={_encode(value)}" for name, value in pairs)


def build_key(req, policy):
    """Return the cache key of a request under the route policy."""
    parsed = parse_request(req)
    policy = policy or {}
    segments = [parsed["host"], parsed["path"]]

    scope = policy.get("query_params")
    if scope is None or scope == "*":
        # A missing declaration means every parameter participates.
        allow = None
    elif isinstance(scope, str):
        # An unknown string scope opts out of query participation rather than
        # silently treating every parameter as safe.
        allow = ()
    else:
        allow = tuple(scope)
    query = normalize_query(parsed["query"], allow)
    if query:
        segments.append(query)

    # Vary-selected request headers take part in the key, sorted by name.
    # The ':' marker cannot appear in a normalized query segment, so a header
    # segment can never collide with a query segment regardless of content.
    header_pairs = []
    for raw_name in policy.get("vary") or []:
        name = str(raw_name).strip().lower()
        if not name:
            continue
        value = parsed["headers"].get(name)
        if value is not None:
            header_pairs.append((name, value))
    header_pairs.sort(key=lambda item: item[0])
    for name, value in header_pairs:
        segments.append(f"{_encode(name)}:{_encode(value)}")

    key = "|".join(segments)
    prefix = policy.get("prefix")
    if prefix:
        key = str(prefix) + "|" + key
    return key


def _cache_control_directives(headers):
    """Return the lower-case directive names of a Cache-Control header."""
    directives = set()
    for part in headers.get("cache-control", "").split(","):
        directive = part.split("=", 1)[0].strip().lower()
        if directive:
            directives.add(directive)
    return directives


def check_cacheable(resp, policy=None):
    """Return True when the response may be stored in the shared cache."""
    resp = resp or {}
    status = int(resp.get("status", 200))
    if status not in CACHEABLE_STATUS:
        return False
    headers = _lower_headers(resp.get("headers"))
    directives = _cache_control_directives(headers)
    if "no-store" in directives or "private" in directives:
        return False
    if headers.get("set-cookie", "").strip():
        return False
    if "*" in _vary_tokens(headers.get("vary")):
        return False
    return True


def check_vary(req, resp=None):
    """Return True when the Vary header is empty or uses legal field names."""
    resp = req if resp is None else resp
    headers = _lower_headers((resp or {}).get("headers"))
    for token in _vary_tokens(headers.get("vary")):
        if token == "*" or not _FIELD_NAME_RE.match(token):
            return False
    return True


def check_credentials(req):
    """Return True when the request carries no credentials."""
    headers = _lower_headers(req.get("headers"))
    for name in CREDENTIAL_HEADERS:
        if headers.get(name, "").strip():
            return False
    return True


def validate_policy(policy):
    """Return the list of problems found in a route policy."""
    problems = []
    policy = policy or {}
    if not policy.get("query_params"):
        problems.append("policy does not declare any query parameters")
    if not policy.get("vary"):
        problems.append("policy does not declare any vary headers")
    if policy.get("allow_credentials"):
        problems.append("policy allows credentialed requests into the shared cache")
    return problems


def key_batch(requests, policy):
    """Return one key and one store decision for every request."""
    results = []
    for index, req in enumerate(requests):
        results.append(
            {
                "index": index,
                "key": build_key(req, policy),
                "store": check_credentials(req),
            }
        )
    return {"results": results}
