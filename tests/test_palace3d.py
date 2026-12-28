"""3D palace topic clustering, room layout, image URL, and cache tests."""

from __future__ import annotations

from db.database import (
    clear_palace_rooms,
    create_vault,
    init_db,
    list_palace_rooms,
    replace_palace_rooms,
)
from services.image_gen import build_topic_image_url
from services.topic_clusters import (
    _page_index,
    _source_references,
    cluster_palace_topics,
    describe_clusters_locally,
    local_cluster_label,
    room_position,
)


class FakeVectorStore:
    def get_all_embeddings(self, vault_id):
        assert vault_id == 1
        return [
            {
                "id": "a1",
                "text": "Neural attention and focus behavior",
                "metadata": {"filename": "source.md", "page_num": 1},
                "embedding": [1.0, 0.0],
            },
            {
                "id": "a2",
                "text": "Attention habits and variable rewards",
                "metadata": {"filename": "source.md", "page_num": 2},
                "embedding": [0.9, 0.1],
            },
            {
                "id": "b1",
                "text": "Database transactions and recovery logs",
                "metadata": {"filename": "source.md", "page_num": 3},
                "embedding": [0.0, 1.0],
            },
            {
                "id": "b2",
                "text": "Transaction isolation and durability",
                "metadata": {"filename": "source.md", "page_num": 4},
                "embedding": [0.1, 0.9],
            },
        ]


def test_topic_embeddings_form_deterministic_rooms():
    clusters = cluster_palace_topics(1, FakeVectorStore(), n_clusters=2)

    assert len(clusters) == 2
    assert sorted(len(cluster) for cluster in clusters) == [2, 2]
    label = local_cluster_label(clusters[0], 0)
    assert label["room_name"]
    assert "no text" in label["image_prompt"]
    left = room_position(0, 4)
    right = room_position(1, 4)
    assert left["x"] < 0 < right["x"]
    assert left["z"] == right["z"]
    assert left["rotation_y"] > 0 > right["rotation_y"]
    # No end-of-hall room: an odd last room still takes a side slot.
    assert room_position(4, 5) == room_position(4, 6)
    assert room_position(0, 1)["x"] < 0


def test_local_room_names_are_discriminative_and_page_indexed():
    clusters = cluster_palace_topics(1, FakeVectorStore(), n_clusters=2)
    descriptors = describe_clusters_locally(clusters)

    assert len({descriptor["room_name"] for descriptor in descriptors}) == 2
    assert all(descriptor["room_name"] != "Topic Room 1" for descriptor in descriptors)
    assert all(descriptor["summary"] for descriptor in descriptors)
    assert all(descriptor["keywords"] for descriptor in descriptors)
    assert all(0 <= descriptor["coherence"] <= 1 for descriptor in descriptors)

    attention_cluster = next(
        cluster
        for cluster in clusters
        if "attention" in " ".join(item["text"] for item in cluster).lower()
    )
    page_index = _page_index(attention_cluster)
    references = _source_references(attention_cluster)
    assert page_index[0]["pages"] == [1, 2]
    assert page_index[0]["chunk_count"] == 2
    assert [reference["page_num"] for reference in references] == [1, 2]
    assert all(reference["chunk_ids"] for reference in references)


def test_local_image_provider_is_offline_and_deterministic(monkeypatch):
    """The default provider must not need the network or leak prompts off-machine."""

    monkeypatch.delenv("PALACE_IMAGE_PROVIDER", raising=False)
    url = build_topic_image_url("DNA helix & memory room")

    assert url.startswith("data:image/svg+xml;utf8,")
    assert "http" not in url.replace("http%3A%2F%2Fwww.w3.org%2F2000%2Fsvg", "")
    # Same room, same artwork: a room keeps its visual identity across rebuilds.
    assert url == build_topic_image_url("DNA helix & memory room")
    assert url != build_topic_image_url("A different topic entirely")


def test_pollinations_url_encodes_prompt_when_explicitly_enabled(monkeypatch):
    monkeypatch.setenv("PALACE_IMAGE_PROVIDER", "pollinations")
    url = build_topic_image_url("DNA helix & memory room")

    assert url.startswith("https://image.pollinations.ai/prompt/")
    assert "DNA%20helix%20%26%20memory%20room" in url
    assert "nologo=true" in url


def test_palace_room_cache_round_trip(tmp_path):
    database = tmp_path / "palace.db"
    init_db(database)
    vault = create_vault("3D", database)
    rooms = [
        {
            "cluster_id": 0,
            "name": "Attention Design",
            "summary": "How design captures and shapes attention.",
            "keywords": ["attention", "design"],
            "coherence": 0.92,
            "image_prompt": "symbolic attention room",
            "image_url": "https://example.test/image.png",
            "chunk_count": 2,
            "position": {
                "x": 1.0,
                "y": 0.0,
                "z": 2.0,
                "rotation_y": 0.0,
                "layout_version": 3,
            },
            "chunk_ids": ["one", "two"],
            "sources": [{"filename": "source.md", "page_num": 1, "preview": "text"}],
            "page_index": [
                {
                    "filename": "source.md",
                    "pages": [1, 2],
                    "page_start": 1,
                    "page_end": 2,
                    "chunk_count": 2,
                }
            ],
        }
    ]

    saved = replace_palace_rooms(vault["id"], rooms, database)

    assert saved[0]["name"] == "Attention Design"
    assert saved[0]["summary"].startswith("How design")
    assert saved[0]["keywords"] == ["attention", "design"]
    assert saved[0]["page_index"][0]["pages"] == [1, 2]
    assert saved[0]["position"]["z"] == 2.0
    assert list_palace_rooms(vault["id"], database)[0]["chunk_ids"] == ["one", "two"]
    clear_palace_rooms(vault["id"], database)
    assert list_palace_rooms(vault["id"], database) == []
