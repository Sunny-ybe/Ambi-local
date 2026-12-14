import pytest
from fastapi.testclient import TestClient

from server import db, embedding
from server.main import app

SECRET = "a-sentence-that-must-not-survive-deletion"


@pytest.fixture
def client(tmp_path, monkeypatch):
  monkeypatch.setattr(db, "DB_PATH", tmp_path / "ambi.db")
  monkeypatch.setattr(embedding, "CHROMA_PATH", tmp_path / "chroma")
  embedding.get_chroma_client.cache_clear()
  embedding.get_collection.cache_clear()
  with TestClient(app) as test_client:
    yield test_client
  embedding.get_chroma_client.cache_clear()
  embedding.get_collection.cache_clear()


def save_page(url: str) -> int:
  record = db.upsert_page_visit(
    url=url,
    title="Saved page",
    text=SECRET * 50,
    domain="example.com",
    timestamp="2026-12-13T00:00:00+00:00",
    time_spent=60_000,
  )
  # A fixed vector stands in for the model so the test doesn't load it.
  embedding.get_collection().upsert(
    ids=[str(record["id"])], embeddings=[[0.1] * 384], documents=["page"]
  )
  return record["id"]


def test_delete_all_removes_pages_clusters_and_embeddings(client):
  save_page("https://example.com/a")
  save_page("https://example.com/b")
  db.create_cluster([0.1] * 384, "Example")

  response = client.delete("/delete-all")

  assert response.status_code == 200
  assert response.json() == {"deleted": 2}
  with db.get_connection() as connection:
    assert connection.execute("SELECT COUNT(*) FROM page_visits").fetchone()[0] == 0
    assert connection.execute("SELECT COUNT(*) FROM clusters").fetchone()[0] == 0
  assert embedding.get_collection().count() == 0


def test_deleted_text_is_gone_from_the_database_file(client):
  save_page("https://example.com/a")

  client.delete("/delete-all")

  assert SECRET.encode() not in db.DB_PATH.read_bytes()


def test_delete_all_can_run_twice(client):
  save_page("https://example.com/a")
  assert client.delete("/delete-all").json() == {"deleted": 1}
  assert client.delete("/delete-all").json() == {"deleted": 0}


def test_new_pages_can_be_saved_after_delete_all(client):
  save_page("https://example.com/a")
  client.delete("/delete-all")
  save_page("https://example.com/b")
  assert embedding.get_collection().count() == 1


def test_delete_all_works_when_the_index_is_already_gone(client):
  embedding.get_chroma_client().delete_collection(embedding.COLLECTION_NAME)
  assert client.delete("/delete-all").json() == {"deleted": 0}
  assert embedding.get_collection().count() == 0
