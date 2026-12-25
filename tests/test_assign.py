"""Control, ties and the email come from hashes of the customer ID, so nothing else can move a customer (D134)."""

import hashlib

import numpy as np
import pytest

from uplift_targeting.serve.assign import MENS, WOMENS, check_campaign_id, check_ids, emails, in_control, tie_key

IDS = [str(i) for i in range(64_000)]


def test_the_control_group_is_the_briefs():
    control = np.flatnonzero(in_control(IDS, 0.10))
    assert control.size == 6_320
    assert control[:6].tolist() == [1, 4, 29, 64, 85, 111]


def test_the_hash_is_the_written_rule():
    """Computed here a second way, from the rule in the brief: hex digits instead of bytes."""

    def by_hand(salt, i):
        return int(hashlib.sha256(f"{salt}:{i}".encode()).hexdigest()[:16], 16)

    some = IDS[:500]
    assert in_control(some, 0.10).tolist() == [by_hand("control-v1", i) < int(0.10 * 2**64) for i in some]
    assert tie_key(some).tolist() == [by_hand("tie-v1", i) for i in some]
    assert emails(some, "c1").tolist() == [MENS if by_hand("email-v1:c1", i) % 2 == 0 else WOMENS for i in some]


def test_the_order_of_the_file_changes_nothing():
    order = np.random.default_rng(0).permutation(len(IDS))
    shuffled = [IDS[i] for i in order]
    assert np.array_equal(in_control(shuffled, 0.10), in_control(IDS, 0.10)[order])
    assert np.array_equal(tie_key(shuffled), tie_key(IDS)[order])
    assert np.array_equal(emails(shuffled, "c1"), emails(IDS, "c1")[order])


def test_new_customers_move_nobody():
    more = [f"new-{i}" for i in range(1_000)] + IDS
    assert np.array_equal(in_control(more, 0.10)[1_000:], in_control(IDS, 0.10))
    assert np.array_equal(emails(more, "c1")[1_000:], emails(IDS, "c1"))


def test_a_new_campaign_changes_the_emails_and_not_the_control_group():
    first, second = emails(IDS, "c1"), emails(IDS, "c2")
    assert 0.48 < (first == second).mean() < 0.52  # unrelated: half agree by chance
    # in_control takes no campaign, so the group is permanent by construction (D11)


def test_the_three_uses_are_unrelated():
    control, mens = in_control(IDS, 0.10), emails(IDS, "c1") == MENS
    early = tie_key(IDS) < 2**63
    assert abs(mens.mean() - 0.5) < 0.01
    assert abs(mens[control].mean() - 0.5) < 0.03
    assert abs(early[control].mean() - 0.5) < 0.03
    assert abs(early[mens].mean() - 0.5) < 0.02


def test_a_larger_share_keeps_everyone_already_in_control():
    assert in_control(IDS, 0.20)[in_control(IDS, 0.10)].all()


@pytest.mark.parametrize("share", [0, 1, -0.1, 10, float("nan")])
def test_a_share_outside_0_to_1_is_refused(share):
    with pytest.raises(ValueError, match="share"):
        in_control(IDS[:5], share)


def test_whole_number_ids_are_read_as_text():
    assert check_ids(np.arange(3)) == ["0", "1", "2"]


@pytest.mark.parametrize(
    "ids",
    [["a", "b", "a"], [1, "1"], ["a", ""], ["a", None], ["a", float("nan")], [1.0, 2.0], [True, False], ["a", " b"]],
)
def test_ids_that_are_repeated_empty_or_ambiguous_are_refused(ids):
    with pytest.raises(ValueError, match="customer ID"):
        check_ids(ids)


@pytest.mark.parametrize("name", ["rehearsal", "demo-001", "2026.12_a"])
def test_a_plain_campaign_id_is_accepted(name):
    assert check_campaign_id(name) == name


@pytest.mark.parametrize("name", ["", "..", ".hidden", "a/b", "../x", "a:b", "a b", "a\n", "é", "x" * 65, None])
def test_a_campaign_id_that_could_leave_its_folder_or_clash_is_refused(name):
    with pytest.raises(ValueError, match="campaign ID"):
        check_campaign_id(name)
    with pytest.raises(ValueError, match="campaign ID"):
        emails(["1"], name)
