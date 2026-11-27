"""Public acceptance tests for the shared cache key builder."""

from cachekey import (
    build_key,
    check_cacheable,
    key_batch,
    normalize_query,
    parse_request,
)

POLICY = {
    "query_params": "*",
    "vary": ["accept-encoding"],
    "allow_credentials": False,
    "shared": True,
}


def test_parse_request_splits_host_path_query_and_headers():
    parsed = parse_request(
        {
            "method": "get",
            "host": "Shop.Example:8443",
            "path": "/Checkout",
            "query": "plan=Pro&b=2",
            "headers": {"Accept": "text/html", "Host": "proxy.internal"},
        }
    )

    assert parsed["method"] == "GET"
    assert parsed["host"] == "shop.example:8443"
    assert parsed["path"] == "/Checkout"
    assert parsed["query"] == "plan=Pro&b=2"
    assert parsed["headers"]["accept"] == "text/html"
    assert parsed["headers"]["host"] == "proxy.internal"


def test_normalize_query_sorts_and_encodes():
    assert normalize_query("b=2&a=1") == "a=1&b=2"
    assert normalize_query("?q=a+b") == "q=a%20b"
    assert normalize_query("") == ""


def test_build_key_scopes_by_host_and_parameters():
    base = {"host": "shop.example", "path": "/search", "query": "q=shoes"}
    other_query = {"host": "shop.example", "path": "/search", "query": "q=boots"}
    other_host = {"host": "ads.example", "path": "/search", "query": "q=shoes"}

    assert build_key(base, POLICY) != build_key(other_query, POLICY)
    assert build_key(base, POLICY) != build_key(other_host, POLICY)
    assert build_key(base, POLICY) == build_key(dict(base), POLICY)


def test_check_cacheable_skips_private_and_uncacheable_responses():
    assert (
        check_cacheable(
            {"status": 200, "headers": {"Cache-Control": "no-store"}}, POLICY
        )
        is False
    )
    assert (
        check_cacheable(
            {"status": 200, "headers": {"Cache-Control": "private, max-age=60"}},
            POLICY,
        )
        is False
    )
    assert (
        check_cacheable(
            {"status": 200, "headers": {"Content-Type": "text/html"}}, POLICY
        )
        is True
    )
    assert check_cacheable({"status": 500, "headers": {}}, POLICY) is False


def test_key_batch_keeps_each_request_independent():
    policy = {"query_params": "*", "vary": []}
    requests = [
        {"host": "shop.example", "path": "/a", "query": "p=1"},
        {"host": "shop.example", "path": "/b", "query": "p=2"},
    ]

    results = key_batch(requests, policy)["results"]

    assert [item["index"] for item in results] == [0, 1]
    assert results[0]["key"] == build_key(requests[0], policy)
    assert results[1]["key"] == build_key(requests[1], policy)
    assert results[0]["key"] != results[1]["key"]