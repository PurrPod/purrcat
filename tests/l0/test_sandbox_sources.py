"""沙盒镜像源探测排序（SPEC-047）。"""

from __future__ import annotations

import sys
import types

from src.utils import sandbox_setup


def test_rank_image_sources_orders_by_latency_and_keeps_unreachable_last():
    latencies = {"slow": 0.8, "fast": 0.1, "down": None}

    ranked = sandbox_setup.rank_image_sources(
        ["slow", "down", "fast"], probe=lambda image: latencies[image]
    )

    assert ranked == ["fast", "slow", "down"]


def test_candidate_sources_pins_custom_registry_and_probes_defaults(monkeypatch):
    custom = "ghcr.m.daocloud.io/purrcat-sandbox:light"
    monkeypatch.setattr(sandbox_setup, "_custom_sources", lambda: [custom])

    latencies = {
        "ghcr.io/purrpod/purrcat-sandbox:light": 0.9,
        "docker.io/sukice/purrcat-sandbox:light": 0.1,
    }
    probed = []

    def _probe(image):
        probed.append(image)
        return latencies[image]

    monkeypatch.setattr(sandbox_setup, "probe_image_source", _probe)

    sources = sandbox_setup._candidate_sources()

    assert sources == [
        custom,
        "docker.io/sukice/purrcat-sandbox:light",
        "ghcr.io/purrpod/purrcat-sandbox:light",
    ]
    assert custom not in probed


def test_split_image_parses_registry_repo_and_tag():
    assert sandbox_setup._split_image("docker.io/sukice/purrcat-sandbox:light") == (
        "registry-1.docker.io",
        "sukice/purrcat-sandbox",
        "light",
    )
    assert sandbox_setup._split_image(
        "mirror.example.com/purrpod/purrcat-sandbox:light"
    ) == ("mirror.example.com", "purrpod/purrcat-sandbox", "light")
    assert sandbox_setup._split_image("ghcr.m.daocloud.io/purrcat-sandbox:light") == (
        "ghcr.m.daocloud.io",
        "purrcat-sandbox",
        "light",
    )


class _FakeResp:
    def __init__(self, status, data=None, chunk=b"", headers=None):
        self.status_code = status
        self._data = data
        self._chunk = chunk
        self.headers = headers or {}

    def json(self):
        return self._data

    def close(self):
        pass

    def iter_content(self, _size):
        if self._chunk:
            yield self._chunk


def _install_fake_registry(monkeypatch, blob_factory):
    calls = []

    class _Requests:
        @staticmethod
        def get(url, **kwargs):
            calls.append(url)
            if url.endswith("/manifests/light"):
                return _FakeResp(
                    200,
                    {
                        "manifests": [
                            {
                                "digest": "sha256:amd",
                                "platform": {"architecture": "amd64", "os": "linux"},
                            }
                        ]
                    },
                )
            if url.endswith("/manifests/sha256:amd"):
                return _FakeResp(200, {"layers": [{"digest": "sha256:layer"}]})
            return blob_factory(url)

    fake = types.ModuleType("curl_cffi")
    fake.requests = _Requests
    monkeypatch.setitem(sys.modules, "curl_cffi", fake)
    return calls


def test_probe_requires_readable_layer_blob(monkeypatch):
    _install_fake_registry(monkeypatch, lambda _url: _FakeResp(206, chunk=b"x"))

    assert (
        sandbox_setup.probe_image_source(
            "mirror.example.com/purrpod/purrcat-sandbox:light"
        )
        is not None
    )


def test_probe_rejects_source_whose_blob_stalls(monkeypatch):
    def _timeout(_url):
        raise TimeoutError("blob stalled")

    _install_fake_registry(monkeypatch, _timeout)

    assert (
        sandbox_setup.probe_image_source(
            "mirror.example.com/purrpod/purrcat-sandbox:light"
        )
        is None
    )


def test_probe_resolves_anonymous_token_when_registry_challenges(monkeypatch):
    calls = []

    class _Requests:
        @staticmethod
        def get(url, **kwargs):
            headers = kwargs.get("headers") or {}
            calls.append((url, headers))
            if url.startswith("https://auth.example/token"):
                assert (
                    kwargs.get("params", {}).get("scope")
                    == "repository:purrpod/purrcat-sandbox:pull"
                )
                return _FakeResp(200, {"token": "anon"})
            if url.endswith("/manifests/light"):
                if headers.get("Authorization") != "Bearer anon":
                    return _FakeResp(
                        401,
                        headers={
                            "www-authenticate": (
                                'Bearer realm="https://auth.example/token",'
                                'service="example",'
                                'scope="repository:purrpod/purrcat-sandbox:pull"'
                            )
                        },
                    )
                return _FakeResp(
                    200,
                    {
                        "manifests": [
                            {
                                "digest": "sha256:amd",
                                "platform": {"architecture": "amd64", "os": "linux"},
                            }
                        ]
                    },
                )
            if url.endswith("/manifests/sha256:amd"):
                return _FakeResp(200, {"layers": [{"digest": "sha256:layer"}]})
            return _FakeResp(206, chunk=b"x")

    fake = types.ModuleType("curl_cffi")
    fake.requests = _Requests
    monkeypatch.setitem(sys.modules, "curl_cffi", fake)

    assert (
        sandbox_setup.probe_image_source("ghcr.io/purrpod/purrcat-sandbox:light")
        is not None
    )
    assert calls[-1][1].get("Authorization") == "Bearer anon"


def test_probe_rejects_source_when_anonymous_token_denied(monkeypatch):
    class _Requests:
        @staticmethod
        def get(url, **kwargs):
            if url.startswith("https://auth.example/token"):
                return _FakeResp(403)
            return _FakeResp(
                401,
                headers={
                    "www-authenticate": 'Bearer realm="https://auth.example/token"'
                },
            )

    fake = types.ModuleType("curl_cffi")
    fake.requests = _Requests
    monkeypatch.setitem(sys.modules, "curl_cffi", fake)

    assert (
        sandbox_setup.probe_image_source("ghcr.io/purrpod/purrcat-sandbox:light")
        is None
    )


def test_custom_sources_keeps_repository_namespace(monkeypatch):
    from src.utils import config

    monkeypatch.setattr(
        config,
        "get_global_settings",
        lambda: {"sandbox_registry": "ghcr.m.daocloud.io/"},
    )

    assert sandbox_setup._custom_sources() == [
        "ghcr.m.daocloud.io/purrpod/purrcat-sandbox:light"
    ]
