import asyncio
import re
import json
from collections.abc import Callable
from datetime import date, datetime, timezone

from backend.common.activity_window import day_start, window_start
from backend.common.constants import (
    MicrosoftChatMessagesChangeType,
    MICROSOFT_CHAT_MESSAGES_INDEX_KEY,
    MICROSOFT_CHAT_MESSAGES_DETAILS_KEY,
    MicrosoftChatMessageAttachmentType,
    MicrosoftChatMessageType,
)
from backend.utils.chat_message_store import message_record


class MicrosoftChatMessageUtil:
    """
    Counts chat messages from Microsoft Graph in Redis and keeps their text in
    the chat message bucket.
    Handles real-time updates and historical data synchronization.
    """

    def __init__(
        self,
        logger,
        redis_client,
        microsoft_service,
        date_time_util,
        retry_utils,
        chat_message_store,
        today: Callable[[], date] | None = None,
    ):
        """
        Initializes the MicrosoftChatMessageUtil with necessary clients and logger.

        Args:
            logger: The logger instance for logging messages.
            redis_client: The Redis client instance.
            microsoft_service: The MicrosoftService instance.
            date_time_util: A DateTimeUtil for date and time operations.
            retry_utils: A RetryUtils for handling retries on transient errors.
            chat_message_store: A ChatMessageStore keeping the message text.
            today: Returns today's UTC date; for tests.
        """
        self.logger = logger
        self.redis_client = redis_client
        self.microsoft_service = microsoft_service
        self.date_time_util = date_time_util
        self.retry_utils = retry_utils
        self.chat_message_store = chat_message_store
        self.today = today or (lambda: datetime.now(timezone.utc).date())

    def _process_attachments(
        self, attachments: list, message_id: str
    ) -> tuple[list, str | None]:
        """
        Processes the attachments of a single chat message to extract file URLs and
        the ID of a message to reply to.

        For each attachment in the message:
        - If it is a file reference, its content URL is collected.
        - If it is a message reference, its ID is captured for replies.
        - Other types are ignored and logged as warnings.

        Args:
            attachments (list): A list of attachment objects. Each attachment object
                                is expected to have 'content_type', 'content_url', and 'id' attributes.
                                Can be None or empty.
            message_id (str): The ID of the current message being processed. Used for logging.

        Returns:
            tuple: A tuple containing:
                - list: A list of content URLs for file attachments. Empty if no valid file attachments exist.
                - str or None: The ID of the message to reply to, if a message reference
                                attachment was found. Otherwise, None.
        """
        if not attachments:
            self.logger.warning(
                "[MicrosoftChatMessageUtil] No attachments found for message %s",
                message_id,
            )
            return [], None

        processed_attachment = []
        reply_to_message_id = None
        for attachment in attachments:
            content_type = attachment.content_type
            if MicrosoftChatMessageAttachmentType.REFERENCE_LINK.value == content_type:
                processed_attachment.append(attachment.content_url)
            elif (
                MicrosoftChatMessageAttachmentType.MESSAGE_REFERENCE.value
                == content_type
            ):
                reply_to_message_id = attachment.id
            else:
                attachment_id = attachment.id
                self.logger.warning(
                    "[MicrosoftChatMessageUtil] Skipped attachment. message_id=%s, attachment_id=%s",
                    message_id,
                    attachment_id,
                )
        return processed_attachment, reply_to_message_id

    def _handle_deleted_message(
        self, message_id: str, sender_ldap: str, score: float, pipeline
    ) -> None:
        """
        Processes a deleted message by removing it from the 'created' index
        and adding it to the 'deleted' index in Redis.

        Args:
            message_id (str): The unique identifier of the message that has been deleted.
            sender_ldap (str): The LDAP identifier of the sender associated with the message.
                            This is used to construct Redis keys.
            score (float): The score associated with the message, which is its creation timestamp.
                    This score is preserved when moving the message to the deleted index.
            pipeline: A Redis pipeline object used for efficient batch operations.
                    Expected to have `zrem` and `zadd` methods.

        Raises:
            ValueError: If `message_id`, `sender_ldap`, `score`, or `pipeline` is
                        None or empty/invalid.
        """
        if not message_id:
            self.logger.error(
                "[MicrosoftChatMessageUtil] Input validation failed: message_id is None."
            )
            raise ValueError("message_id is required.")
        if not sender_ldap:
            self.logger.error(
                "[MicrosoftChatMessageUtil] Input validation failed: sender_ldap is empty."
            )
            raise ValueError("sender_ldap is required.")
        if not score:
            self.logger.error(
                "[MicrosoftChatMessageUtil] Input validation failed: score is empty."
            )
            raise ValueError("Sorted Set score is required.")
        if not pipeline:
            self.logger.error(
                "[MicrosoftChatMessageUtil] Input validation failed: pipeline object is None."
            )
            raise ValueError("Redis pipeline object is required.")

        created_index_redis_key = MICROSOFT_CHAT_MESSAGES_INDEX_KEY.format(
            message_status=MicrosoftChatMessagesChangeType.CREATED.value,
            sender_ldap=sender_ldap,
        )
        deleted_index_redis_key = MICROSOFT_CHAT_MESSAGES_INDEX_KEY.format(
            message_status=MicrosoftChatMessagesChangeType.DELETED.value,
            sender_ldap=sender_ldap,
        )

        pipeline.zrem(created_index_redis_key, message_id)
        self.logger.debug(
            "[MicrosoftChatMessageUtil] Added ZREM command for %s from %s to pipeline.",
            message_id,
            created_index_redis_key,
        )

        pipeline.zadd(deleted_index_redis_key, {message_id: score})
        self.logger.debug(
            "[MicrosoftChatMessageUtil] Added ZADD command for %s to %s to pipeline with score %s.",
            message_id,
            deleted_index_redis_key,
            score,
        )

    def _handle_created_messages(self, message, sender_ldap: str, pipeline) -> None:
        """
        Queues a message's index entry, scored by when it was sent.

        Args:
            message: The microsoft.graph.chatMessage object.
                    https://learn.microsoft.com/zh-cn/graph/api/resources/chatmessage?view=graph-rest-1.0
            sender_ldap (str): The LDAP identifier of the message sender.
            pipeline: A Redis pipeline object used for efficient batch operations.

        Raises:
            ValueError: If `message`, `sender_ldap`, or `pipeline` is None or empty.
        """
        if not message:
            self.logger.error(
                "[MicrosoftChatMessageUtil] Input validation failed: message object is None."
            )
            raise ValueError("message object is required.")
        if not sender_ldap:
            self.logger.error(
                "[MicrosoftChatMessageUtil] Input validation failed: sender_ldap is empty."
            )
            raise ValueError("sender_ldap is required.")
        if not pipeline:
            self.logger.error(
                "[MicrosoftChatMessageUtil] Input validation failed: pipeline object is None."
            )
            raise ValueError("Redis pipeline object is required.")

        message_id = message.id
        created_date_time = message.created_date_time
        index_score = created_date_time.timestamp()
        index_redis_key = MICROSOFT_CHAT_MESSAGES_INDEX_KEY.format(
            message_status=MicrosoftChatMessagesChangeType.CREATED.value,
            sender_ldap=sender_ldap,
        )

        pipeline.zadd(index_redis_key, {message_id: index_score})
        self.logger.debug(
            "[MicrosoftChatMessageUtil] Added message %s to %s with score %s",
            message_id,
            index_redis_key,
            index_score,
        )

    def _message_record(
        self,
        message,
        sender_ldap: str,
        chat_id: str,
        is_deleted: bool | None = None,
        stored: dict | None = None,
    ) -> dict:
        """
        A message's record for the chat message bucket.

        Args:
            message: The microsoft.graph.chatMessage object.
            sender_ldap: The LDAP identifier of the message sender.
            chat_id: The Teams chat the message is in.
            is_deleted: True when its sender deleted it, after which Graph no
                    longer gives its text; None to leave the mark as it is.
            stored: The message's details in Redis, which older messages have;
                    the text they hold is kept too.
        """
        stored = stored or {}
        text = list(stored.get("text") or [])
        if not is_deleted:
            text.append({
                "value": message.body.content if message.body else "",
                "create_time": self.date_time_util.format_datetime_to_iso_utc_z(
                    message.last_modified_date_time or message.created_date_time
                ),
            })
        attachment, reply_to = self._process_attachments(
            message.attachments, message.id
        )
        return message_record(
            source="teams",
            chat_id=chat_id,
            message_id=message.id,
            sender=sender_ldap,
            sent_at=self.date_time_util.format_datetime_to_iso_utc_z(
                message.created_date_time
            ),
            text=text,
            is_deleted=is_deleted,
            reply_to=reply_to or stored.get("reply_to"),
            attachment=[*(stored.get("attachment") or []), *attachment],
        )

    def _get_details(self, message_id: str) -> dict | None:
        """A message's details in Redis, or None; only older messages have them."""
        raw = self.redis_client.get(
            MICROSOFT_CHAT_MESSAGES_DETAILS_KEY.format(message_id=message_id)
        )
        return json.loads(raw) if raw else None

    def _handle_update_message(self, message, sender_ldap: str, pipeline) -> None:
        """
        Queues what an updated message changes in the indexes: nothing for an
        edit, a move back to created for an undone deletion. A message in
        neither index is added as created, unless it is already deleted in
        Teams.

        Args:
            message: The microsoft.graph.chatMessage object containing the latest information.
            sender_ldap: The LDAP identifier of the user who sent the message.
            pipeline: A Redis pipeline object for batching Redis commands.

        Raises:
            ValueError: If input parameters are invalid.
        """
        if not message:
            self.logger.error(
                "[MicrosoftChatMessageUtil] Input validation failed: message object is None."
            )
            raise ValueError("message object is required.")
        if not sender_ldap:
            self.logger.error(
                "[MicrosoftChatMessageUtil] Input validation failed: sender_ldap is empty."
            )
            raise ValueError("sender_ldap is required.")
        if not pipeline:
            self.logger.error(
                "[MicrosoftChatMessageUtil] Input validation failed: pipeline object is None."
            )
            raise ValueError("Redis pipeline object is required.")

        message_id = message.id
        created_index_redis_key = MICROSOFT_CHAT_MESSAGES_INDEX_KEY.format(
            message_status=MicrosoftChatMessagesChangeType.CREATED.value,
            sender_ldap=sender_ldap,
        )
        score = self.redis_client.zscore(created_index_redis_key, message_id)
        if not score:
            deleted_index_redis_key = MICROSOFT_CHAT_MESSAGES_INDEX_KEY.format(
                message_status=MicrosoftChatMessagesChangeType.DELETED.value,
                sender_ldap=sender_ldap,
            )

            score = self.redis_client.zscore(deleted_index_redis_key, message_id)
            if not score:
                # Its "created" event never got here (it can be dead-lettered),
                # so no retry could find it. The message was just fetched from
                # Graph, so store it as created rather than lose it.
                if message.deleted_date_time:
                    self.logger.warning(
                        "[MicrosoftChatMessageUtil] Update for unknown message %s from %s, already deleted in Teams; skipping.",
                        message_id,
                        sender_ldap,
                    )
                    return
                self.logger.warning(
                    "[MicrosoftChatMessageUtil] Update for unknown message %s from %s; storing it as created.",
                    message_id,
                    sender_ldap,
                )
                self._handle_created_messages(message, sender_ldap, pipeline)
                return
            self.logger.info(
                "[MicrosoftChatMessageUtil] Undoing deletion for message %s. Moving from DELETED to CREATED index.",
                message_id,
            )

            pipeline.zrem(deleted_index_redis_key, message_id)
            self.logger.debug(
                "[MicrosoftChatMessageUtil] Added ZREM command for %s from %s to pipeline.",
                message_id,
                deleted_index_redis_key,
            )

            pipeline.zadd(created_index_redis_key, {message_id: score})
            self.logger.debug(
                "[MicrosoftChatMessageUtil] Added ZADD command for %s to %s to pipeline with score %s.",
                message_id,
                created_index_redis_key,
                score,
            )

    async def sync_near_real_time_message_to_redis(
        self, change_type: MicrosoftChatMessagesChangeType, resource: str
    ):
        """
        Synchronizes a single chat message update (create, update, or delete) from
        Microsoft Graph notifications to Redis in near real-time, after saving its
        text to the chat message bucket.

        This asynchronous function parses a resource string to extract `chat_id` and `message_id`.
        It then fetches the latest message details from the Microsoft Graph API. Based on the
        `change_type`, it adds the message to the created index, or moves it between that and
        the deleted index. External messages or those with missing
        information are logged and skipped, and so is any change to a message
        sent before the activity window, which Redis no longer keeps.

        Args:
            change_type: The type of change notification received (e.g., 'created', 'updated', 'deleted').
                        Expected values are from `MicrosoftChatMessagesChangeType`.
            resource: A string representing the resource that changed. Expected format is
                    "chats('{chat_id}')/messages('{message_id}')".

        Raises:
            ValueError: If the `resource` string format is invalid, if clients (Graph or Redis)
                        cannot be created, or if Redis data is inconsistent.
            RuntimeError: For unexpected errors during processing or Redis pipeline execution.
        """
        if not MicrosoftChatMessagesChangeType.is_supported(change_type):
            raise ValueError(
                "Invalid Microsoft notification: 'change_type' is empty, None, or unsupported."
            )
        if not resource:
            raise ValueError(
                "Invalid Microsoft notification: 'resource' is empty or None."
            )
        pattern = r"chats\('(.+?)'\)/messages\('(.+?)'\)"
        match = re.match(pattern, resource)
        if match:
            chat_id = match.group(1)
            message_id = match.group(2)
        else:
            raise ValueError("Invalid Microsoft notifiction format.")
        message = await self.microsoft_service.get_message_by_id(chat_id, message_id)
        if MicrosoftChatMessageType.Message != message.message_type:
            self.logger.info(
                "[MicrosoftChatMessageUtil] Skipping message %s: Sent by system.",
                message_id,
            )
            return
        if message.created_date_time < day_start(window_start(self.today())):
            self.logger.info(
                "[MicrosoftChatMessageUtil] Skipping %s message %s: sent before the activity window.",
                change_type,
                message_id,
            )
            return
        pipeline = self.redis_client.pipeline()
        sender_info = message.from_.user if message.from_ else None
        sender_id = sender_info.id if sender_info else None
        if not sender_id:
            self.logger.warning(
                "[MicrosoftChatMessageUtil] Skipping message %s: Sent by bot.",
                message_id,
            )
            return
        sender_ldap = await self.microsoft_service.get_ldap_by_id(sender_id)
        if not sender_ldap:
            self.logger.warning(
                "[MicrosoftChatMessageUtil] Skipping message %s: Sent by external account.",
                message_id,
            )
            return
        if message.deleted_date_time:
            # Notifications can arrive late or twice; a created or updated one
            # for a message already deleted in Teams must not count it again.
            # Undoing a deletion clears deleted_date_time.
            change_type = MicrosoftChatMessagesChangeType.DELETED.value

        # A created event says nothing about a deletion handled before it; an
        # update is also how an undone deletion arrives.
        is_deleted = {
            MicrosoftChatMessagesChangeType.DELETED.value: True,
            MicrosoftChatMessagesChangeType.UPDATED.value: False,
        }.get(change_type)
        record = self._message_record(
            message,
            sender_ldap,
            chat_id,
            is_deleted=is_deleted,
            stored=self._get_details(message_id),
        )
        # Before the indexes are read: another event of this message may be
        # handled while this waits.
        [kept] = await asyncio.to_thread(self.chat_message_store.save, [record])

        if MicrosoftChatMessagesChangeType.DELETED.value == change_type:
            created_index_redis_key = MICROSOFT_CHAT_MESSAGES_INDEX_KEY.format(
                message_status=MicrosoftChatMessagesChangeType.CREATED.value,
                sender_ldap=sender_ldap,
            )
            score = self.redis_client.zscore(created_index_redis_key, message_id)
            if score:
                self._handle_deleted_message(message_id, sender_ldap, score, pipeline)
            else:
                # Never stored (its "created" event was lost), so there is
                # nothing to delete, and a retry could not change that.
                self.logger.warning(
                    "[MicrosoftChatMessageUtil] Message ID %s not found in created index; nothing to mark as deleted, skipping.",
                    message_id,
                )
                return

        elif MicrosoftChatMessagesChangeType.CREATED.value == change_type:
            if kept["is_deleted"]:
                # The deletion was handled while this was being saved, and found
                # nothing in the indexes to move.
                self.logger.info(
                    "[MicrosoftChatMessageUtil] Created message %s is already deleted; not counting it.",
                    message_id,
                )
                return
            self._handle_created_messages(message, sender_ldap, pipeline)

        else:
            self._handle_update_message(message, sender_ldap, pipeline)

        try:
            self.retry_utils.execute_pipeline(pipeline)
        except Exception as e:
            self.logger.error(
                "[MicrosoftChatMessageUtil] Failed to execute Redis pipeline for near real-time sync message_id=%s: %s",
                message_id,
                e,
                exc_info=True,
            )
            raise RuntimeError(
                f"Failed to execute Redis pipeline for near real-time sync message_id={message_id}."
            ) from e

    def sync_history_chat_messages_to_redis(
        self, messages: list, all_ldaps: dict, chat_id: str
    ) -> tuple[int, int]:
        """
        Synchronizes a list of Microsoft chat messages (history) to Redis, after
        saving their text to the chat message bucket. Blocks on the network.
        This method iterates through a provided list of messages. For each valid,
        non-deleted message, it processes its content, sender information, and attachments.

        It uses the `_handle_created_messages` helper function to add its index
        entry to a Redis pipeline.
        Messages that are marked as deleted, lack sender information, or whose senders
        are not found in the provided LDAP mapping are skipped.

        Args:
            messages: A list of microsoft.graph.chatMessage objects.
            all_ldaps: A dictionary mapping sender Microsoft Graph user IDs to their
                    corresponding LDAP identifiers. This mapping is used to determine the
                    sender's LDAP for storing in Redis.
            chat_id: The Teams chat the messages are in.

        Returns:
            A tuple containing two integers:
            - The total number of messages successfully processed and added to Redis.
            - The total number of messages skipped due to being deleted, missing sender info,
            or not being present in the LDAP mapping.

        Raises:
            ValueError: If the `messages` list or `all_ldaps` dictionary is empty, or if
                        a Redis client cannot be created.
        """
        if not messages:
            self.logger.debug(
                "[MicrosoftChatMessageUtil] No Microsoft chat messages list provided."
            )
            raise ValueError("No Microsoft chat messages list provided.")
        if not all_ldaps:
            self.logger.debug(
                "[MicrosoftChatMessageUtil] No display name LDAP mapping provided."
            )
            raise ValueError("No display name LDAP mapping provided.")

        pipe = self.redis_client.pipeline()
        records = []
        total_processed = 0
        total_skipped = 0
        for message in messages:
            message_id = message.id
            if MicrosoftChatMessageType.Message != message.message_type:
                total_skipped += 1
                self.logger.debug(
                    "[MicrosoftChatMessageUtil] Skipping message %s: Sent by system.",
                    message_id,
                )
                continue
            if message.deleted_date_time:
                total_skipped += 1
                self.logger.debug(
                    "[MicrosoftChatMessageUtil] Message ID %s: Deleted message, skipping.",
                    message.id,
                )
                continue
            sender_info = message.from_.user if message.from_ else None
            sender_id = sender_info.id if sender_info else None
            sender_ldap = all_ldaps.get(sender_id)
            if not sender_ldap:
                total_skipped += 1
                self.logger.debug(
                    "[MicrosoftChatMessageUtil] Message ID %s: Sender ID %s not found in LDAP mapping, sender is not currently in the organization.",
                    message.id,
                    sender_id,
                )
                continue

            self._handle_created_messages(message, sender_ldap, pipe)
            records.append(self._message_record(message, sender_ldap, chat_id))
            total_processed += 1

        self.chat_message_store.save(records)
        self.retry_utils.execute_pipeline(pipe)

        self.logger.debug(
            "[MicrosoftChatMessageUtil] Total %d Microsoft chat messages processed, %d messages skipped.",
            total_processed,
            total_skipped,
        )

        return total_processed, total_skipped
