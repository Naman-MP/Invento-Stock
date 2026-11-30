import os
from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4

import httpx
import pytest

TEST_DB = Path(__file__).parent / "test.db"
os.environ["DATABASE_URL"] = f"sqlite:///{TEST_DB}"
os.environ["GEMINI_API_KEY"] = ""

from fastapi.testclient import TestClient
from app.main import app
from app.database import Base, SessionLocal, engine
from app import models  # noqa: F401 - register model metadata
from app.seed import seed_database
from app.models import InventoryRequest

Base.metadata.create_all(engine)
with SessionLocal() as session:
    seed_database(session)


def test_inventory_flow_and_idempotency():
    with TestClient(app) as client:
        headers = {}
        products = client.get("/api/v1/products", headers=headers)
        assert products.status_code == 200
        assert len(products.json()) == 20

        interpreted = client.post("/api/v1/interpret", headers=headers, json={
            "transcript": "Five Maggi packets were sold, and we received 50 kg of sugar and 100 kg of rice.",
            "mode": "update",
        })
        assert interpreted.status_code == 200
        assert interpreted.json() == {"kind": "confirmation", "operations": [
            {"productId": "maggi70", "action": "decrease", "quantity": 5.0},
            {"productId": "sugar", "action": "increase", "quantity": 50.0},
            {"productId": "rice", "action": "increase", "quantity": 100.0},
        ]}

        payload = {
            "request_id": "2eb53f50-40a0-438a-9336-edf791ff7604",
            "operations": [
                {"product_id": "maggi70", "action": "decrease", "quantity": 5},
                {"product_id": "sugar", "action": "increase", "quantity": 50},
                {"product_id": "rice", "action": "increase", "quantity": 100},
            ],
        }
        first = client.post("/api/v1/inventory/confirm", json=payload, headers=headers)
        assert first.status_code == 200
        assert first.json()["status"] == "committed"
        second = client.post("/api/v1/inventory/confirm", json=payload, headers=headers)
        assert second.status_code == 200
        assert second.json()["status"] == "already_committed"

        stock = {p["id"]: p for p in client.get("/api/v1/products", headers=headers).json()}
        assert [float(stock[p]["quantity"]) for p in ("maggi70", "sugar", "rice")] == [25, 75, 140]
        answer = client.post("/api/v1/interpret", headers=headers, json={"transcript": "How much sugar is left?", "mode": "question"})
        assert "75 kg" in answer.json()["message"]

        too_many = client.post("/api/v1/inventory/confirm", headers=headers, json={
            "request_id": "3e994bb8-8c83-4cd4-aae8-bba12ae8d937",
            "operations": [{"product_id": "maggi70", "action": "decrease", "quantity": 30}],
        })
        assert too_many.status_code == 409
        assert "25" in str(too_many.json()["detail"])

        mixed = client.post("/api/v1/interpret", headers=headers, json={"transcript": "Maggi ke 2 packet bik gaye", "mode": "update"})
        assert mixed.json()["operations"] == [{"productId": "maggi70", "action": "decrease", "quantity": 2.0}]
        mixed_commit = client.post("/api/v1/inventory/confirm", headers=headers, json={
            "request_id": "09376f15-ce48-4682-8825-41f0e31d3278",
            "operations": [{"product_id": "maggi70", "action": "decrease", "quantity": 2}],
        })
        assert mixed_commit.status_code == 200
        assert float(next(p["quantity"] for p in client.get("/api/v1/products", headers=headers).json() if p["id"] == "maggi70")) == 23
        future = client.post("/api/v1/interpret", headers=headers, json={"transcript": "50 kg of rice will arrive tomorrow", "mode": "update"})
        assert future.json()["kind"] == "clarification"

        conflict = client.post("/api/v1/inventory/confirm", json={**payload, "operations": [{"product_id": "sugar", "action": "increase", "quantity": 1}]}, headers=headers)
        assert conflict.status_code == 409


def test_insufficient_stock_rolls_back():
    with TestClient(app) as client:
        headers = {}
        response = client.post("/api/v1/inventory/confirm", headers=headers, json={
            "request_id": "bb178069-3aec-42da-8b3b-e6f806db826a",
            "operations": [{"product_id": "maggi70", "action": "decrease", "quantity": 999}],
        })
        assert response.status_code == 409


def test_tts_requires_server_side_key():
    with TestClient(app) as client:
        headers = {}
        response = client.post("/api/v1/tts", headers=headers, json={"text": "Inventory updated."})
        assert response.status_code == 503


def test_request_id_rejects_a_different_product_and_persists_once():
    request_id = str(uuid4())
    with TestClient(app) as client:
        headers = {}
        original = {row["id"]: float(row["quantity"]) for row in client.get("/api/v1/products", headers=headers).json()}
        payload = {"request_id": request_id, "operations": [
            {"product_id": "sugar", "action": "increase", "quantity": 2},
        ]}
        first = client.post("/api/v1/inventory/confirm", headers=headers, json=payload)
        retry = client.post("/api/v1/inventory/confirm", headers=headers, json=payload)
        changed = client.post("/api/v1/inventory/confirm", headers=headers, json={
            "request_id": request_id,
            "operations": [{"product_id": "rice", "action": "increase", "quantity": 2}],
        })
        assert first.status_code == 200 and first.json()["status"] == "committed"
        assert retry.status_code == 200 and retry.json()["status"] == "already_committed"
        assert changed.status_code == 409
        current = {row["id"]: float(row["quantity"]) for row in client.get("/api/v1/products", headers=headers).json()}
        assert current["sugar"] == original["sugar"] + 2
        assert current["rice"] == original["rice"]
    with SessionLocal() as session:
        assert session.get(InventoryRequest, request_id) is not None


def test_invalid_llm_quantity_never_becomes_an_operation(monkeypatch):
    async def invalid_result(*_args):
        return {"items": [{"term": "sugar", "action": "increase", "quantity": "NaN"}]}

    monkeypatch.setattr("app.interpret.extract_with_llm", invalid_result)
    with TestClient(app) as client:
        headers = {}
        response = client.post("/api/v1/interpret", headers=headers, json={
            "transcript": "something unclear", "mode": "update",
        })
        assert response.status_code == 200
        assert response.json()["kind"] == "clarification"


def test_valid_llm_intent_is_reviewed_without_writing_stock(monkeypatch):
    async def extracted_result(*_args):
        return {"items": [{"term": "sugar", "action": "decrease", "quantity": "1.250", "unit": "kg"}]}

    monkeypatch.setattr("app.interpret.extract_with_llm", extracted_result)
    with TestClient(app) as client:
        headers = {}
        before = next(row["quantity"] for row in client.get("/api/v1/products", headers=headers).json() if row["id"] == "sugar")
        response = client.post("/api/v1/interpret", headers=headers, json={
            "transcript": "Kannada-English stock instruction", "mode": "update",
        })
        assert response.status_code == 200
        assert response.json() == {"kind": "confirmation", "operations": [
            {"productId": "sugar", "action": "decrease", "quantity": 1.25},
        ]}
        after = next(row["quantity"] for row in client.get("/api/v1/products", headers=headers).json() if row["id"] == "sugar")
        assert after == before


def test_tts_wraps_pcm_audio_for_browser(monkeypatch):
    from app import tts

    audio_part = SimpleNamespace(inline_data=SimpleNamespace(data=b"\x00\x00\x01\x00", mime_type="audio/L16;rate=24000"))
    response = SimpleNamespace(parts=[audio_part])
    fake_client = SimpleNamespace(models=SimpleNamespace(generate_content=lambda **_kwargs: response))
    monkeypatch.setattr(tts, "get_settings", lambda: SimpleNamespace(
        gemini_api_key="test-key", gemini_tts_model="gemini-2.5-flash-preview-tts", gemini_tts_voice="Kore",
    ))
    monkeypatch.setattr(tts.genai, "Client", lambda **_kwargs: fake_client)
    with TestClient(app) as client:
        headers = {}
        result = client.post("/api/v1/tts", headers=headers, json={"text": "Stock updated."})
        assert result.status_code == 200
        assert result.headers["content-type"] == "audio/wav"
        assert result.content[:4] == b"RIFF"


def teardown_module():
    TEST_DB.unlink(missing_ok=True)


@pytest.mark.parametrize(("words", "expected"), [
    ("We received twenty five kilos of sugar.", [("sugar", "increase", 25)]),
    ("Sold seven packets of Maggi Masala 140g.", [("maggi140", "decrease", 7)]),
    ("Add one hundred and five kg of rice.", [("rice", "increase", 105)]),
    ("Maggi ke 2 packet bik gaye, sugar 10 kilo add karo.", [
        ("maggi70", "decrease", 2), ("sugar", "increase", 10),
    ]),
    ("Sold 2 packets of Tata Salt 1kg. Received 3 bottles of Fortune Sunflower Oil 1L.", [
        ("salt", "decrease", 2), ("oil", "increase", 3),
    ]),
])
def test_spoken_quantities_and_variants(words, expected):
    with TestClient(app) as client:
        result = client.post("/api/v1/interpret", headers={},
                             json={"transcript": words, "mode": "update"}).json()
        assert result == {"kind": "confirmation", "operations": [
            {"productId": product, "action": action, "quantity": quantity}
            for product, action, quantity in expected
        ]}


@pytest.mark.parametrize("words", [
    "add five or six kg of sugar", "add -2 kg sugar", "add 3 bottles of sugar",
    "sold Maggi Masala 140g", "I did not sell 5 packets of Maggi",
    "Add 2 kg sugar and rice", "add .5 or 2 kg sugar",
])
def test_unclear_or_inconsistent_speech_requires_clarification(words):
    with TestClient(app) as client:
        result = client.post("/api/v1/interpret", headers={},
                             json={"transcript": words, "mode": "update"}).json()
        assert result["kind"] == "clarification"


def test_recording_transcription_and_confirmation(monkeypatch):
    from app import transcription

    with TestClient(app) as client:
        headers = {"Content-Type": "audio/webm"}
        url = "/api/v1/voice/transcribe"
        assert client.get("/api/v1/voice/capabilities", headers=headers).json() == {"server_transcription": False}
        assert client.post(url, headers=headers, content=b"clip").status_code == 503
        monkeypatch.setattr(transcription, "get_settings", lambda: SimpleNamespace(
            gemini_api_key="test-key", gemini_llm_model="test-model"))
        assert client.post(url, headers={**headers, "Content-Type": "text/plain"}, content=b"clip").status_code == 415
        assert client.post(url, headers=headers, content=b"").status_code == 422
        assert client.post(url, headers=headers, content=b"x" * (transcription.MAX_BYTES + 1)).status_code == 413
        words = "We received twenty five kg of sugar"
        original_client = httpx.AsyncClient

        def provider(request):
            import json
            part = json.loads(request.content)["contents"][0]["parts"][0]
            assert part == {"inlineData": {"mimeType": "audio/webm", "data": "Y2xpcA=="}}
            return httpx.Response(200, json={"candidates": [{"content": {"parts": [{"text": words}]}}]})

        monkeypatch.setattr(transcription.httpx, "AsyncClient", lambda **kwargs:
                            original_client(transport=httpx.MockTransport(provider), **kwargs))
        recorded = client.post(url, headers=headers, content=b"clip")
        assert recorded.status_code == 200 and recorded.json() == {"transcript": words}
        auth = {}

        def stock():
            return {p["id"]: float(p["quantity"]) for p in client.get("/api/v1/products", headers=auth).json()}

        before = stock()
        review = client.post("/api/v1/interpret", headers=auth, json={**recorded.json(), "mode": "update"}).json()
        assert stock() == before
        op, = review["operations"]
        payload = {"request_id": str(uuid4()), "operations": [
            {"product_id": op["productId"], "action": op["action"], "quantity": op["quantity"]},
        ]}
        committed = client.post("/api/v1/inventory/confirm", headers=auth, json=payload).json()
        assert committed["status"] == "committed"
        assert float(committed["movements"][0]["new_quantity"]) == before["sugar"] + 25
        assert stock() == {**before, "sugar": before["sugar"] + 25}


def test_sample_env_starts_with_documented_cors_settings(monkeypatch):
    from app.config import BACKEND_ROOT, Settings
    monkeypatch.delenv("CORS_ORIGINS", raising=False)
    assert Settings(_env_file=BACKEND_ROOT / ".env.example").cors_origins == ["http://localhost:3427"]
    monkeypatch.setenv("CORS_ORIGINS", '["https://example.test"]')
    assert Settings(_env_file=None).cors_origins == ["https://example.test"]


def test_neon_direct_url_and_env_precedence(monkeypatch, tmp_path):
    from app.config import Settings
    from sqlalchemy.engine import make_url
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.delenv("DATABASE_URL_UNPOOLED", raising=False)
    workspace = tmp_path / "workspace.env"
    backend = tmp_path / "backend.env"
    workspace.write_text("DATABASE_URL=postgresql://user:old@ep-old.neon.tech/db\n")
    backend.write_text("DATABASE_URL=postgresql://user:pass@ep-new-pooler.neon.tech/db\nDATABASE_URL_UNPOOLED=postgresql://user:pass@ep-new-pooler.neon.tech/db\n")
    settings = Settings(_env_file=(workspace, backend))
    assert make_url(settings.database_url).host == "ep-new-pooler.neon.tech"
    assert make_url(settings.database_url_unpooled).host == "ep-new.neon.tech"


def test_readiness_reports_database_failure_without_leaking_credentials():
    from app.database import get_db
    from sqlalchemy.exc import OperationalError
    def disconnected():
        raise OperationalError("secret connection string", {}, Exception("password"))
        yield
    with TestClient(app) as client:
        assert client.get("/api/v1/ready").status_code == 200
        app.dependency_overrides[get_db] = disconnected
        try:
            result = client.get("/api/v1/ready")
            assert result.status_code == 503
            assert "Cannot reach" in result.json()["detail"]
            assert "password" not in result.text
        finally:
            app.dependency_overrides.pop(get_db)


@pytest.mark.parametrize("words", [
    "How much Aashirvaad atta is left?",
    "Aashirvaad atta is how much Aashirvaad atta is left",
])
def test_partial_brand_question_offers_catalog_choice(words, monkeypatch):
    async def should_not_guess(*_args):
        pytest.fail("A partial catalog match should offer choices before the LLM guesses a size")
    monkeypatch.setattr("app.interpret.extract_with_llm", should_not_guess)
    with TestClient(app) as client:
        before = client.get("/api/v1/products").json()
        result = client.post("/api/v1/interpret", json={"transcript": words, "mode": "question"}).json()
        assert result["kind"] == "clarification"
        assert [(p["id"], p["name"]) for p in result["choices"]] == [("atta", "Aashirvaad Atta 5kg")]
        answer = client.post("/api/v1/interpret", json={
            "transcript": "How much Aashirvaad Atta 5 kg is left?", "mode": "question",
        }).json()
        assert answer["kind"] == "answer"
        assert answer["product"]["id"] == "atta"
        assert answer["product"]["quantity"] == float(next(p["quantity"] for p in before if p["id"] == "atta"))
        assert client.get("/api/v1/products").json() == before


def test_partial_name_keeps_all_pack_variants():
    from app.interpret import find_product
    from app.models import Product
    from decimal import Decimal
    catalog = [Product(id=str(size), name=f"Aashirvaad Atta {size}kg", sku=f"ATTA-{size}",
                       quantity=Decimal(10), unit="packets") for size in (1, 5, 10)]
    product, choices = find_product("aashirvaad atta", catalog)
    assert product is None
    assert {p["id"] for p in choices} == {"1", "5", "10"}
    assert find_product("Aashirvaad atta 5 kg", catalog)[0].id == "5"


def test_llm_clarification_still_offers_catalog_choices(monkeypatch):
    async def unclear(*_args):
        return {"error": "Which atta did you mean?"}
    monkeypatch.setattr("app.interpret.extract_with_llm", unclear)
    with TestClient(app) as client:
        result = client.post("/api/v1/interpret", json={
            "transcript": "How much Ashirvad atta is left?", "mode": "question",
        }).json()
        assert result["kind"] == "clarification"
        assert any(p["id"] == "atta" for p in result["choices"])
