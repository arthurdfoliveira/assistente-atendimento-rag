from app.rag.search import fuse


def test_quem_aparece_nas_duas_listas_sobe() -> None:
    assert fuse((1, ["a", "b", "c"]), (1, ["b", "d"]))[0] == "b"


def test_o_peso_desempata() -> None:
    assert fuse((2, ["a"]), (1, ["b"])) == ["a", "b"]
    assert fuse((1, ["a"]), (2, ["b"])) == ["b", "a"]


def test_uma_lista_vazia_nao_atrapalha() -> None:
    assert fuse((2, ["a", "b"]), (1, [])) == ["a", "b"]
    assert fuse((2, []), (1, [])) == []
