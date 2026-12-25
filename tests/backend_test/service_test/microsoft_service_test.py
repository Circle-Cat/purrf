from http import HTTPStatus

from unittest import main, IsolatedAsyncioTestCase
from unittest.mock import MagicMock, AsyncMock, ANY, patch
from tenacity import wait_none

from backend.service.microsoft_service import MicrosoftService
from backend.utils.retry_utils import RetryUtils


def make_mock_user(mail, display_name, account_enabled, user_id=None):
    mock_user = MagicMock()
    mock_user.mail = mail
    mock_user.display_name = display_name
    mock_user.account_enabled = account_enabled
    mock_user.id = user_id
    return mock_user


class MockPageIterator:
    """
    Mock kiota_abstractions.page_iterator.PageIterator.

    For reference on the original implementation, see:
    https://github.com/microsoftgraph/msgraph-sdk-python-core/blob/a33614f802864a8d9ea2b1f6686df4721c88bf93/src/msgraph_core/tasks/page_iterator.py#L124
    """

    def __init__(self, initial_response, request_adapter):
        self.initial_response = initial_response
        self.request_adapter = request_adapter

    async def iterate(self, callback):
        """
        Simulates the asynchronous iteration over one mock data page.

        Args:
            callback (Callable): The function to apply to each item.
                                 It's called with a single item (e.g., a User object)
                                 and typically returns a boolean (though the return
                                 value is ignored in this mock).
        """
        if self.initial_response and self.initial_response.value:
            items = self.initial_response.value
        for item in items:
            callback(item)


class TestMicrosoftService(IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.mock_logger = MagicMock()
        self.mock_graph_client = MagicMock()
        self.mock_retry_utils = MagicMock()

        async def call_through(fn, *args, **kwargs):
            return await fn(*args, **kwargs)

        self.mock_retry_utils.get_async_retry_on_transient = AsyncMock(
            side_effect=call_through
        )
        self.service = MicrosoftService(
            self.mock_logger, self.mock_graph_client, self.mock_retry_utils
        )
        self.chat_id = "test_chat_id"
        self.url = "https://graph.microsoft.com/v1.0/chats/some_chat_id/messages?$skiptoken=abc"
        self.user_id = "test_user_id"
        self.ldap = "alice"
        self.user_mail = "alice@circlecat.org"
        self.message_id = "test_message_id"

    @patch("backend.service.microsoft_service.PageIterator", MockPageIterator)
    async def test_get_all_microsoft_members_success(self):
        member_active = make_mock_user("alice@circlecat.org", "Alice", True)
        member_terminated = make_mock_user("bob@circlecat.org", "Bob", False)

        mock_response = MagicMock()
        mock_response.value = [member_active, member_terminated]

        mock_get_retry_on_transient = AsyncMock(return_value=mock_response)
        self.service.retry_utils.get_async_retry_on_transient = (
            mock_get_retry_on_transient
        )

        result = await self.service.get_all_microsoft_members()

        self.assertEqual(result, [member_active, member_terminated])
        mock_get_retry_on_transient.assert_awaited_once_with(
            self.service.graph_service_client.users.get, request_configuration=ANY
        )

    @patch("backend.service.microsoft_service.PageIterator", MockPageIterator)
    async def test_get_all_microsoft_members_empty_result(self):
        mock_response = MagicMock()
        mock_response.value = []

        mock_get_retry_on_transient = AsyncMock(return_value=mock_response)
        self.service.retry_utils.get_async_retry_on_transient = (
            mock_get_retry_on_transient
        )

        result = await self.service.get_all_microsoft_members()

        self.assertEqual(result, [])
        mock_get_retry_on_transient.assert_awaited_once_with(
            self.service.graph_service_client.users.get, request_configuration=ANY
        )

    async def test_fetch_initial_chat_messages_page_success(self):
        mock_response = MagicMock()
        mock_get_retry_on_transient = AsyncMock(return_value=mock_response)
        self.service.retry_utils.get_async_retry_on_transient = (
            mock_get_retry_on_transient
        )

        result = await self.service.fetch_initial_chat_messages_page(self.chat_id)

        self.assertEqual(result, mock_response)
        self.mock_retry_utils.get_async_retry_on_transient.assert_awaited_once_with(
            self.mock_graph_client.chats.by_chat_id(self.chat_id).messages.get,
            request_configuration=ANY,
        )

    async def test_fetch_initial_chat_messages_page_no_chat_id(self):
        with self.assertRaises(ValueError):
            await self.service.fetch_initial_chat_messages_page("")

    async def test_fetch_chat_messages_by_url_success(self):
        mock_response = MagicMock()
        mock_get_retry_on_transient = AsyncMock(return_value=mock_response)
        self.service.retry_utils.get_async_retry_on_transient = (
            mock_get_retry_on_transient
        )

        result = await self.service.fetch_chat_messages_by_url(self.chat_id, self.url)

        self.assertEqual(result, mock_response)
        self.mock_retry_utils.get_async_retry_on_transient.assert_awaited_once_with(
            self.mock_graph_client.chats.by_chat_id(self.chat_id)
            .messages.with_url(self.url)
            .get
        )

    async def test_fetch_chat_messages_by_url_no_chat_id(self):
        with self.assertRaises(ValueError):
            await self.service.fetch_chat_messages_by_url("", self.url)

    async def test_fetch_chat_messages_by_url_no_url(self):
        with self.assertRaises(ValueError):
            await self.service.fetch_chat_messages_by_url(self.chat_id, "")

    def _graph_user_get(self, **kwargs):
        get = AsyncMock(**kwargs)
        self.mock_graph_client.users.by_user_id.return_value.get = get
        return get

    async def test_get_ldap_by_id_success(self):
        get = self._graph_user_get(return_value=MagicMock(mail=self.user_mail))

        result = await self.service.get_ldap_by_id(self.user_id)

        self.assertEqual(result, self.ldap)
        self.mock_graph_client.users.by_user_id.assert_called_with(self.user_id)
        get.assert_awaited_once_with()

    async def test_get_ldap_by_id_lowercases_the_ldap(self):
        self._graph_user_get(return_value=MagicMock(mail="Alice.Wang@circlecat.org"))

        result = await self.service.get_ldap_by_id(self.user_id)

        self.assertEqual(result, "alice.wang")

    async def test_get_ldap_by_id_user_not_found(self):
        not_found_exception = Exception("User not found")
        setattr(not_found_exception, "response_status_code", HTTPStatus.NOT_FOUND)
        get = self._graph_user_get(side_effect=not_found_exception)

        result = await self.service.get_ldap_by_id(self.user_id)

        self.assertIsNone(result)
        get.assert_awaited_once_with()

    async def test_get_ldap_by_id_invalid_mail_format(self):
        self._graph_user_get(return_value=MagicMock(mail="invalid-email-without-at"))

        result = await self.service.get_ldap_by_id(self.user_id)

        self.assertIsNone(result)

    async def test_get_message_by_id_success(self):
        mock_message = MagicMock()
        mock_get_retry_on_transient = AsyncMock(return_value=mock_message)
        self.service.retry_utils.get_async_retry_on_transient = (
            mock_get_retry_on_transient
        )

        result = await self.service.get_message_by_id(self.chat_id, self.message_id)

        self.assertEqual(result, mock_message)
        mock_get_retry_on_transient.assert_awaited_once_with(
            self.service.graph_service_client.chats.by_chat_id(self.chat_id)
            .messages.by_chat_message_id(self.message_id)
            .get
        )

    async def test_get_message_by_id_no_chat_id(self):
        with self.assertRaises(ValueError):
            await self.service.get_message_by_id("", self.message_id)

        self.mock_retry_utils.get_async_retry_on_transient.assert_not_called()

    async def test_get_message_by_id_no_message_id(self):
        with self.assertRaises(ValueError):
            await self.service.get_message_by_id(self.chat_id, "")

        self.mock_retry_utils.get_async_retry_on_transient.assert_not_called()

    async def test_list_all_id_ldap_mapping_success(self):
        member_active = make_mock_user("alice@circlecat.org", "Alice", True, "id_1")
        member_terminated = make_mock_user("Bob@circlecat.org", "Bob", False, "id_2")

        mock_response = [member_active, member_terminated]

        self.service.get_all_microsoft_members = AsyncMock(return_value=mock_response)

        result = await self.service.list_all_id_ldap_mapping()

        self.assertEqual(result, {"id_1": "alice", "id_2": "bob"})
        self.service.get_all_microsoft_members.assert_awaited_once()

    async def test_get_user_chats_by_user_id_success(self):
        mock_chat = MagicMock()
        mock_response = MagicMock()
        mock_response.value = [mock_chat]
        mock_response.odata_next_link = None

        mock_get_retry_on_transient = AsyncMock(return_value=mock_response)
        self.service.retry_utils.get_async_retry_on_transient = (
            mock_get_retry_on_transient
        )

        result = await self.service.get_user_chats_by_user_id(self.user_id)

        self.assertEqual(result, [mock_chat])
        mock_get_retry_on_transient.assert_awaited_once_with(
            self.service.graph_service_client.users.by_user_id(self.user_id).chats.get
        )

    async def test_get_user_chats_by_user_id_raises_on_empty_user_id(self):
        with self.assertRaises(ValueError):
            await self.service.get_user_chats_by_user_id("")
        self.mock_retry_utils.get_async_retry_on_transient.assert_not_called()

    async def test_list_all_subscriptions_success(self):
        mock_subscription = MagicMock()
        mock_response = MagicMock()
        mock_response.value = [mock_subscription]
        mock_response.odata_next_link = None

        mock_get_retry_on_transient = AsyncMock(return_value=mock_response)
        self.service.retry_utils.get_async_retry_on_transient = (
            mock_get_retry_on_transient
        )

        result = await self.service.list_all_subscriptions()

        self.assertEqual(result, [mock_subscription])
        mock_get_retry_on_transient.assert_awaited_once_with(
            self.service.graph_service_client.subscriptions.get
        )

    async def test_delete_subscription_success(self):
        mock_get_retry_on_transient = AsyncMock()
        self.service.retry_utils.get_async_retry_on_transient = (
            mock_get_retry_on_transient
        )

        await self.service.delete_subscription("sub-id-123")

        mock_get_retry_on_transient.assert_awaited_once_with(
            self.service.graph_service_client.subscriptions.by_subscription_id(
                "sub-id-123"
            ).delete
        )

    async def test_create_subscription_success(self):
        mock_subscription = MagicMock()
        self.mock_graph_client.subscriptions.post = AsyncMock(
            return_value=mock_subscription
        )

        result = await self.service.create_subscription(
            change_type="created,updated",
            notification_url="https://callback.example.com/notify",
            lifecycle_notification_url="https://callback.example.com/lifecycle",
            resource="chats",
            expiration_date_time="2025-12-31T23:59:59Z",
            client_state="random_client_state_123",
        )

        self.assertEqual(result, mock_subscription)
        self.mock_graph_client.subscriptions.post.assert_awaited_once_with(ANY)

    async def test_list_all_groups_success(self):
        mock_groups = [MagicMock(id="group1"), MagicMock(id="group2")]
        mock_response = MagicMock()
        mock_response.value = mock_groups
        mock_response.odata_next_link = None
        mock_get_retry_on_transient = AsyncMock(return_value=mock_response)
        self.service.retry_utils.get_async_retry_on_transient = (
            mock_get_retry_on_transient
        )

        result = await self.service.list_all_groups()

        self.service.retry_utils.get_async_retry_on_transient.assert_awaited_once_with(
            self.service.graph_service_client.groups.get
        )
        self.assertEqual(result, mock_groups)

    async def test_list_all_groups_returns_empty_list(self):
        mock_response = MagicMock()
        mock_response.value = []
        mock_response.odata_next_link = None
        mock_get_retry_on_transient = AsyncMock(return_value=mock_response)
        self.service.retry_utils.get_async_retry_on_transient = (
            mock_get_retry_on_transient
        )

        result = await self.service.list_all_groups()

        self.service.retry_utils.get_async_retry_on_transient.assert_awaited_once_with(
            self.service.graph_service_client.groups.get
        )
        self.assertEqual(result, [])

    async def test_get_group_members_success(self):
        group_id = "test_group_id"
        mock_members = [MagicMock(id="member1"), MagicMock(id="member2")]
        mock_response = MagicMock()
        mock_response.value = mock_members
        mock_response.odata_next_link = None
        mock_get_retry_on_transient = AsyncMock(return_value=mock_response)
        self.service.retry_utils.get_async_retry_on_transient = (
            mock_get_retry_on_transient
        )

        mock_group_request_builder = MagicMock()
        mock_members_request_builder = MagicMock()
        get_method_ref = "get_method_reference"
        mock_members_request_builder.get = get_method_ref
        mock_group_request_builder.members = mock_members_request_builder
        self.service.graph_service_client.groups.by_group_id.return_value = (
            mock_group_request_builder
        )

        result = await self.service.get_group_members(group_id)

        self.service.graph_service_client.groups.by_group_id.assert_called_once_with(
            group_id
        )
        self.service.retry_utils.get_async_retry_on_transient.assert_awaited_once_with(
            get_method_ref
        )
        self.assertEqual(result, mock_members)

    async def test_get_group_members_returns_empty_list(self):
        group_id = "test_group_id"
        mock_response = MagicMock()
        mock_response.value = []
        mock_response.odata_next_link = None
        mock_get_retry_on_transient = AsyncMock(return_value=mock_response)
        self.service.retry_utils.get_async_retry_on_transient = (
            mock_get_retry_on_transient
        )

        mock_group_request_builder = MagicMock()
        mock_members_request_builder = MagicMock()
        get_method_ref = "get_method_reference"
        mock_members_request_builder.get = get_method_ref
        mock_group_request_builder.members = mock_members_request_builder
        self.service.graph_service_client.groups.by_group_id.return_value = (
            mock_group_request_builder
        )

        result = await self.service.get_group_members(group_id)

        self.service.graph_service_client.groups.by_group_id.assert_called_once_with(
            group_id
        )
        self.service.retry_utils.get_async_retry_on_transient.assert_awaited_once_with(
            get_method_ref
        )
        self.assertEqual(result, [])

    async def test_get_group_members_with_empty_group_id_raises_error(self):
        invalid_group_ids = ["", None]

        for group_id in invalid_group_ids:
            with self.subTest(group_id=group_id):
                with self.assertRaises(ValueError):
                    await self.service.get_group_members(group_id)

        self.service.retry_utils.get_async_retry_on_transient.assert_not_called()


class TestMicrosoftServiceRetries(IsolatedAsyncioTestCase):
    """With the real RetryUtils: a failed Graph call is actually tried again."""

    async def asyncSetUp(self):
        patcher = patch(
            "backend.utils.retry_utils.wait_exponential", return_value=wait_none()
        )
        patcher.start()
        self.addCleanup(patcher.stop)
        self.graph = MagicMock()
        self.service = MicrosoftService(MagicMock(), self.graph, RetryUtils())

    async def test_a_failed_call_is_tried_again(self):
        groups = [MagicMock(id="group1")]
        self.graph.groups.get = AsyncMock(
            side_effect=[
                ConnectionError("reset"),
                MagicMock(value=groups, odata_next_link=None),
            ]
        )

        result = await self.service.list_all_groups()

        self.assertEqual(result, groups)
        self.assertEqual(self.graph.groups.get.await_count, 2)

    async def test_a_call_that_keeps_failing_is_tried_three_times(self):
        self.graph.subscriptions.get = AsyncMock(side_effect=ConnectionError("reset"))

        with self.assertRaises(ConnectionError):
            await self.service.list_all_subscriptions()

        self.assertEqual(self.graph.subscriptions.get.await_count, 3)

    async def test_a_missing_user_is_not_retried(self):
        not_found = Exception("User not found")
        not_found.response_status_code = HTTPStatus.NOT_FOUND
        get = AsyncMock(side_effect=not_found)
        self.graph.users.by_user_id.return_value.get = get

        self.assertIsNone(await self.service.get_ldap_by_id("u1"))
        self.assertEqual(get.await_count, 1)

    async def test_a_lookup_that_fails_transiently_is_retried(self):
        get = AsyncMock(
            side_effect=[ConnectionError("reset"), MagicMock(mail="kiln@circlecat.org")]
        )
        self.graph.users.by_user_id.return_value.get = get

        self.assertEqual(await self.service.get_ldap_by_id("u1"), "kiln")
        self.assertEqual(get.await_count, 2)

    async def test_creating_a_subscription_is_not_retried(self):
        self.graph.subscriptions.post = AsyncMock(side_effect=ConnectionError("reset"))

        with self.assertRaises(ConnectionError):
            await self.service.create_subscription(
                change_type="created",
                notification_url="https://callback.example.com/notify",
                lifecycle_notification_url="https://callback.example.com/lifecycle",
                resource="chats",
                expiration_date_time="2025-12-31T23:59:59Z",
                client_state="state",
            )

        self.assertEqual(self.graph.subscriptions.post.await_count, 1)


class TestMicrosoftServicePaging(IsolatedAsyncioTestCase):
    """Collections Graph returns in pages are read to the last page."""

    async def asyncSetUp(self):
        patcher = patch(
            "backend.utils.retry_utils.wait_exponential", return_value=wait_none()
        )
        patcher.start()
        self.addCleanup(patcher.stop)
        self.graph = MagicMock()
        self.service = MicrosoftService(MagicMock(), self.graph, RetryUtils())

    @staticmethod
    def _paged(builder, pages):
        """Serve ``pages`` (lists of items) from ``builder``: the first via
        ``get``, each later one via ``with_url(<next link>).get``."""
        links = [f"https://graph.example/next/{i}" for i in range(1, len(pages))]
        responses = [
            MagicMock(value=items, odata_next_link=links[i] if i < len(links) else None)
            for i, items in enumerate(pages)
        ]
        builder.get = AsyncMock(return_value=responses[0])
        by_link = {
            link: MagicMock(get=AsyncMock(return_value=responses[i + 1]))
            for i, link in enumerate(links)
        }
        builder.with_url = MagicMock(side_effect=lambda url: by_link[url])
        return by_link

    async def test_group_members_are_read_from_every_page(self):
        members = self.graph.groups.by_group_id.return_value.members
        self._paged(
            members, [[MagicMock(id="m1"), MagicMock(id="m2")], [MagicMock(id="m3")]]
        )

        result = await self.service.get_group_members("g1")

        self.assertEqual([m.id for m in result], ["m1", "m2", "m3"])

    async def test_groups_are_read_from_every_page(self):
        self._paged(
            self.graph.groups,
            [[MagicMock(id="g1")], [MagicMock(id="g2")], [MagicMock(id="g3")]],
        )

        result = await self.service.list_all_groups()

        self.assertEqual([g.id for g in result], ["g1", "g2", "g3"])

    async def test_user_chats_are_read_from_every_page(self):
        chats = self.graph.users.by_user_id.return_value.chats
        self._paged(chats, [[MagicMock(id="c1")], [MagicMock(id="c2")]])

        result = await self.service.get_user_chats_by_user_id("u1")

        self.assertEqual([c.id for c in result], ["c1", "c2"])

    async def test_subscriptions_are_read_from_every_page(self):
        self._paged(
            self.graph.subscriptions, [[MagicMock(id="s1")], [MagicMock(id="s2")]]
        )

        result = await self.service.list_all_subscriptions()

        self.assertEqual([s.id for s in result], ["s1", "s2"])

    async def test_a_later_page_that_fails_transiently_is_retried(self):
        by_link = self._paged(
            self.graph.groups, [[MagicMock(id="g1")], [MagicMock(id="g2")]]
        )
        later = next(iter(by_link.values()))
        page_two = later.get.return_value
        later.get = AsyncMock(side_effect=[ConnectionError("reset"), page_two])

        result = await self.service.list_all_groups()

        self.assertEqual([g.id for g in result], ["g1", "g2"])
        self.assertEqual(later.get.await_count, 2)


if __name__ == "__main__":
    main()
