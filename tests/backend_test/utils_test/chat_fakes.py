"""In-memory stand-ins for the bucket and Redis that chat messages go to."""

import json
import threading
from types import SimpleNamespace

from google.api_core.exceptions import NotFound, PreconditionFailed


class FakeBucket:
    """Objects in memory, refusing writes the way GCS generations do."""

    def __init__(self):
        self.objects = {}
        self.uploads = 0
        # Called once, between a save's read and its write.
        self.before_next_upload = None
        self._lock = threading.Lock()

    def get_blob(self, key):
        if key not in self.objects:
            return None
        generation, _ = self.objects[key]

        def download_as_bytes(if_generation_match):
            if key not in self.objects:
                raise NotFound(key)
            current, data = self.objects[key]
            if current != if_generation_match:
                raise PreconditionFailed(key)
            return data.encode()

        return SimpleNamespace(
            generation=generation, download_as_bytes=download_as_bytes
        )

    def blob(self, key):
        def upload_from_string(data, content_type, if_generation_match):
            hook, self.before_next_upload = self.before_next_upload, None
            if hook:
                hook()
            with self._lock:
                current = self.objects.get(key, (0, None))[0]
                if current != if_generation_match:
                    raise PreconditionFailed(key)
                self.objects[key] = (current + 1, data)
                self.uploads += 1

        return SimpleNamespace(upload_from_string=upload_from_string)

    def read(self, key):
        return json.loads(self.objects[key][1])


class FakeRedis:
    """The commands the chat message utilities use."""

    def __init__(self):
        self.strings = {}
        self.zsets = {}
        # Pipelines to fail before they start working.
        self.failures = 0

    def get(self, key):
        return self.strings.get(key)

    def mget(self, keys):
        return [self.get(key) for key in keys]

    def zscore(self, key, member):
        return self.zsets.get(key, {}).get(member)

    def members(self, key):
        return set(self.zsets.get(key, {}))

    def pipeline(self):
        return FakePipeline(self)


class FakePipeline:
    def __init__(self, redis):
        self._redis = redis
        self._commands = []

    def set(self, key, value, nx=False, ex=None):
        def run():
            if not (nx and key in self._redis.strings):
                self._redis.strings[key] = value

        self._commands.append(run)

    def zadd(self, key, mapping):
        self._commands.append(
            lambda: self._redis.zsets.setdefault(key, {}).update(mapping)
        )

    def zrem(self, key, member):
        self._commands.append(lambda: self._redis.zsets.get(key, {}).pop(member, None))

    def execute(self):
        if self._redis.failures:
            self._redis.failures -= 1
            raise ConnectionError("Redis is down")
        for run in self._commands:
            run()
