import networkx as nx
import pytest

from src.core.graphsnapshot import *


def test_graph_snapshot_from_nx():
    # 1. Создаем тестовый граф NetworkX
    g = nx.DiGraph()
    g.add_node("A", weight=10)
    g.add_node("B", weight=20)
    g.add_edge("A", "B", relation="parent")

    # 2. Дополнительные свойства для слияния/перезаписи
    extra: GraphProperties = {
        "nodes": {"A": {"weight": 15, "status": "active"}},  # Перезапишет weight для A
        "edges": {},
    }

    # 3. Создаем снимок
    snapshot = GraphSnapshot.from_nx(g, extra=extra)

    # 4. Проверяем базовые структуры
    assert snapshot.nodes == ("A", "B")
    assert snapshot.edges == (("A", "B"),)

    # 5. Проверяем обратную сборку словаря через .properties
    props = snapshot.properties
    assert props["nodes"]["A"] == {"weight": 15, "status": "active"}
    assert props["nodes"]["B"] == {"weight": 20}
    assert props["edges"][("A", "B")] == {"relation": "parent"}


def test_graph_snapshot_validation_error():
    # Проверяем, что `__post_init__` ругается при несоответствии длин
    with pytest.raises(ValueError, match="The number of nodes/edges"):
        GraphSnapshot(
            nodes=("A", "B"),
            edges=(),
            nodes_properties=(
                (("weight", 1),),
            ),  #  число свойств (1) не совпадает с числом узлов (2)
            edges_properties=(),
        )
