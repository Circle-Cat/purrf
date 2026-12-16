from types import SimpleNamespace
from unittest import TestCase, main
from unittest.mock import MagicMock

from google.api_core.exceptions import PreconditionFailed

from backend.utils.chat_message_store import (
    ChatMessageStore,
    message_record,
)
from tests.backend_test.utils_test.chat_fakes import FakeBucket

KEY = "teams/19:chat@thread.v2/m1.json"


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

        kept = self.store.save([record])

        self.assertEqual(kept, [record])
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

    def test_text_seen_again_after_an_edit_stays_in_its_place(self):
        """alice's message gets a reaction, then an edit, then is deleted; the
        last two events carry every version Redis holds."""
        before = [version("hello", 0), version("hello", 1)]
        self.store.save([teams_message(*before)])
        self.store.save([teams_message(*before, version("bye", 2))])

        self.store.save([teams_message(*before, is_deleted=True)])

        self.assertEqual(self.bucket.read(KEY)["text"], [*before, version("bye", 2)])

    def test_edits_arriving_out_of_order_are_sorted(self):
        """hello -> bye -> hello, with the last edit delivered first."""
        self.store.save([teams_message(version("hello", 0))])
        self.store.save([teams_message(version("hello", 2))])

        self.store.save([teams_message(version("bye", 1))])

        self.assertEqual(
            self.bucket.read(KEY)["text"],
            [version("hello", 0), version("bye", 1), version("hello", 2)],
        )

    def test_times_are_compared_as_times(self):
        whole = {"value": "a", "create_time": "2026-12-01T10:00:00Z"}
        fraction = {"value": "b", "create_time": "2026-12-01T10:00:00.5Z"}
        same_as_whole = {"value": "a", "create_time": "2026-12-01T10:00:00.000Z"}

        self.store.save([teams_message(fraction, same_as_whole)])
        self.store.save([teams_message(whole)])

        self.assertEqual(
            [text["value"] for text in self.bucket.read(KEY)["text"]], ["a", "b"]
        )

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

    def test_an_event_that_says_nothing_of_deletion_keeps_the_mark(self):
        self.store.save([teams_message(version("hello", 0), is_deleted=True)])

        self.store.save([teams_message(version("bye", 5), is_deleted=None)])

        self.assertTrue(self.bucket.read(KEY)["is_deleted"])

    def test_one_message_twice_in_a_batch(self):
        self.store.save([teams_message(version(f"text {i}", i)) for i in range(20)])

        self.assertEqual(
            self.bucket.read(KEY)["text"], [version(f"text {i}", i) for i in range(20)]
        )

    def test_text_that_is_not_valid_unicode_is_saved(self):
        self.store.save([teams_message(version("half \ud83d", 0))])

        self.assertEqual(self.bucket.read(KEY)["text"], [version("half \ud83d", 0)])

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
