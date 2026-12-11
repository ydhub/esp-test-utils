import copy
from typing import Any, Dict, Mapping


def merge_dict(
    *dicts: Mapping[Any, Any],
    recursive: bool = True,
) -> Dict[Any, Any]:
    """Merge multiple mappings into a new dict, with later mappings overriding earlier ones.

    Args:
        *dicts: Mappings to merge in order (later overrides earlier).
        recursive: If True (default), recursively merge nested dicts.
            If False, perform a shallow top-level merge.

    Returns:
        A new merged dict. Input mappings are not modified.

    Raises:
        TypeError: If any argument is not a Mapping.
    """
    result: Dict[Any, Any] = {}
    for item in dicts:
        if not isinstance(item, Mapping):
            raise TypeError(f'merge_dict expects Mapping arguments, got {type(item).__name__}')
        for key, value in item.items():
            if recursive and key in result and isinstance(result[key], dict) and isinstance(value, Mapping):
                result[key] = merge_dict(result[key], value, recursive=True)
            elif isinstance(value, Mapping):
                result[key] = merge_dict(value, recursive=True) if recursive else dict(value)
            else:
                result[key] = copy.deepcopy(value)
    return result
