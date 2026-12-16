import fnmatch
from datetime import timedelta


class FakeRedis:
    """Just enough of redis-py, with decoded responses, for the activity code."""

    def __init__(self):
        self.values: dict[str, str] = {}
        self.expiry: dict[str, timedelta] = {}
        self.hashes: dict[str, dict[str, str]] = {}
        self.zsets: dict[str, dict[str, float]] = {}
        self.sets: dict[str, set[str]] = {}
        # Run once inside the next transaction, after its reads and before its
        # commands, as another client's write would land.
        self.before_commit = None

    def get(self, key):
        return self.values.get(key)

    def set(self, key, value, ex=None):
        self.delete(key)
        self.values[key] = value
        if ex is not None:
            self.expiry[key] = ex

    def mget(self, keys):
        return [self.values.get(k) for k in keys]

    def scan_iter(self, match, count=None):
        keys = [*self.values, *self.hashes, *self.zsets, *self.sets]
        return [k for k in keys if fnmatch.fnmatchcase(k, match)]

    def delete(self, *keys):
        for key in keys:
            for store in (self.values, self.hashes, self.zsets, self.sets):
                store.pop(key, None)

    def hset(self, key, mapping):
        self.hashes.setdefault(key, {}).update({k: str(v) for k, v in mapping.items()})

    def hgetall(self, key):
        return dict(self.hashes.get(key, {}))

    def hmget(self, key, fields):
        values = self.hashes.get(key, {})
        return [values.get(f) for f in fields]

    def zcount(self, key, low, high):
        low, high = float(low), float(high)
        return sum(1 for s in self.zsets.get(key, {}).values() if low <= s <= high)

    def zadd(self, key, mapping):
        self.zsets.setdefault(key, {}).update(mapping)

    def zrem(self, key, *members):
        zset = self.zsets.get(key, {})
        for member in members:
            zset.pop(member, None)
        if key in self.zsets and not zset:
            del self.zsets[key]

    def hget(self, key, field):
        return self.hashes.get(key, {}).get(field)

    def zrangebyscore(self, key, low, high, withscores=False):
        # redis-py's "(5" is an upper bound that leaves 5 itself out.
        below = str(high).startswith("(")
        low, high = float(low), float(str(high).removeprefix("("))
        members = [
            (m, float(score))
            for m, score in sorted(
                self.zsets.get(key, {}).items(), key=lambda kv: kv[1]
            )
            if low <= score <= high and not (below and score == high)
        ]
        return members if withscores else [m for m, _ in members]

    def zrange(self, key, start, end, withscores=False):
        ordered = sorted(self.zsets.get(key, {}).items(), key=lambda kv: (kv[1], kv[0]))
        stop = None if end == -1 else end + 1
        members = [(m, float(score)) for m, score in ordered[start:stop]]
        return members if withscores else [m for m, _ in members]

    def sadd(self, key, *members):
        self.sets.setdefault(key, set()).update(members)

    def smembers(self, key):
        return set(self.sets.get(key, set()))

    def pipeline(self, transaction=True):
        return _Pipe(self, queued=True)

    def transaction(self, func, *watches):
        """Like redis-py's: run ``func`` on a watching pipeline, retrying it
        whenever a watched key changed before its commands ran."""
        while True:
            before = {key: self._snapshot(key) for key in watches}
            pipe = _Pipe(self, queued=False)
            func(pipe)
            if self.before_commit:
                hook, self.before_commit = self.before_commit, None
                hook()
            if any(self._snapshot(key) != value for key, value in before.items()):
                continue
            return pipe.execute()

    def _snapshot(self, key):
        return repr([
            store.get(key)
            for store in (self.values, self.hashes, self.zsets, self.sets)
        ])


class _Pipe:
    """Queues commands until ``execute``; a watching one runs them at once
    until ``multi``."""

    def __init__(self, redis, queued):
        self._redis = redis
        self._queued = queued
        self._calls = []

    def multi(self):
        self._queued = True

    def execute(self):
        return [
            getattr(self._redis, name)(*args, **kwargs)
            for name, args, kwargs in self._calls
        ]

    def __getattr__(self, name):
        def call(*args, **kwargs):
            if not self._queued:
                return getattr(self._redis, name)(*args, **kwargs)
            self._calls.append((name, args, kwargs))

        return call
