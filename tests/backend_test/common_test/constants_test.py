from types import SimpleNamespace
from unittest import TestCase, main

from backend.common.constants import ldap_from_addresses, ldap_from_email_rows


class TestLdapFromAddresses(TestCase):
    def test_reads_the_local_part_of_the_company_address(self):
        self.assertEqual(
            ldap_from_addresses(["a.person@gmail.com", "alice@circlecat.org"]),
            "alice",
        )

    def test_none_without_a_company_address(self):
        self.assertIsNone(ldap_from_addresses(["alice@gmail.com"]))
        self.assertIsNone(ldap_from_addresses([]))

    def test_ignores_the_microsoft_domain(self):
        self.assertIsNone(ldap_from_addresses(["alice@u.circlecat.org"]))

    def test_same_answer_whatever_the_order(self):
        addresses = ["bob@circlecat.org", "alice@circlecat.org"]
        self.assertEqual(ldap_from_addresses(addresses), "alice")
        self.assertEqual(ldap_from_addresses(addresses[::-1]), "alice")

    def test_the_primary_company_address_wins_over_the_sort(self):
        addresses = ["admin@circlecat.org", "catflirter@circlecat.org"]
        self.assertEqual(
            ldap_from_addresses(addresses, primary="catflirter@circlecat.org"),
            "catflirter",
        )

    def test_a_personal_primary_falls_back_to_the_sort(self):
        addresses = ["bob@circlecat.org", "alice@circlecat.org", "al@gmail.com"]
        self.assertEqual(
            ldap_from_addresses(addresses, primary="al@gmail.com"), "alice"
        )


def _row(email, confirmed=True, primary=False):
    return SimpleNamespace(email=email, otp_confirmed=confirmed, is_primary=primary)


class TestLdapFromEmailRows(TestCase):
    def test_the_confirmed_primary_wins(self):
        rows = [
            _row("admin@circlecat.org"),
            _row("catflirter@circlecat.org", primary=True),
        ]
        self.assertEqual(ldap_from_email_rows(rows), "catflirter")

    def test_an_unconfirmed_address_never_counts(self):
        rows = [
            _row("admin@circlecat.org", confirmed=False, primary=True),
            _row("catflirter@circlecat.org"),
        ]
        self.assertEqual(ldap_from_email_rows(rows), "catflirter")

    def test_none_without_a_confirmed_company_address(self):
        rows = [_row("alice@circlecat.org", confirmed=False), _row("a@gmail.com")]
        self.assertIsNone(ldap_from_email_rows(rows))


if __name__ == "__main__":
    main()
