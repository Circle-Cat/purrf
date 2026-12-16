import json
import threading
from types import SimpleNamespace
from unittest import TestCase, main
from unittest.mock import MagicMock

from google.api_core.exceptions import NotFound, PreconditionFailed

from backend.utils.chat_message_store import (
    ChatMessageStore,
    message_record,
)

KEY = "teams/19:chat@thread.v2/m1.json"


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


def version(value, minute):
    return {"value": value, "create_time": f"2026-12-01T10:{minute:02d}:00Z"}


def teams_message(
    *versions, message_id="m1", is_deleted=False, attachment=(), **fields
):
    return message_record(
        source="teams",
        chat_id="19:chat@thread.v2",
        message_id=message_id,
        sender="alice",
        text=list(versions),
        is_deleted=is_deleted,
        attachment=list(attachment),
        **{"sent_at": "2026-12-01T10:00:00Z", "reply_to": "m0", **fields},
    )


class TestChatMessageStore(TestCase):
    def setUp(self):
        self.bucket = FakeBucket()
        self.client = MagicMock()
        self.client.bucket.return_value = self.bucket
        self.store = ChatMessageStore(
            "purrf-test-chat-messages", storage_client=self.client
        )

    def test_saves_a_new_message_at_its_key(self):
        record = teams_message(version("你好", 0))

        self.store.save([record])

        self.client.bucket.assert_called_once_with("purrf-test-chat-messages")
        self.assertEqual(self.bucket.read(KEY), record)

    def test_saving_the_same_record_again_writes_nothing(self):
        record = teams_message(version("hello", 0))
        self.store.save([record])

        self.store.save([record])

        self.assertEqual(self.bucket.uploads, 1)

    def test_an_edit_keeps_the_earlier_text(self):
        self.store.save([teams_message(version("hello", 0))])

        self.store.save([teams_message(version("hello", 0), version("bye", 5))])

        self.assertEqual(
            self.bucket.read(KEY)["text"], [version("hello", 0), version("bye", 5)]
        )

    def test_a_redelivered_created_event_keeps_the_edits(self):
        self.store.save([teams_message(version("hello", 0), version("bye", 5))])

        self.store.save([teams_message(version("hello", 0))])

        self.assertEqual(
            self.bucket.read(KEY)["text"], [version("hello", 0), version("bye", 5)]
        )

    def test_a_backfill_of_an_edited_message_keeps_the_edits(self):
        """A backfill carries the current text with the time of sending."""
        self.store.save([teams_message(version("hello", 0), version("bye", 5))])

        self.store.save([teams_message(version("bye", 0))])

        self.assertEqual(
            self.bucket.read(KEY)["text"], [version("hello", 0), version("bye", 5)]
        )

    def test_a_backfill_adds_text_from_an_edit_that_was_missed(self):
        self.store.save([teams_message(version("hello", 0))])

        self.store.save([teams_message(version("bye", 0))])

        self.assertEqual(
            self.bucket.read(KEY)["text"], [version("hello", 0), version("bye", 0)]
        )

    def test_an_update_that_changes_no_text_adds_no_version(self):
        self.store.save([teams_message(version("hello", 0))])

        self.store.save([teams_message(version("hello", 0), version("hello", 3))])

        self.assertEqual(self.bucket.read(KEY)["text"], [version("hello", 0)])

    def test_a_deletion_is_marked_and_keeps_the_text(self):
        self.store.save([teams_message(version("hello", 0))])

        self.store.save([teams_message(version("hello", 0), is_deleted=True)])

        saved = self.bucket.read(KEY)
        self.assertTrue(saved["is_deleted"])
        self.assertEqual(saved["text"], [version("hello", 0)])

    def test_undoing_a_deletion_clears_the_mark(self):
        self.store.save([teams_message(version("hello", 0), is_deleted=True)])

        self.store.save([teams_message(version("hello", 0))])

        self.assertFalse(self.bucket.read(KEY)["is_deleted"])

    def test_attachments_are_added_once_each(self):
        self.store.save([teams_message(version("hello", 0), attachment=["a"])])

        self.store.save([teams_message(version("hello", 0), attachment=["a", "b"])])

        self.assertEqual(self.bucket.read(KEY)["attachment"], ["a", "b"])

    def test_two_events_of_one_message_at_the_same_time_both_count(self):
        self.store.save([teams_message(version("hello", 0))])
        other = ChatMessageStore("b", storage_client=self.client)
        self.bucket.before_next_upload = lambda: other.save([
            teams_message(version("second", 5))
        ])

        self.store.save([teams_message(version("third", 6))])

        self.assertEqual(
            self.bucket.read(KEY)["text"],
            [version("hello", 0), version("second", 5), version("third", 6)],
        )

    def test_saves_every_record_of_a_batch(self):
        self.store.save([
            teams_message(version(f"text {i}", 0), message_id=f"m{i}")
            for i in range(25)
        ])

        self.assertEqual(len(self.bucket.objects), 25)

    def test_a_failed_write_is_raised(self):
        self.bucket.blob = MagicMock(side_effect=RuntimeError("GCS is down"))

        with self.assertRaises(RuntimeError):
            self.store.save([teams_message(version("hello", 0))])

    def test_gives_up_when_the_object_keeps_changing(self):
        upload = MagicMock(side_effect=PreconditionFailed("changed"))
        self.bucket.blob = lambda key: SimpleNamespace(upload_from_string=upload)

        with self.assertRaises(PreconditionFailed):
            self.store.save([teams_message(version("hello", 0))])

        self.assertEqual(upload.call_count, 5)

    def test_fields_a_later_event_does_not_know_are_kept(self):
        self.store.save([teams_message(version("hello", 0))])

        self.store.save([teams_message(version("bye", 5), sent_at=None, reply_to=None)])

        saved = self.bucket.read(KEY)
        self.assertEqual(saved["sent_at"], "2026-12-01T10:00:00Z")
        self.assertEqual(saved["reply_to"], "m0")

    def test_without_a_bucket_saving_raises(self):
        store = ChatMessageStore(None, storage_client=self.client)

        with self.assertRaisesRegex(ValueError, "CHAT_MESSAGES_BUCKET"):
            store.save([teams_message(version("hello", 0))])

    def test_no_records_touches_nothing(self):
        self.store.save([])

        self.client.bucket.assert_not_called()


if __name__ == "__main__":
    main()
