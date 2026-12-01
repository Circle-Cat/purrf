import unittest
from datetime import date, datetime, timedelta, timezone

from backend.code_activity.github_counting import (
    PullRecord,
    count_weeks,
    open_pull_counts,
    pull_record,
    recent_weeks,
    week_start,
)
from backend.common.github_client import Activity, Actor, PullActivity
from backend.repository.code_weekly_stats_repository import CodeWeekCounts

UTC = timezone.utc
AUTHOR = Actor(146617342, "Yanpei-Wang", False)
REVIEWER = Actor(189329286, "wy0464", False)
OTHER = Actor(203829070, "missying112", False)
BOT = Actor(293028553, "purrf-bot", True)
# Mondays.
W1 = date(2026, 11, 2)
W2 = date(2026, 11, 9)


def _at(day: int, hour: int = 12) -> datetime:
    return datetime(2026, 11, day, hour, tzinfo=UTC)


def _record(
    number=1,
    additions=10,
    merged_at=None,
    closed_at=None,
    reviewers=None,
    repo="purrf",
):
    return PullRecord(
        repo=repo,
        number=number,
        author_id=AUTHOR.id,
        additions=additions,
        merged_at=merged_at,
        closed_at=closed_at,
        reviewers=reviewers or {},
    )


def _pull(
    number=1,
    author=AUTHOR,
    state="MERGED",
    is_draft=False,
    additions=10,
    merged_at=None,
    closed_at=None,
    reviews=(),
    comments=(),
):
    return PullActivity(
        number=number,
        state=state,
        is_draft=is_draft,
        additions=additions,
        merged_at=merged_at,
        closed_at=closed_at,
        updated_at=_at(20),
        author=author,
        reviews=list(reviews),
        comments=list(comments),
    )


class TestPullRecord(unittest.TestCase):
    def test_keeps_each_persons_first_review_or_comment(self):
        record = pull_record(
            "purrf",
            _pull(
                reviews=[Activity(_at(5), REVIEWER), Activity(_at(3), OTHER)],
                comments=[Activity(_at(4), REVIEWER), Activity(_at(6), OTHER)],
            ),
        )

        self.assertEqual(record.reviewers, {REVIEWER.id: _at(4), OTHER.id: _at(3)})

    def test_leaves_out_the_author_bots_and_deleted_accounts(self):
        record = pull_record(
            "purrf",
            _pull(
                reviews=[Activity(_at(5), AUTHOR), Activity(_at(5), BOT)],
                comments=[
                    Activity(_at(5), None),
                    Activity(_at(5), Actor(None, "ghost", False)),
                ],
            ),
        )

        self.assertEqual(record.reviewers, {})

    def test_a_bot_author_counts_as_no_author(self):
        record = pull_record(
            "purrf", _pull(author=BOT, reviews=[Activity(_at(5), REVIEWER)])
        )

        self.assertIsNone(record.author_id)
        self.assertEqual(record.reviewers, {REVIEWER.id: _at(5)})

    def test_json_round_trip(self):
        record = _record(7, 42, _at(5), _at(5), {REVIEWER.id: _at(4)})

        self.assertEqual(
            PullRecord.model_validate_json(record.model_dump_json()), record
        )


class TestWeeks(unittest.TestCase):
    def test_week_start_is_the_utc_monday(self):
        self.assertEqual(week_start(datetime(2026, 11, 2, 0, 0, tzinfo=UTC)), W1)
        self.assertEqual(week_start(datetime(2026, 11, 8, 23, 59, tzinfo=UTC)), W1)
        self.assertEqual(week_start(datetime(2026, 11, 9, 0, 0, tzinfo=UTC)), W2)

    def test_week_start_converts_to_utc_first(self):
        # Monday 02:00 in Beijing is still Sunday in UTC.
        beijing_monday = datetime(
            2026, 11, 9, 2, 0, tzinfo=timezone(timedelta(hours=8))
        )
        self.assertEqual(week_start(beijing_monday), W1)

    def test_recent_weeks_ends_with_the_current_week(self):
        weeks = recent_weeks(_at(11), 12)

        self.assertEqual(len(weeks), 12)
        self.assertEqual(max(weeks), W2)
        self.assertEqual(min(weeks), W2 - timedelta(weeks=11))


class TestCountWeeks(unittest.TestCase):
    def test_merged_counts_merge_and_lines_for_the_author(self):
        record = _record(1, 42, _at(3), _at(3))

        self.assertEqual(
            count_weeks([record], None),
            [CodeWeekCounts(str(AUTHOR.id), "purrf", W1, merged=1, loc_merged=42)],
        )

    def test_closed_without_merging_counts_as_closed_only(self):
        record = _record(1, 42, closed_at=_at(3))

        self.assertEqual(
            count_weeks([record], None),
            [CodeWeekCounts(str(AUTHOR.id), "purrf", W1, closed=1)],
        )

    def test_open_pull_counts_nothing_for_its_author(self):
        record = _record(1, 42)

        self.assertEqual(count_weeks([record], None), [])

    def test_review_counts_in_the_week_of_the_first_one(self):
        record = _record(1, 10, _at(10), _at(10), {REVIEWER.id: _at(4)})

        self.assertEqual(
            count_weeks([record], None),
            [
                CodeWeekCounts(str(AUTHOR.id), "purrf", W2, merged=1, loc_merged=10),
                CodeWeekCounts(str(REVIEWER.id), "purrf", W1, reviewed=1),
            ],
        )

    def test_adds_up_per_account_repo_and_week(self):
        records = [
            _record(1, 10, _at(3), _at(3)),
            _record(2, 5, _at(4), _at(4)),
            _record(3, 1, _at(4), _at(4), repo="admin"),
        ]

        self.assertEqual(
            count_weeks(records, None),
            [
                CodeWeekCounts(str(AUTHOR.id), "admin", W1, merged=1, loc_merged=1),
                CodeWeekCounts(str(AUTHOR.id), "purrf", W1, merged=2, loc_merged=15),
            ],
        )

    def test_only_the_given_weeks_count(self):
        record = _record(1, 10, _at(10), _at(10), {REVIEWER.id: _at(4)})

        self.assertEqual(
            count_weeks([record], {W2}),
            [CodeWeekCounts(str(AUTHOR.id), "purrf", W2, merged=1, loc_merged=10)],
        )


class TestOpenPullCounts(unittest.TestCase):
    def test_counts_open_non_draft_pulls_by_people(self):
        pulls = [
            _pull(1, state="OPEN"),
            _pull(2, state="OPEN"),
            _pull(3, state="OPEN", is_draft=True),
            _pull(4, state="MERGED"),
            _pull(5, state="OPEN", author=BOT),
            _pull(6, state="OPEN", author=None),
            _pull(7, state="OPEN", author=OTHER),
        ]

        self.assertEqual(open_pull_counts(pulls), {AUTHOR.id: 2, OTHER.id: 1})


if __name__ == "__main__":
    unittest.main()
