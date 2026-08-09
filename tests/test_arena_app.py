import http.client
import json
import socket
import urllib.error
import urllib.request

import arena_app


def _free_port():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def _sample(sample_id=1, model="Model A"):
    return {
        "id": sample_id,
        "prompt": "Explain atomic writes",
        "model": model,
        "response": "Write a temporary file, flush it, then replace the target atomically.",
        "tags": ["storage"],
    }


def test_parse_lmarena_stream_handles_both_sides():
    body = 'a0:"hello "\nb0:"world"\na0:"there"\n'
    assert arena_app.parse_lmarena_stream(body) == ("hello there", "world")


def test_load_dataset_rejects_invalid_shape_without_losing_state(tmp_path):
    api = arena_app.ArenaDetectorApi()
    api.current_dir = "previous"
    api.dataset = [_sample()]
    (tmp_path / "arena_dataset.json").write_text('{"not": "a list"}', encoding="utf-8")

    result = api.load_dataset(str(tmp_path))

    assert result["success"] is False
    assert "JSON 数组" in result["error"]
    assert api.current_dir == "previous"
    assert api.dataset == [_sample()]


def test_load_dataset_normalizes_duplicate_ids_and_tags(tmp_path):
    records = [
        _sample(10),
        {
            **_sample(10, "Model B"),
            "response": "A second valid response that should receive a unique id.",
            "tags": "one, two",
        },
    ]
    (tmp_path / "arena_dataset.json").write_text(
        json.dumps(records, ensure_ascii=False), encoding="utf-8"
    )
    api = arena_app.ArenaDetectorApi()

    result = api.load_dataset(str(tmp_path))

    assert result["success"] is True
    assert len({item["id"] for item in result["data"]}) == 2
    assert result["data"][1]["tags"] == ["one", "two"]


def test_save_failure_does_not_mutate_in_memory_dataset(tmp_path, monkeypatch):
    api = arena_app.ArenaDetectorApi()
    api.current_dir = str(tmp_path).replace("\\", "/")
    api.dataset = [_sample()]

    def fail_write(*_args, **_kwargs):
        raise OSError("disk full")

    monkeypatch.setattr(api, "_write_dataset_locked", fail_write)
    result = api.save_sample(str(tmp_path), _sample(2, "Model B"))

    assert result["success"] is False
    assert api.dataset == [_sample()]


def test_predict_models_sanitizes_untrusted_settings():
    api = arena_app.ArenaDetectorApi()
    api.dataset = [_sample()]

    result = api.predict_models(
        "Explain atomic writes",
        _sample()["response"],
        "A different response",
        {
            "prompt_similarity_weight": "not-a-number",
            "response_similarity_weight": float("nan"),
            "fingerprint_weight": 999,
            "similarity_threshold": -5,
            "fingerprints": ["invalid"],
        },
    )

    assert result["success"] is True
    assert sum(item["probability"] for item in result["predictions_a"]) == 100
    assert sum(item["probability"] for item in result["predictions_b"]) == 100


def test_global_model_exclusions_remove_samples_evidence_and_candidates(tmp_path, monkeypatch):
    monkeypatch.setattr(arena_app, "GLOBAL_CONFIG_PATH", str(tmp_path / "global_config.json"))
    excluded_response = "I am Gemini 3.5 Flash. " * 8
    allowed_response = "Atomic writes replace a completed temporary file. " * 8
    api = arena_app.ArenaDetectorApi()
    api.dataset = [
        {
            **_sample(1, "Gemini-3.5-Flash"),
            "response": excluded_response,
            "model_id": "gemini3.5flash",
        },
        {**_sample(2, "Model A"), "response": allowed_response},
    ]

    saved = api.save_app_config({"excluded_models": "gemini3.5flash"})
    assert saved["success"] is True
    assert saved["config"]["excluded_models"] == ["gemini3.5flash"]

    result = api.predict_models(_sample()["prompt"], excluded_response, allowed_response)

    assert result["success"] is True
    assert all(
        "gemini" not in item["model"].lower()
        for item in result["predictions_a"] + result["predictions_b"]
    )
    assert "gemini" not in " ".join(result["evidence_a"] + result["evidence_b"]).lower()


def test_embedded_ui_keeps_javascript_newline_escapes():
    assert "excluded_models.join('\\n')" in arena_app.HTML_CONTENT
    assert "split(/[，,\\n\\r]+/)" in arena_app.HTML_CONTENT


def test_http_api_validates_requests_and_clears_port(tmp_path, monkeypatch):
    monkeypatch.setattr(arena_app, "GLOBAL_CONFIG_PATH", str(tmp_path / "global_config.json"))
    monkeypatch.setattr(arena_app, "MONITOR_LOG_PATH", str(tmp_path / "monitor.log"))
    api = arena_app.ArenaDetectorApi()
    api.dataset = [_sample()]
    port = _free_port()

    started = arena_app.start_http_api_server(api, port)
    assert started["success"] is True
    base_url = f"http://127.0.0.1:{started['port']}"

    try:
        invalid_request = urllib.request.Request(
            base_url + "/api/judge",
            data=b"[]",
            headers={"Content-Type": "application/json"},
        )
        try:
            urllib.request.urlopen(invalid_request, timeout=3)
            raise AssertionError("non-object JSON should be rejected")
        except urllib.error.HTTPError as error:
            assert error.code == 400

        blocked_request = urllib.request.Request(
            base_url + "/api/judge",
            data=b"{}",
            headers={"Content-Type": "application/json", "Origin": "https://example.com"},
        )
        try:
            urllib.request.urlopen(blocked_request, timeout=3)
            raise AssertionError("non-local browser origin should be rejected")
        except urllib.error.HTTPError as error:
            assert error.code == 403

        payload = json.dumps(
            {
                "prompt": _sample()["prompt"],
                "response": _sample()["response"],
                "settings": {"similarity_threshold": "invalid"},
            }
        ).encode("utf-8")
        valid_request = urllib.request.Request(
            base_url + "/api/judge",
            data=payload,
            headers={"Content-Type": "application/json"},
        )
        with urllib.request.urlopen(valid_request, timeout=3) as response:
            result = json.loads(response.read().decode("utf-8"))
        assert result["success"] is True
        assert result["best_model"] == "Model A"

        connection = http.client.HTTPConnection("127.0.0.1", started["port"], timeout=3)
        connection.request(
            "POST",
            "/api/judge",
            body=b"{}",
            headers={
                "Content-Type": "application/json",
                "Content-Length": str(arena_app.MAX_HTTP_REQUEST_BYTES + 1),
            },
        )
        assert connection.getresponse().status == 413
        connection.close()
    finally:
        arena_app.stop_http_api_server()

    assert api.http_api_port is None


def test_http_api_falls_back_when_preferred_port_is_occupied(tmp_path, monkeypatch):
    monkeypatch.setattr(arena_app, "GLOBAL_CONFIG_PATH", str(tmp_path / "global_config.json"))
    monkeypatch.setattr(arena_app, "MONITOR_LOG_PATH", str(tmp_path / "monitor.log"))
    api = arena_app.ArenaDetectorApi()

    with socket.socket() as blocker:
        blocker.bind(("127.0.0.1", 0))
        blocker.listen(1)
        occupied_port = blocker.getsockname()[1]
        started = arena_app.start_http_api_server(api, occupied_port)

        try:
            assert started["success"] is True
            assert started["port"] != occupied_port
        finally:
            arena_app.stop_http_api_server()
