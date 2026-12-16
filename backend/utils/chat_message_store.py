"""The text of Google Chat and Teams messages, kept in Google Cloud Storage.

Each message is one JSON object at ``{source}/{chat_id}/{message_id}.json``:

    source       "google" or "teams"
    chat_id      the Google Chat space or the Teams chat
    message_id
    sender       ldap
    sent_at      when the message was sent
    text         every version seen, oldest first: {"value", "create_time"}.
                 Teams reports a reaction as an update, so two may read the same
    is_deleted   its sender deleted it; the text stays
    thread_id    Google Chat thread, or None
    reply_to     Teams message it replies to, or None
    attachment   as each source gives them; the files are not stored
"""

import json
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone

from google.api_core.exceptions import NotFound, PreconditionFailed

# As many as the storage client's connection pool holds by default.
_CONCURRENT_SAVES = 10

_SAVE_ATTEMPTS = 5


def message_record(
    source: str,
    chat_id: str,
    message_id: str,
    sender: str,
    sent_at: str | None,
    text: list[dict],
    is_deleted: bool | None = None,
    thread_id: str | None = None,
    reply_to: str | None = None,
    attachment: list | None = None,
) -> dict:
    """A record to save, with the fields described at the top of this module.

    ``text`` holds the versions the caller knows of. ``sent_at``,
    ``is_deleted``, ``thread_id`` and ``reply_to`` are None when it does not
    know them: what is already kept for the message stays.
    """
    return {
        "source": source,
        "chat_id": chat_id,
        "message_id": message_id,
        "sender": sender,
        "sent_at": sent_at,
        "text": text,
        "is_deleted": is_deleted,
        "thread_id": thread_id,
        "reply_to": reply_to,
        "attachment": attachment or [],
    }


def _version_key(version: dict) -> tuple[datetime, str | None]:
    """When a version was written, and its text. Times are compared parsed, as
    Google gives a varying number of fractional digits."""
    create_time = version["create_time"]
    if not create_time:
        return datetime.min.replace(tzinfo=timezone.utc), version["value"]
    return datetime.fromisoformat(create_time), version["value"]


def _merge(existing: dict | None, record: dict) -> dict:
    """``record`` on top of what is already kept for the message.

    The result does not depend on the order events arrive in or on how often
    each does: every distinct version is kept, sorted by when it was written,
    and only a record that says whether the message is deleted changes that.
    """
    kept = existing or {}
    versions = {}
    for version in [*(kept.get("text") or []), *record["text"]]:
        versions.setdefault(_version_key(version), version)
    attachment = list(kept.get("attachment") or [])
    attachment += [item for item in record["attachment"] if item not in attachment]
    is_deleted = record["is_deleted"]
    if is_deleted is None:
        is_deleted = kept.get("is_deleted", False)
    return {
        **record,
        "sent_at": kept.get("sent_at") or record["sent_at"],
        "text": [versions[key] for key in sorted(versions, key=lambda key: key[0])],
        "is_deleted": is_deleted,
        "thread_id": record["thread_id"] or kept.get("thread_id"),
        "reply_to": record["reply_to"] or kept.get("reply_to"),
        "attachment": attachment,
    }


class ChatMessageStore:
    """Saves message records to the chat message bucket.

    The bucket is the only place the text is kept, so saving without one
    configured is an error. Neither it nor Google Cloud credentials are needed
    until something is saved, so the app starts without them.
    """

    def __init__(self, bucket_name: str | None, storage_client=None):
        """
        Args:
            bucket_name (str | None): Target bucket.
            storage_client: Optional pre-built client; tests inject a mock.
        """
        self._bucket_name = bucket_name
        self._client = storage_client

    def save(self, records: list[dict]) -> list[dict]:
        """Merge records into the bucket; saving one twice changes nothing.

        Blocks on the network, so call it off the event loop.

        Args:
            records (list[dict]): From ``message_record``.

        Returns:
            list[dict]: What the bucket now keeps for each message saved, in
                the order the messages first appear in ``records``.

        Raises:
            ValueError: If no bucket is configured.
            Exception: If any record could not be saved. Others may have been.
        """
        if not records:
            return []
        if not self._bucket_name:
            raise ValueError("Chat messages cannot be saved; set CHAT_MESSAGES_BUCKET.")
        if self._client is None:
            from google.cloud import storage

            self._client = storage.Client()
        bucket = self._client.bucket(self._bucket_name)
        # Records of one message are saved one after the other.
        by_key = {}
        for record in records:
            key = f"{record['source']}/{record['chat_id']}/{record['message_id']}.json"
            by_key.setdefault(key, []).append(record)

        def save_all(key):
            for record in by_key[key]:
                kept = self._save_one(bucket, key, record)
            return kept

        with ThreadPoolExecutor(max_workers=_CONCURRENT_SAVES) as executor:
            # list() raises the first failure.
            return list(executor.map(save_all, by_key))

    def _save_one(self, bucket, key: str, record: dict) -> dict:
        for attempt in range(1, _SAVE_ATTEMPTS + 1):
            try:
                blob = bucket.get_blob(key)
                existing = None
                # Generation 0 means "only if there is no such object".
                generation = 0
                if blob is not None:
                    generation = blob.generation
                    existing = json.loads(
                        blob.download_as_bytes(if_generation_match=generation)
                    )
                merged = _merge(existing, record)
                if merged == existing:
                    return merged
                bucket.blob(key).upload_from_string(
                    json.dumps(merged),
                    content_type="application/json",
                    if_generation_match=generation,
                )
                return merged
            except (NotFound, PreconditionFailed):
                # Another event of the same message was saved in between.
                if attempt == _SAVE_ATTEMPTS:
                    raise
