import fnmatch
from datetime import timedelta


class FakeRedis:
    """Just enough of redis-py, with decoded responses, for the GitHub code."""

    def __init__(self):
        self.values: dict[str, str] = {}
        self.expiry: dict[str, timedelta] = {}
        self.hashes: dict[str, dict[str, str]] = {}
        self.zsets: dict[str, dict[str, float]] = {}
        self.sets: dict[str, set[str]] = {}

    def get(self, key):
        return self.values.get(key)

    def set(self, key, value, ex=None):
        self.values[key] = value
        if ex is not None:
            self.expiry[key] = ex

    def mget(self, keys):
        return [self.values.get(k) for k in keys]

    def scan_iter(self, match, count=None):
        return [k for k in list(self.values) if fnmatch.fnmatchcase(k, match)]

    def delete(self, key):
        for store in (self.values, self.hashes, self.zsets, self.sets):
            store.pop(key, None)

    def hset(self, key, mapping):
        self.hashes.setdefault(key, {}).update({k: str(v) for k, v in mapping.items()})

    def zadd(self, key, mapping):
        self.zsets.setdefault(key, {}).update(mapping)

    def zrangebyscore(self, key, low, high):
        members = self.zsets.get(key, {})
        return [
            m
            for m, score in sorted(members.items(), key=lambda kv: kv[1])
            if low <= score <= high
        ]

    def sadd(self, key, *members):
        self.sets.setdefault(key, set()).update(members)

    def smembers(self, key):
        return set(self.sets.get(key, set()))

    def pipeline(self, transaction=True):
        redis = self
        calls = []

        class Pipe:
            def __getattr__(self, name):
                return lambda *a, **k: calls.append((name, a, k))

            def execute(self):
                return [
                    getattr(redis, name)(*args, **kwargs)
                    for name, args, kwargs in calls
                ]

        return Pipe()
