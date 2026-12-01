import numpy as np

from companion.vectorstore.numpy_store import NumpyVectorStore, decode_vec, encode_vec


def test_encode_decode_roundtrip():
    vec = [0.5, -1.25, 3.0]
    blob = encode_vec(vec)
    assert len(blob) == 12
    assert np.allclose(decode_vec(blob), vec)


def test_search_sorted_by_cosine():
    store = NumpyVectorStore()
    cands = [
        ("far", encode_vec([0.0, 1.0])),
        ("near", encode_vec([2.0, 0.1])),
        ("opposite", encode_vec([-1.0, 0.0])),
        ("exact", encode_vec([1.0, 0.0])),
    ]
    result = store.search([1.0, 0.0], cands, k=3)
    assert [r[0] for r in result] == ["exact", "near", "far"]
    assert abs(result[0][1] - 1.0) < 1e-6
    assert result[0][1] >= result[1][1] >= result[2][1]


def test_search_k_larger_than_candidates():
    store = NumpyVectorStore()
    assert len(store.search([1.0], [("a", encode_vec([1.0]))], k=10)) == 1


def test_search_empty_and_edge_cases():
    store = NumpyVectorStore()
    assert store.search([1.0, 0.0], [], k=3) == []
    assert store.search([1.0, 0.0], [("a", encode_vec([1.0, 0.0]))], k=0) == []
    # 查询为零向量
    assert store.search([0.0, 0.0], [("a", encode_vec([1.0, 0.0]))], k=3) == []


def test_search_skips_zero_and_bad_candidates():
    store = NumpyVectorStore()
    cands = [
        ("zero", encode_vec([0.0, 0.0])),
        ("empty", b""),
        ("wrong_dim", encode_vec([1.0, 0.0, 0.0])),
        ("ok", encode_vec([0.0, 2.0])),
    ]
    result = store.search([0.0, 1.0], cands, k=5)
    assert [r[0] for r in result] == ["ok"]
