from src.github_route import is_github_host


def test_matches_github_hosts():
    hosts = [
        "github.com",
        "api.github.com",
        "gist.github.com",
        "raw.githubusercontent.com",
        "objects.githubusercontent.com",
        "github.githubassets.com",
        "example.github.io",
        "ghcr.io",
        "API.GitHub.com",
        "github.com.",
    ]
    for host in hosts:
        assert is_github_host(host), host


def test_rejects_unrelated_hosts():
    hosts = [
        "notgithub.com",
        "mygithub.com",
        "github.com.evil.example",
        "github.com.cn",
        "example.com",
        "",
        None,
    ]
    for host in hosts:
        assert not is_github_host(host), host
