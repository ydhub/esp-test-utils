import pytest

from esptest.common import merge_dict


def test_merge_dict_empty() -> None:
    assert merge_dict() == {}
    assert merge_dict({}) == {}
    assert merge_dict({}, {}) == {}


def test_merge_dict_override_order() -> None:
    d1 = {'a': 1, 'b': 2}
    d2 = {'b': 20, 'c': 3}
    d3 = {'c': 30, 'd': 4}
    assert merge_dict(d1, d2) == {'a': 1, 'b': 20, 'c': 3}
    assert merge_dict(d1, d2, d3) == {'a': 1, 'b': 20, 'c': 30, 'd': 4}


def test_merge_dict_recursive() -> None:
    d1 = {
        'a': 1,
        'nested': {'x': 1, 'y': {'m': 10, 'n': 20}},
    }
    d2 = {
        'nested': {'y': {'n': 200, 'p': 300}, 'z': 3},
        'b': 2,
    }
    assert merge_dict(d1, d2) == {
        'a': 1,
        'b': 2,
        'nested': {'x': 1, 'y': {'m': 10, 'n': 200, 'p': 300}, 'z': 3},
    }


def test_merge_dict_type_conflict_later_wins() -> None:
    assert merge_dict({'a': {'x': 1}}, {'a': 2}) == {'a': 2}
    assert merge_dict({'a': 2}, {'a': {'x': 1}}) == {'a': {'x': 1}}
    assert merge_dict({'a': [1, 2]}, {'a': [3]}) == {'a': [3]}
    assert merge_dict({'a': {'x': 1}}, {'a': None}) == {'a': None}


def test_merge_dict_non_recursive() -> None:
    d1 = {'nested': {'x': 1, 'y': 2}, 'a': 1}
    d2 = {'nested': {'y': 20}}
    assert merge_dict(d1, d2, recursive=False) == {'nested': {'y': 20}, 'a': 1}


def test_merge_dict_does_not_mutate_inputs() -> None:
    d1 = {'nested': {'x': [1, 2]}}
    d2 = {'nested': {'y': [3]}}
    merged = merge_dict(d1, d2)
    merged['nested']['x'].append(99)
    merged['nested']['y'].append(88)
    assert d1 == {'nested': {'x': [1, 2]}}
    assert d2 == {'nested': {'y': [3]}}


def test_merge_dict_invalid_type() -> None:
    with pytest.raises(TypeError):
        merge_dict({'a': 1}, [1, 2])  # type: ignore
