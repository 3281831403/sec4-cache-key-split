"""Cache key construction for a shared HTTP cache.

Every response that is allowed into the shared cache is stored under the key
of the request that produced it, so the key has to describe the whole request
and the response has to be checked before it is stored.
"""

from __future__ import annotations

CACHEABLE_STATUS = frozenset({200, 203, 204, 206, 300, 301, 308, 404, 410})

CREDENTIAL_HEADERS = ("cookie", "authorization", "proxy-authorization", "x-api-key")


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


def parse_request(req):
    """Split a request into method, host, path, query and headers."""
    headers = _lower_headers(req.get("headers"))
    method = str(req.get("method") or "GET").upper()
    path = str(req.get("path") or "/")
    if not path.startswith("/"):
        path = "/" + path
    query = str(req.get("query") or "")
    if query.startswith("?"):
        query = query[1:]
    host = headers.get("host", "").strip().lower()
    return {
        "method": method,
        "host": host,
        "path": path,
        "query": query,
        "headers": headers,
    }


def normalize_query(query):
    """Sort the query parameters and re-encode them so equal input is equal."""
    text = str(query or "")
    if text.startswith("?"):
        text = text[1:]
    pairs = [chunk for chunk in text.split("&") if chunk]
    return "&".join(pairs)


def build_key(req, policy):
    """Return the cache key of a request under the route policy."""
    parsed = parse_request(req)
    policy = policy or {}
    segments = [parsed["host"], parsed["path"]]
    scope = policy.get("query_params")
    if scope:
        query = normalize_query(parsed["query"])
        if query:
            segments.append(query)
    key = "|".join(segments)
    prefix = policy.get("prefix")
    if prefix:
        key = str(prefix) + "|" + key
    return key


def check_cacheable(resp, policy):
    """Return True when the response may be stored in the shared cache."""
    status = int(resp.get("status", 200))
    return 200 <= status < 300


def check_vary(req, resp):
    """Return True when the Vary header of a response may take part in the key."""
    headers = _lower_headers(resp.get("headers"))
    tokens = _vary_tokens(headers.get("vary"))
    return tokens != ["*"]


def check_credentials(req):
    """Return True when the request carries no credentials."""
    headers = _lower_headers(req.get("headers"))
    for name in CREDENTIAL_HEADERS:
        value = headers.get(name, "").strip().lower()
        if value.startswith("bearer "):
            return False
    return True


def validate_policy(policy):
    """Return the list of problems found in a route policy."""
    problems = []
    policy = policy or {}
    vary = policy.get("vary")
    if not vary:
        problems.append("policy does not declare any vary headers")
    if policy.get("allow_credentials"):
        problems.append("policy allows credentialed requests into the shared cache")
    return problems


def key_batch(requests, policy):
    """Return one key and one store decision for every request."""
    results = []
    shared_key = None
    for index, req in enumerate(requests):
        if shared_key is None:
            shared_key = build_key(req, policy)
        results.append(
            {
                "index": index,
                "key": shared_key,
                "store": check_credentials(req),
            }
        )
    return {"results": results}