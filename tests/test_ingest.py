import pytest
from fastapi.testclient import TestClient

from server import db, embedding, main

PAGE_VECTOR = [1.0] + [0.0] * 383
OTHER_VECTOR = [0.0, 1.0] + [0.0] * 382


@pytest.fixture
def client(tmp_path, monkeypatch):
  monkeypatch.setattr(db, "DB_PATH", tmp_path / "ambi.db")
  monkeypatch.setattr(embedding, "CHROMA_PATH", tmp_path / "chroma")
  # A fixed vector stands in for the model so the test doesn't load it.
  monkeypatch.setattr(embedding, "embed_document", lambda text: PAGE_VECTOR)
  monkeypatch.setattr(main, "embed_document", lambda text: PAGE_VECTOR)
  embedding.get_chroma_client.cache_clear()
  embedding.get_collection.cache_clear()
  with TestClient(main.app) as test_client:
    yield test_client
  embedding.get_chroma_client.cache_clear()
  embedding.get_collection.cache_clear()


def ingest(client, n: int):
  return client.post("/ingest", json={
    "url": f"https://example.com/{n}",
    "title": f"Page {n}",
    "text": "Some text",
    "timestamp": "2026-12-14T00:00:00+00:00",
    "time_spent": 60_000,
  })


def save_vector(record_id: int, vector: list[float]) -> None:
  embedding.get_collection().upsert(
    ids=[str(record_id)], embeddings=[vector], documents=["page"]
  )


def test_saving_still_works_when_a_cluster_recomputes_its_centroid(client):
  for n in range(db.CENTROID_RECOMPUTE_EVERY):
    assert ingest(client, n).status_code == 200

  [cluster] = db.fetch_all_clusters()
  assert cluster["member_count"] == db.CENTROID_RECOMPUTE_EVERY
  assert cluster["representative_ids"]


def test_embeddings_are_matched_to_their_ids(client):
  save_vector(1, PAGE_VECTOR)
  save_vector(2, OTHER_VECTOR)

  # Asked for out of order, with an id that was never saved.
  assert embedding.fetch_embeddings_by_ids([2, 99, 1]) == {
    1: PAGE_VECTOR,
    2: OTHER_VECTOR,
  }


def test_reassigning_moves_the_page_that_fits_the_other_cluster(client):
  home = db.create_cluster(PAGE_VECTOR, "Home")
  other = db.create_cluster(OTHER_VECTOR, "Other")
  stays, moves = [
    db.upsert_page_visit(
      url=f"https://example.com/{name}", title=name, text="Some text",
      domain="example.com", timestamp="2026-12-14T00:00:00+00:00",
      time_spent=60_000,
    )["id"]
    for name in ("stays", "moves")
  ]
  save_vector(stays, PAGE_VECTOR)
  save_vector(moves, OTHER_VECTOR)
  # Lowest confidence is checked first, so the pages are asked for as [moves, stays].
  db.set_page_visit_cluster(stays, home, confidence=0.4)
  db.set_page_visit_cluster(moves, home, confidence=0.1)

  db.reassign_borderline_items(home)

  pages = {p["id"]: p["cluster_id"] for p in db.fetch_page_visits_by_ids([stays, moves])}
  assert pages == {stays: home, moves: other}
