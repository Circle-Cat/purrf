import json
from unittest import TestCase, main
from unittest.mock import Mock
from datetime import datetime, timedelta

from backend.utils.google_chat_message_utils import (
    GoogleChatMessagesUtils,
)
from backend.common.constants import (
    CREATED_GOOGLE_CHAT_MESSAGES_INDEX_KEY,
    DELETED_GOOGLE_CHAT_MESSAGES_INDEX_KEY,
    GoogleChatEventType,
)

TEST_MESSAGE_ID = "test_message"
TEST_MESSAGE_NAME = f"spaces/test_space/messages/{TEST_MESSAGE_ID}"
TEST_USER = {"name": "users/test_user", "type": "HUMAN"}
TEST_THREAD = {"name": "spaces/test_space/threads/test_thread"}
TEST_THREAD_ID = "test_thread"
TEST_SPACE = {"name": "spaces/test_space"}
TEST_SPACE_ID = "test_space"
TEST_ATTACHMENT = [
    {
        "name": f"{TEST_MESSAGE_NAME}/attachments/1",
        "contentName": "test_doc.pdf",
        "contentType": "application/pdf",
        "driveDataRef": {"driveFileId": "123456"},
        "source": "DRIVE_FILE",
    }
]
TEST_MESSAGE_TEXT = "Hello, World!"
TEST_TIME = datetime.utcnow().isoformat() + "Z"
TEST_EDITED_TEXT = "Hello again!"
TEST_EDIT_TIME = (datetime.utcnow() + timedelta(minutes=5)).isoformat() + "Z"
TEST_SENDER_LDAP = "sender_name"

TEST_MOCK_LDAP_MAPPING = {TEST_USER["name"]: TEST_SENDER_LDAP}


TEST_MOCK_CREATED_MESSAGE_PAYLOAD = {
    "message": {
        "name": TEST_MESSAGE_NAME,
        "sender": TEST_USER,
        "createTime": TEST_TIME,
        "text": TEST_MESSAGE_TEXT,
        "thread": TEST_THREAD,
        "space": TEST_SPACE,
        "attachment": TEST_ATTACHMENT,
    }
}

TEST_MOCK_UPDATED_MESSAGE_PAYLOAD = {
    "message": {
        **TEST_MOCK_CREATED_MESSAGE_PAYLOAD["message"],
        "text": TEST_EDITED_TEXT,
        "lastUpdateTime": TEST_EDIT_TIME,
    }
}

TEST_MOCK_DELETED_MESSAGE_PAYLOAD = {
    "message": {
        "name": TEST_MESSAGE_NAME,
        "createTime": TEST_TIME,
    }
}


def stored_details(deleted=False, **older):
    """What Redis holds of a message; ``older`` is what older ones also have."""
    return json.dumps({
        "sender": TEST_SENDER_LDAP,
        "thread_id": TEST_THREAD_ID,
        "is_deleted": deleted,
        **older,
    })


TEST_STORED_MESSAGE = stored_details()
TEST_STORED_DELETED_MESSAGE = stored_details(deleted=True)
TEST_OLDER_TEXT = [{"value": TEST_MESSAGE_TEXT, "createTime": TEST_TIME}]


def bucket_record(**changes):
    return {
        "source": "google",
        "chat_id": TEST_SPACE_ID,
        "message_id": TEST_MESSAGE_ID,
        "sender": TEST_SENDER_LDAP,
        "sent_at": TEST_TIME,
        "text": [{"value": TEST_MESSAGE_TEXT, "create_time": TEST_TIME}],
        "is_deleted": False,
        "thread_id": TEST_THREAD_ID,
        "reply_to": None,
        "attachment": TEST_ATTACHMENT,
        **changes,
    }


CREATED_INDEX_KEY_FORMAT = CREATED_GOOGLE_CHAT_MESSAGES_INDEX_KEY
DELETED_INDEX_KEY_FORMAT = DELETED_GOOGLE_CHAT_MESSAGES_INDEX_KEY

TEST_INDEX_REDIS_KEY = CREATED_INDEX_KEY_FORMAT.format(
    space_id=TEST_SPACE_ID, sender_ldap=TEST_SENDER_LDAP
)
TEST_DELETED_INDEX_REDIS_KEY = DELETED_INDEX_KEY_FORMAT.format(
    space_id=TEST_SPACE_ID, sender_ldap=TEST_SENDER_LDAP
)

REDIS_MEMBER = TEST_MESSAGE_ID
TEST_SCORE = datetime.fromisoformat(TEST_TIME.replace("Z", "+00:00")).timestamp()


class TestGoogleChatMessagesUtils(TestCase):
    def setUp(self):
        # Mocks
        self.mock_logger = Mock()
        self.mock_redis = Mock()
        self.mock_pipe = Mock()
        self.mock_redis.pipeline.return_value = self.mock_pipe
        # Nothing stored for the message and no early deletion, unless a test
        # says otherwise.
        self.mock_redis.mget.return_value = [None, None]

        self.mock_retry = Mock()
        # make retry run the pipeline it receives
        self.mock_retry.execute_pipeline.side_effect = (
            lambda pipeline: pipeline.execute()
        )

        # Records what reached Redis by the time the text was saved.
        self.mock_store = Mock()
        self.redis_written_before_save = None

        def save(records):
            self.redis_written_before_save = self.mock_pipe.execute.called

        self.mock_store.save.side_effect = save

        # System under test
        self.utils = GoogleChatMessagesUtils(
            logger=self.mock_logger,
            redis_client=self.mock_redis,
            retry_utils=self.mock_retry,
            chat_message_store=self.mock_store,
        )

    def saved_record(self):
        self.mock_store.save.assert_called_once()
        self.assertFalse(self.redis_written_before_save)
        (records,), _ = self.mock_store.save.call_args
        self.assertEqual(len(records), 1)
        return records[0]

    def test_store_created_messages_success(self):
        self.utils.store_messages(
            ldaps_dict=TEST_MOCK_LDAP_MAPPING,
            batch_messages=[TEST_MOCK_CREATED_MESSAGE_PAYLOAD],
            message_type=GoogleChatEventType.CREATED,
        )

        self.mock_redis.pipeline.assert_called_once()
        self.mock_redis.mget.assert_called_once_with([
            TEST_MESSAGE_NAME,
            f"google:chat:deleted_early:{TEST_MESSAGE_NAME}",
        ])
        self.mock_pipe.zadd.assert_called_once_with(
            TEST_INDEX_REDIS_KEY, {REDIS_MEMBER: TEST_SCORE}
        )
        self.mock_pipe.set.assert_called_once_with(
            TEST_MESSAGE_NAME, TEST_STORED_MESSAGE, nx=True
        )
        self.mock_retry.execute_pipeline.assert_called_once_with(self.mock_pipe)
        self.mock_pipe.execute.assert_called_once()
        self.mock_logger.debug.assert_any_call(
            "ZADD %s {%s: %s}", TEST_INDEX_REDIS_KEY, REDIS_MEMBER, TEST_SCORE
        )
        self.mock_logger.debug.assert_any_call("SET %s created", TEST_MESSAGE_NAME)
        self.assertEqual(self.saved_record(), bucket_record())

    def test_store_updated_messages_success(self):
        self.mock_redis.get.return_value = TEST_STORED_MESSAGE

        self.utils.store_messages(
            ldaps_dict={},  # ldaps_dict is not needed for updates
            batch_messages=[TEST_MOCK_UPDATED_MESSAGE_PAYLOAD],
            message_type=GoogleChatEventType.UPDATED,
        )

        self.assertEqual(
            self.saved_record(),
            bucket_record(
                sent_at=None,
                text=[{"value": TEST_EDITED_TEXT, "create_time": TEST_EDIT_TIME}],
                attachment=[],
            ),
        )
        self.mock_pipe.set.assert_not_called()
        self.mock_pipe.zadd.assert_not_called()

    def test_edit_of_an_older_message_saves_the_text_redis_holds_first(self):
        self.mock_redis.get.return_value = stored_details(
            text=TEST_OLDER_TEXT, attachment=TEST_ATTACHMENT
        )

        self.utils.store_messages(
            ldaps_dict={},
            batch_messages=[TEST_MOCK_UPDATED_MESSAGE_PAYLOAD],
            message_type=GoogleChatEventType.UPDATED,
        )

        self.assertEqual(
            self.saved_record(),
            bucket_record(
                text=[
                    {"value": TEST_MESSAGE_TEXT, "create_time": TEST_TIME},
                    {"value": TEST_EDITED_TEXT, "create_time": TEST_EDIT_TIME},
                ]
            ),
        )
        self.mock_pipe.set.assert_not_called()

    def test_store_deleted_messages_success(self):
        self.mock_redis.get.return_value = TEST_STORED_MESSAGE
        self.mock_redis.zscore.return_value = TEST_SCORE

        self.utils.store_messages(
            ldaps_dict={},  # ldaps_dict is not needed for deletes
            batch_messages=[TEST_MOCK_DELETED_MESSAGE_PAYLOAD],
            message_type=GoogleChatEventType.DELETED,
        )

        self.mock_redis.get.assert_called_once_with(TEST_MESSAGE_NAME)
        self.mock_redis.zscore.assert_called_once_with(
            TEST_INDEX_REDIS_KEY, REDIS_MEMBER
        )
        self.mock_pipe.set.assert_called_once_with(
            TEST_MESSAGE_NAME, TEST_STORED_DELETED_MESSAGE
        )
        self.mock_pipe.zrem.assert_called_once_with(TEST_INDEX_REDIS_KEY, REDIS_MEMBER)
        self.mock_pipe.zadd.assert_called_once_with(
            TEST_DELETED_INDEX_REDIS_KEY, {REDIS_MEMBER: float(TEST_SCORE)}
        )
        saved = self.saved_record()
        self.assertTrue(saved["is_deleted"])
        self.assertEqual(saved["text"], [])

    def test_deletion_of_an_older_message_saves_the_text_redis_holds(self):
        self.mock_redis.get.return_value = stored_details(text=TEST_OLDER_TEXT)
        self.mock_redis.zscore.return_value = TEST_SCORE

        self.utils.store_messages(
            ldaps_dict={},
            batch_messages=[TEST_MOCK_DELETED_MESSAGE_PAYLOAD],
            message_type=GoogleChatEventType.DELETED,
        )

        self.assertEqual(
            self.saved_record(), bucket_record(is_deleted=True, attachment=[])
        )
        self.mock_retry.execute_pipeline.assert_called_once_with(self.mock_pipe)
        self.mock_pipe.execute.assert_called_once()

    def test_text_that_cannot_be_saved_leaves_redis_untouched(self):
        self.mock_store.save.side_effect = RuntimeError("GCS is down")

        with self.assertRaises(RuntimeError):
            self.utils.store_messages(
                ldaps_dict=TEST_MOCK_LDAP_MAPPING,
                batch_messages=[TEST_MOCK_CREATED_MESSAGE_PAYLOAD],
                message_type=GoogleChatEventType.CREATED,
            )

        self.mock_pipe.execute.assert_not_called()

    def test_store_updated_message_does_not_exist(self):
        self.mock_redis.get.return_value = None

        self.utils.store_messages(
            ldaps_dict={},
            batch_messages=[TEST_MOCK_UPDATED_MESSAGE_PAYLOAD],
            message_type=GoogleChatEventType.UPDATED,
        )

        self.mock_redis.get.assert_called_once_with(TEST_MESSAGE_NAME)
        self.mock_pipe.set.assert_not_called()
        self.mock_pipe.execute.assert_called_once()
        self.mock_retry.execute_pipeline.assert_called_once_with(self.mock_pipe)

    def test_store_deleted_message_does_not_exist(self):
        self.mock_redis.get.return_value = None

        self.utils.store_messages(
            ldaps_dict={},
            batch_messages=[TEST_MOCK_DELETED_MESSAGE_PAYLOAD],
            message_type=GoogleChatEventType.DELETED,
        )

        self.mock_redis.get.assert_called_once_with(TEST_MESSAGE_NAME)
        self.mock_pipe.zrem.assert_not_called()
        self.mock_pipe.set.assert_called_once_with(
            f"google:chat:deleted_early:{TEST_MESSAGE_NAME}",
            "1",
            ex=timedelta(days=7),
        )
        self.mock_pipe.zadd.assert_not_called()
        self.mock_pipe.execute.assert_called_once()
        self.mock_retry.execute_pipeline.assert_called_once_with(self.mock_pipe)

    def test_created_after_its_deletion_arrived_first_is_not_stored(self):
        """bob sends a message and deletes it; the deletion is delivered
        first and finds nothing stored, then the created event arrives."""
        self.mock_redis.mget.return_value = [None, "1"]

        self.utils.store_messages(
            ldaps_dict=TEST_MOCK_LDAP_MAPPING,
            batch_messages=[TEST_MOCK_CREATED_MESSAGE_PAYLOAD],
            message_type=GoogleChatEventType.CREATED,
        )

        self.mock_pipe.zadd.assert_not_called()
        self.mock_pipe.set.assert_not_called()

    def test_created_redelivered_after_the_deletion_is_not_stored_again(self):
        """Created and deleted were handled in order; Pub/Sub then delivers
        the created event again."""
        self.mock_redis.mget.return_value = [TEST_STORED_DELETED_MESSAGE, None]

        self.utils.store_messages(
            ldaps_dict=TEST_MOCK_LDAP_MAPPING,
            batch_messages=[TEST_MOCK_CREATED_MESSAGE_PAYLOAD],
            message_type=GoogleChatEventType.CREATED,
        )

        self.mock_pipe.zadd.assert_not_called()
        self.mock_pipe.set.assert_not_called()

    def test_created_redelivered_before_any_deletion_is_stored_again(self):
        self.mock_redis.mget.return_value = [TEST_STORED_MESSAGE, None]

        self.utils.store_messages(
            ldaps_dict=TEST_MOCK_LDAP_MAPPING,
            batch_messages=[TEST_MOCK_CREATED_MESSAGE_PAYLOAD],
            message_type=GoogleChatEventType.CREATED,
        )

        self.mock_pipe.zadd.assert_called_once_with(
            TEST_INDEX_REDIS_KEY, {REDIS_MEMBER: TEST_SCORE}
        )

    def test_store_deleted_message_already_deleted(self):
        self.mock_redis.get.return_value = (
            TEST_STORED_DELETED_MESSAGE  # Message is already deleted
        )
        self.mock_redis.zscore.return_value = TEST_SCORE  # zscore might or might not be called, depending on internal logic. If not, it's fine.

        self.utils.store_messages(
            ldaps_dict={},
            batch_messages=[TEST_MOCK_DELETED_MESSAGE_PAYLOAD],
            message_type=GoogleChatEventType.DELETED,
        )

        self.mock_redis.get.assert_called_once_with(TEST_MESSAGE_NAME)
        self.mock_redis.zscore.assert_not_called()  # Should not call zscore if already deleted
        self.mock_pipe.set.assert_not_called()
        self.mock_pipe.zrem.assert_not_called()
        self.mock_pipe.zadd.assert_not_called()
        self.mock_pipe.execute.assert_called_once()  # Pipeline execute will still be called
        self.mock_retry.execute_pipeline.assert_called_once_with(self.mock_pipe)

    def test_store_created_message_invalid_format(self):
        invalid_payload = {"message": {"sender": TEST_USER}}
        with self.assertRaises(ValueError):
            self.utils.store_messages(
                ldaps_dict=TEST_MOCK_LDAP_MAPPING,
                batch_messages=[invalid_payload],
                message_type=GoogleChatEventType.CREATED,
            )

        self.mock_pipe.zadd.assert_not_called()
        self.mock_pipe.set.assert_not_called()
        self.mock_pipe.execute.assert_not_called()

    def test_store_created_message_without_sender_ldap(self):
        missing_ldap_mapping = {
            "users/some_other_user": "some_ldap"
        }  # TEST_USER["name"] is not in this dict
        self.utils.store_messages(
            ldaps_dict=missing_ldap_mapping,
            batch_messages=[TEST_MOCK_CREATED_MESSAGE_PAYLOAD],
            message_type=GoogleChatEventType.CREATED,
        )

        self.mock_pipe.zadd.assert_not_called()
        self.mock_pipe.set.assert_not_called()
        self.mock_pipe.execute.assert_called_once()
        self.mock_retry.execute_pipeline.assert_called_once_with(self.mock_pipe)

    def test_sync_batch_created_messages(self):
        # sync_batch_created_messages expects raw message data, not the "message" wrapper
        raw_message_data = TEST_MOCK_CREATED_MESSAGE_PAYLOAD["message"]

        self.utils.sync_batch_created_messages(
            [raw_message_data, raw_message_data],  # Two identical messages
            {
                "test_user": TEST_SENDER_LDAP
            },  # ldap_mapping should map 'test_user' (from sender_id) to TEST_SENDER_LDAP
        )

        self.mock_redis.pipeline.assert_called_once()
        self.assertEqual(self.mock_pipe.zadd.call_count, 2)
        self.assertEqual(self.mock_pipe.set.call_count, 2)
        (records,), _ = self.mock_store.save.call_args
        self.assertEqual(len(records), 2)
        self.assertFalse(self.redis_written_before_save)
        self.mock_retry.execute_pipeline.assert_called_once_with(self.mock_pipe)
        self.mock_pipe.execute.assert_called_once()

    def test_sync_batch_created_messages_pipeline_failure(self):
        self.mock_pipe.execute.side_effect = Exception("Redis is down")
        raw_message_data = TEST_MOCK_CREATED_MESSAGE_PAYLOAD["message"]

        with self.assertRaises(RuntimeError):
            self.utils.sync_batch_created_messages(
                [raw_message_data, raw_message_data],
                {
                    "test_user": TEST_SENDER_LDAP
                },  # ldap_mapping should map 'test_user' (from sender_id) to TEST_SENDER_LDAP
            )

        self.mock_pipe.execute.assert_called_once()

    def test_sync_batch_created_messages_with_invalid_params(self):
        # Test cases where ldaps_dict is missing or messages_list is empty/None
        invalid_cases = [
            ([], {"test_user": TEST_SENDER_LDAP}),  # Empty messages_list
            ([TEST_MOCK_CREATED_MESSAGE_PAYLOAD["message"]], {}),  # Empty ldaps_dict
            ([TEST_MOCK_CREATED_MESSAGE_PAYLOAD["message"]], None),  # None ldaps_dict
            ([], None),  # Both empty
            (None, {"test_user": TEST_SENDER_LDAP}),  # None messages_list
            (None, None),  # Both None
        ]

        for messages, ldap_mapping in invalid_cases:
            with self.assertRaises(ValueError):
                self.utils.sync_batch_created_messages(messages, ldap_mapping)


if __name__ == "__main__":
    main()
