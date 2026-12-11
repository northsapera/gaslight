import networkx as nx

from src.assembler.engine import AssemblerConfig, GenomeAssemblyEngine
from src.core.config import Sequence
from src.core.graphsnapshot import GraphSnapshot


def test_find_overlap():
    """Тест поиска точного оверлапа между суффиксом первой и префиксом второй строки."""
    # Передаем пустой список ридов, так как для этого метода сиквенсы не извлекаются из self.reads
    engine = GenomeAssemblyEngine(AssemblerConfig([], min_overlap=4))

    # Перекрытие "ATCG" (длина 4)
    assert (
        engine._find_overlap(
            "AAATCG", "ATCGATC", {"chunk"}, {"chunk"}, min_chunk_overlap=1
        )
        == 4
    )
    # Полное перекрытие / подстрока
    assert (
        engine._find_overlap(
            "GATCG", "GATCG", {"chunk"}, {"chunk"}, min_chunk_overlap=1
        )
        == 5
    )
    # Перекрытие меньше min_overlap (3 < 4)
    assert (
        engine._find_overlap(
            "AAATC", "TCGATC", {"chunk"}, {"chunk"}, min_chunk_overlap=1
        )
        == 0
    )
    # Отсутствие перекрытия вообще
    assert (
        engine._find_overlap("AAAA", "CCCC", {"chunk"}, {"chunk"}, min_chunk_overlap=1)
        == 0
    )


def test_initialize_graph_generator():
    """Тест создания узлов и рёбер на этапе пошаговой инициализации графа."""
    # Передаем риды в виде СПИСКА объектов Sequence (согласно новому __init__)
    reads = [
        Sequence(name="r1", seq="ACGTACGT", quality="IIIIIIII"),
        Sequence(name="r2", seq="TACGTACG", quality="IIIIIIII"),
        Sequence(name="r3", seq="CGTACGTA", quality="IIIIIIII"),
    ]
    engine = GenomeAssemblyEngine(AssemblerConfig(reads, min_overlap=5, clean=False))

    # Прогоняем генератор инициализации до конца
    snapshots = list(engine.initialize_graph_generator())

    # Проверяем, что генератор отдал шаги
    assert len(snapshots) > 0

    # Проверяем, что узлы созданы для каждого рида с чистым именем (без префикса read_) и правильными атрибутами
    print(engine.graph)
    assert engine.graph.number_of_nodes() == 3
    for read in reads:
        assert read.name in engine.graph.nodes
        assert engine.graph.nodes[read.name]["seq"] == read.seq
        assert engine.graph.nodes[read.name]["status"] == "read"

    # Проверяем наличие рёбер между совместимыми ридами
    assert engine.graph.number_of_edges() > 0


def test_run_assembly_generator():
    """Тест работы итератора сборки на простых перекрывающихся ридах."""
    reads = [
        Sequence(name="1", seq="AAABBB", quality="IIIIII"),
        Sequence(name="2", seq="AABBCC", quality="IIIIII"),
        Sequence(name="3", seq="BBCCDD", quality="IIIIII"),
    ]
    # min_overlap=3
    engine = GenomeAssemblyEngine(AssemblerConfig(reads, min_overlap=3))

    assembler = engine.run_assembly()

    steps_count = 0
    last_state = None

    # Проходим по всем шагам генератора
    for state in assembler:
        steps_count += 1
        last_state = state

        # AssemblerResponse — это датакласс, проверяем атрибуты через точку
        assert hasattr(state, "step")
        assert hasattr(state, "action")
        assert hasattr(state, "graph")
        assert isinstance(state.graph, GraphSnapshot)
        assert hasattr(state, "active_contig")
        assert isinstance(state.active_contig, dict)

    # Проверяем, что итерация совершила шаги и дошла до финала
    assert steps_count > 0
    assert last_state is not None
    assert last_state.action == "final"

    # Проверяем, что в итоге получились связные контиги (число узлов в графе уменьшилось из-за слияний)
    final_nodes_count = engine.graph.number_of_nodes()
    assert final_nodes_count < len(reads)


def test_run_assembly_no_overlap():
    """Тест поведения движка, если у ридов нет пересечений."""
    reads = [
        Sequence(name="1", seq="AAAAAA", quality="IIIIII"),
        Sequence(name="2", seq="CCCCCC", quality="IIIIII"),
        Sequence(name="3", seq="GGGGGG", quality="IIIIII"),
    ]
    engine = GenomeAssemblyEngine(AssemblerConfig(reads, min_overlap=4, clean=False))

    # Запускаем сборку
    assembler = engine.run_assembly()

    states = list(assembler)

    # Проверяем действия в ответе (должна пройти инициализация и сразу финал, без слияний)
    actions = [s.action for s in states]

    assert "new_node" in actions
    assert "final" in actions
    # Шагов слияния ("merge") быть не должно
    assert "merge" not in actions

    # Проверяем финальное состояние графа в движке: узлы есть, рёбер нет
    assert engine.graph.number_of_nodes() == 3
    assert engine.graph.number_of_edges() == 0


def test_remove_tips():
    """Тест удаления коротких тупиков с учетом суммарной длины ветки и раннего выхода."""
    engine = GenomeAssemblyEngine(AssemblerConfig([], clean=True))
    graph = nx.DiGraph()

    # 1. Короткий тупик: A -> B (суммарная длина 5 + 5 - 2 = 8, что меньше порога 20)
    # У B out_degree == 0 и in_degree == 1 (кандидат в sink tip)
    graph.add_node("A", seq="AAAAA", length=5, status="read")
    graph.add_node("B", seq="BBBBB", length=5, status="read")
    graph.add_edge("A", "B", weight=2)

    # 2. Длинная ветка: X -> Y (суммарная длина 15 + 15 - 2 = 28, что больше порога 20)
    # У Y out_degree == 0 и in_degree == 1, но она длиннее max_tip_length -> не должна удаляться
    graph.add_node("X", seq="A" * 15, length=15, status="read")
    graph.add_node("Y", seq="B" * 15, length=15, status="read")
    graph.add_edge("X", "Y", weight=2)

    # Запускаем очистку тупиков с порогом max_tip_length=20
    engine._remove_tips(graph, max_tip_length=20, in_out_degrees=1)

    # Проверяем результат:
    # Короткий тупик (A и B) должен быть полностью удален
    assert not graph.has_node("A")
    assert not graph.has_node("B")

    # Длинная ветка (X и Y) должна остаться в графе
    assert graph.has_node("X")
    assert graph.has_node("Y")


def test_remove_bubbles():
    """Тест поиска и схлопывания простых пузырей (структура 'ромб')."""
    engine = GenomeAssemblyEngine(AssemblerConfig([], clean=True))
    graph = nx.DiGraph()

    # Создаем структуру ромба: узел A расходится на B1 и B2, которые сходятся в C
    graph.add_node("A", seq="AAAA", length=4, status="read")
    graph.add_node(
        "B1", seq="BB", length=2, status="read"
    )  # Короткая ветка (будет удалена)
    graph.add_node(
        "B2", seq="BBBBBB", length=6, status="read"
    )  # Длинная ветка (останется)
    graph.add_node("C", seq="CCCC", length=4, status="read")

    # Добавляем рёбра для обеих ветвей пузыря
    graph.add_edge("A", "B1", weight=1)
    graph.add_edge("A", "B2", weight=1)
    graph.add_edge("B1", "C", weight=1)
    graph.add_edge("B2", "C", weight=1)

    # Запускаем схлопывание пузырей
    engine._remove_bubbles(graph)

    # Проверяем результат:
    # 1. Более короткий узел B1 должен быть удален
    assert not graph.has_node("B1")

    # 2. Более длинный узел B2 должен остаться в графе
    assert graph.has_node("B2")

    # 3. Базовые узлы A и C не должны пострадать
    assert graph.has_node("A")
    assert graph.has_node("C")


def test_remove_transitive_edges():
    """Тест удаления избыточных транзитивных рёбер."""
    engine = GenomeAssemblyEngine(AssemblerConfig([], clean=True))
    graph = nx.DiGraph()

    # Создаем узлы для треугольника: u -> w -> v и прямое ребро u -> v
    graph.add_node("u", seq="AAAA", length=4, status="read")
    graph.add_node("w", seq="BBBB", length=4, status="read")
    graph.add_node("v", seq="CCCC", length=4, status="read")

    # Путь через w: u -> w (вес 5) и w -> v (вес 5)
    graph.add_edge("u", "w", weight=5)
    graph.add_edge("w", "v", weight=5)

    # Прямое транзитивное ребро u -> v с меньшим или равным весом
    graph.add_edge("u", "v", weight=4)

    # Запускаем удаление транзитивных рёбер
    engine._remove_transitive_edges(graph)

    # Проверяем результат:
    # 1. Прямое ребро u -> v должно быть удалено, так как есть путь длиннее/равнозначный через w
    assert not graph.has_edge("u", "v")

    # 2. Обходные рёбра u -> w и w -> v должны остаться нетронутыми
    assert graph.has_edge("u", "w")
    assert graph.has_edge("w", "v")
