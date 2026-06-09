"""
Utility classes and functions for backend operations.
"""

__all__ = [
    'check_apollo_availability',
    'check_docker_container', 
    'get_apollo_container_name'
]


def __getattr__(name):
    if name in __all__:
        from . import docker_utils
        return getattr(docker_utils, name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
