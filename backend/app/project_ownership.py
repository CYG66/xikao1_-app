"""Request-local ownership, including generators resumed on worker threads."""
from contextvars import ContextVar
from functools import wraps
from inspect import isgeneratorfunction
from contextlib import contextmanager

owner_conversation = ContextVar("project_owner_conversation", default=None)


@contextmanager
def _owner_scope(value):
    token = owner_conversation.set(value)
    try:
        yield
    finally:
        owner_conversation.reset(token)


def owned_request(function):
    def owner(kwargs):
        route = kwargs.get("route") or {}
        for key in ("object_memory", "retrieved_memory"):
            value = route.get(key) or {}
            if value.get("conversation_id"):
                return str(value["conversation_id"])
        return None

    if isgeneratorfunction(function):
        @wraps(function)
        def stream(*args, **kwargs):
            request_owner = owner(kwargs)
            iterator = function(*args, **kwargs)
            try:
                while True:
                    with _owner_scope(request_owner):
                        try:
                            value = next(iterator)
                        except StopIteration:
                            return
                    yield value
            finally:
                with _owner_scope(request_owner):
                    iterator.close()
        return stream

    @wraps(function)
    def call(*args, **kwargs):
        with _owner_scope(owner(kwargs)):
            return function(*args, **kwargs)
    return call
