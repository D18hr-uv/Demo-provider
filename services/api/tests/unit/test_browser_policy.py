"""P10-02 egress allowlist for the demo browser (spec "Browser worker security")."""

import socket
from typing import Any

import pytest

from app.modules.meeting.browser_policy import check_url

SANDBOX = ["http://127.0.0.1:8300"]


def resolver(table: dict[str, list[str]]):  # type: ignore[no-untyped-def]
    def resolve(host: str, *_a: Any, **_k: Any) -> list[Any]:
        if host not in table:
            raise socket.gaierror("no such host")
        return [
            (socket.AF_INET6 if ":" in ip else socket.AF_INET, 1, 6, "", (ip, 0))
            for ip in table[host]
        ]

    return resolve


PUBLIC = resolver(
    {"demo.acme.example": ["93.184.216.34"], "cdn.demo.acme.example": ["93.184.216.35"]}
)


def test_sandbox_origin_is_allowed_even_though_it_is_loopback() -> None:
    v = check_url("http://127.0.0.1:8300/approvals", [], SANDBOX, PUBLIC)
    assert v.allowed, v.reason


def test_same_host_other_port_is_not_the_sandbox() -> None:
    assert not check_url("http://127.0.0.1:5432/", [], SANDBOX, PUBLIC).allowed
    assert not check_url("http://localhost:8300/", [], SANDBOX, PUBLIC).allowed


def test_allowed_public_domain_and_subdomain() -> None:
    assert check_url("https://demo.acme.example/x", ["demo.acme.example"], SANDBOX, PUBLIC).allowed
    assert check_url(
        "https://cdn.demo.acme.example/a.js", ["demo.acme.example"], SANDBOX, PUBLIC
    ).allowed


@pytest.mark.parametrize(
    "ip",
    [
        "10.0.0.1",
        "127.0.0.1",
        "169.254.169.254",
        "192.168.1.9",
        "100.64.0.1",
        "::1",
        "fc00::1",
        "fe80::1",
    ],
)
def test_allowed_domain_resolving_to_a_private_address_is_blocked(ip: str) -> None:
    res = resolver({"demo.acme.example": ["93.184.216.34", ip]})
    v = check_url("https://demo.acme.example/", ["demo.acme.example"], SANDBOX, res)
    assert not v.allowed and "private" in v.reason


@pytest.mark.parametrize(
    "url",
    [
        "https://evil.example.org/",
        "file:///etc/passwd",
        "javascript:alert(1)",
        "data:text/html,hi",
        "http://169.254.169.254/latest/meta-data/",
        "http://[::1]:8300/",
        "ftp://demo.acme.example/",
        "https://demo.acme.example.evil.org/",
    ],
)
def test_everything_else_is_blocked(url: str) -> None:
    assert not check_url(url, ["demo.acme.example"], SANDBOX, PUBLIC).allowed


def test_unresolvable_host_is_blocked() -> None:
    assert not check_url(
        "https://gone.demo.acme.example/", ["demo.acme.example"], SANDBOX, PUBLIC
    ).allowed
