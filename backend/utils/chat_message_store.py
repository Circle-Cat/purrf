"""The text of Google Chat and Teams messages, kept in Google Cloud Storage.

Each message is one JSON object at ``{source}/{chat_id}/{message_id}.json``:

    source       "google" or "teams"
    chat_id      the Google Chat space or the Teams chat
    message_id
    sender       ldap
    sent_at      when the message was sent
    text         every version seen, oldest first: {"value", "create_time"}
    is_deleted   its sender deleted it; the text stays
    thread_id    Google Chat thread, or None
    reply_to     Teams message it replies to, or None
    attachment   as each source gives them; the files are not stored
"""

import json
from concurrent.futures import ThreadPoolExecutor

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
    is_deleted: bool = False,
    thread_id: str | None = None,
    reply_to: str | None = None,
    attachment: list | None = None,
) -> dict:
    """A record to save, with the fields described at the top of this module.

    ``text`` holds the versions the caller knows of. ``sent_at``, ``thread_id``
    and ``reply_to`` may be None when it does not know them: what is already
    kept for the message stays.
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


def _merge(existing: dict | None, record: dict) -> dict:
    """``record`` on top of what is already kept for the message.

    No text version or attachment already kept is dropped, so a message
    delivered twice or backfilled, which carries only its current text, does
    not erase its edits. A version with the same text as the one before it is
    left out: Teams reports a reaction as an update.
    """
    kept = existing or {}
    text = list(kept.get("text") or [])
    for version in record["text"]:
        if version in text or (text and text[-1]["value"] == version["value"]):
            continue
        text.append(version)
    attachment = list(kept.get("attachment") or [])
    attachment += [item for item in record["attachment"] if item not in attachment]
    return {
        **record,
        "sent_at": kept.get("sent_at") or record["sent_at"],
        "thread_id": record["thread_id"] or kept.get("thread_id"),
        "reply_to": record["reply_to"] or kept.get("reply_to"),
        "text": text,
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

    def save(self, records: list[dict]) -> None:
        """Merge records into the bucket; saving one twice changes nothing.

        Blocks on the network, so call it off the event loop.

        Args:
            records (list[dict]): From ``message_record``.

        Raises:
            ValueError: If no bucket is configured.
            Exception: If any record could not be saved. Others may have been.
        """
        if not records:
            return
        if not self._bucket_name:
            raise ValueError("Chat messages cannot be saved; set CHAT_MESSAGES_BUCKET.")
        if self._client is None:
            from google.cloud import storage

            self._client = storage.Client()
        bucket = self._client.bucket(self._bucket_name)
        with ThreadPoolExecutor(max_workers=_CONCURRENT_SAVES) as executor:
            # list() raises the first failure.
            list(executor.map(lambda record: self._save_one(bucket, record), records))

    def _save_one(self, bucket, record: dict) -> None:
        key = f"{record['source']}/{record['chat_id']}/{record['message_id']}.json"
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
                    return
                bucket.blob(key).upload_from_string(
                    json.dumps(merged, ensure_ascii=False),
                    content_type="application/json",
                    if_generation_match=generation,
                )
                return
            except (NotFound, PreconditionFailed):
                # Another event of the same message was saved in between.
                if attempt == _SAVE_ATTEMPTS:
                    raise
