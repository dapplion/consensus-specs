from eth_consensus_specs.test.context import (
    always_bls,
    spec_configured_state_test,
    spec_state_test,
    with_izar_and_later,
)
from eth_consensus_specs.test.helpers.attester_slashings import (
    get_valid_attester_slashing,
    sign_attester_slashing,
)
from eth_consensus_specs.test.helpers.gossip import (
    get_filename,
    get_seen,
    get_store_from_state,
    run_validate_gossip,
)
from eth_consensus_specs.test.helpers.izar.fork import advance_to_fork
from eth_consensus_specs.test.helpers.signatures import get_invalid_signature


def run_attester_slashing_gossip(spec, state, attester_slashings, time_offsets_ms=None):
    """
    Validate each of ``attester_slashings`` in turn at the start of the
    state's slot, or its offset in ``time_offsets_ms`` from it, yielding the
    vector. Return the results and reasons, and the seen cache after the last.
    """
    if time_offsets_ms is None:
        time_offsets_ms = [0] * len(attester_slashings)

    yield "topic", "meta", "attester_slashing"
    yield "state", state

    store, signed_anchor = get_store_from_state(spec, state)
    yield get_filename(signed_anchor), signed_anchor
    yield "blocks", "meta", [{"block": get_filename(signed_anchor)}]

    seen = get_seen(spec)
    slot_time_ms = spec.compute_time_at_slot_ms(store.genesis_time_ms, state.slot)
    results = []
    messages = []
    for attester_slashing, offset_ms in zip(attester_slashings, time_offsets_ms, strict=True):
        current_time_ms = slot_time_ms + offset_ms
        yield get_filename(attester_slashing), attester_slashing
        result, reason = run_validate_gossip(
            spec,
            seen=seen,
            store=store,
            attester_slashing=attester_slashing,
            current_time_ms=current_time_ms,
        )
        message = {
            "current_time_ms": int(current_time_ms),
            "message": get_filename(attester_slashing),
            "expected": result,
        }
        if reason is not None:
            message["reason"] = reason
        results.append((result, reason))
        messages.append(message)
    yield "messages", "meta", messages

    return results, seen


def run_single_attester_slashing_gossip(spec, state, attester_slashing):
    results, seen = yield from run_attester_slashing_gossip(spec, state, [attester_slashing])
    return (*results[0], seen)


def get_signed_attester_slashing(spec, state):
    return get_valid_attester_slashing(spec, state, signed_1=True, signed_2=True)


def run_reject(spec, state, attester_slashing, expected_reason):
    result, reason, seen = yield from run_single_attester_slashing_gossip(
        spec, state, attester_slashing
    )
    assert result == "reject"
    assert reason == expected_reason
    assert len(seen.attester_slashing_indices) == 0


@with_izar_and_later
@spec_state_test
@always_bls
def test_gossip_attester_slashing__valid(spec, state):
    """
    Test that a valid attester slashing passes gossip validation and marks its
    validator as seen.
    """
    attester_slashing = get_signed_attester_slashing(spec, state)

    result, reason, seen = yield from run_single_attester_slashing_gossip(
        spec, state, attester_slashing
    )
    assert result == "valid"
    assert reason is None
    assert seen.attester_slashing_indices == {attester_slashing.validator_index}


@with_izar_and_later
@spec_state_test
def test_gossip_attester_slashing__ignore_already_seen(spec, state):
    """
    Test that a second attester slashing of a seen validator is ignored, even
    with other votes.
    """
    attester_slashing = get_signed_attester_slashing(spec, state)
    other_attester_slashing = attester_slashing.copy()
    other_attester_slashing.data_2.target.root = b"\x02" * 32
    sign_attester_slashing(spec, state, other_attester_slashing)

    results, _ = yield from run_attester_slashing_gossip(
        spec, state, [attester_slashing, other_attester_slashing]
    )
    assert results == [("valid", None), ("ignore", "attester slashing index already seen")]


@with_izar_and_later
@spec_state_test
def test_gossip_attester_slashing__valid_other_validator_after_seen(spec, state):
    """
    Test that an attester slashing of another validator is valid after one of
    a seen validator.
    """
    attester_slashing = get_signed_attester_slashing(spec, state)
    other_attester_slashing = attester_slashing.copy()
    other_attester_slashing.validator_index = attester_slashing.validator_index + 1
    sign_attester_slashing(spec, state, other_attester_slashing)

    results, seen = yield from run_attester_slashing_gossip(
        spec, state, [attester_slashing, other_attester_slashing]
    )
    assert results == [("valid", None), ("valid", None)]
    assert seen.attester_slashing_indices == {
        attester_slashing.validator_index,
        other_attester_slashing.validator_index,
    }


@with_izar_and_later
@spec_configured_state_test(
    {"ATTESTER_SLASHINGS_DISABLED_EPOCH": 0, "IZAR_FORK_EPOCH": 1}, activate_at_genesis=True
)
def test_gossip_attester_slashing__ignore_before_upgrade(spec, state):
    """
    Test that a valid attester slashing is ignored from
    ``ATTESTER_SLASHINGS_DISABLED_EPOCH`` until the clock is within
    ``MAXIMUM_GOSSIP_CLOCK_DISPARITY`` of the upgrade, whatever the epoch of the
    head state, and valid at the upgrade.
    """
    advance_to_fork(spec, state)
    attester_slashing = get_signed_attester_slashing(spec, state)

    disparity_ms = int(spec.config.MAXIMUM_GOSSIP_CLOCK_DISPARITY)
    results, _ = yield from run_attester_slashing_gossip(
        spec,
        state,
        [attester_slashing, attester_slashing],
        time_offsets_ms=[-disparity_ms - 1, 0],
    )
    assert results == [("ignore", "attester slashings are disabled"), ("valid", None)]


@with_izar_and_later
@spec_state_test
def test_gossip_attester_slashing__reject_same_data(spec, state):
    """
    Test that an attester slashing with the same data twice is rejected.
    """
    attester_slashing = get_valid_attester_slashing(spec, state)
    attester_slashing.data_2 = attester_slashing.data_1.copy()
    sign_attester_slashing(spec, state, attester_slashing)

    yield from run_reject(spec, state, attester_slashing, "attestation data is not slashable")


@with_izar_and_later
@spec_state_test
def test_gossip_attester_slashing__reject_not_slashable_data(spec, state):
    """
    Test that an attester slashing whose votes are neither a double vote nor
    a surround vote is rejected.
    """
    attester_slashing = get_valid_attester_slashing(spec, state)
    attester_slashing.data_1.target.epoch += 1
    sign_attester_slashing(spec, state, attester_slashing)

    yield from run_reject(spec, state, attester_slashing, "attestation data is not slashable")


@with_izar_and_later
@spec_state_test
def test_gossip_attester_slashing__reject_index_out_of_range(spec, state):
    """
    Test that an attester slashing that names no validator is rejected.
    """
    attester_slashing = get_signed_attester_slashing(spec, state)
    attester_slashing.validator_index = len(state.validators)

    yield from run_reject(spec, state, attester_slashing, "validator index out of range")


@with_izar_and_later
@spec_state_test
def test_gossip_attester_slashing__reject_validator_not_slashable(spec, state):
    """
    Test that an attester slashing of an already slashed validator is
    rejected.
    """
    attester_slashing = get_signed_attester_slashing(spec, state)
    state.validators[attester_slashing.validator_index].slashed = True

    yield from run_reject(spec, state, attester_slashing, "validator is not slashable")


@with_izar_and_later
@spec_state_test
@always_bls
def test_gossip_attester_slashing__reject_invalid_signature_1(spec, state):
    """
    Test that an attester slashing with an invalid first signature is
    rejected.
    """
    attester_slashing = get_signed_attester_slashing(spec, state)
    attester_slashing.signature_1 = get_invalid_signature(spec)

    yield from run_reject(spec, state, attester_slashing, "invalid attester slashing signature")


@with_izar_and_later
@spec_state_test
@always_bls
def test_gossip_attester_slashing__reject_invalid_signature_2(spec, state):
    """
    Test that an attester slashing with an invalid second signature is
    rejected.
    """
    attester_slashing = get_signed_attester_slashing(spec, state)
    attester_slashing.signature_2 = get_invalid_signature(spec)

    yield from run_reject(spec, state, attester_slashing, "invalid attester slashing signature")


@with_izar_and_later
@spec_state_test
@always_bls
def test_gossip_attester_slashing__reject_signatures_of_another_validator(spec, state):
    """
    Test that an attester slashing signed by another validator than the one
    it names is rejected.
    """
    attester_slashing = get_valid_attester_slashing(spec, state)
    validator_index = attester_slashing.validator_index
    attester_slashing.validator_index = validator_index + 1
    sign_attester_slashing(spec, state, attester_slashing)
    attester_slashing.validator_index = validator_index

    yield from run_reject(spec, state, attester_slashing, "invalid attester slashing signature")


@with_izar_and_later
@spec_state_test
@always_bls
def test_gossip_attester_slashing__reject_validator_not_slashable_before_invalid_signature(
    spec, state
):
    """
    Test that an attester slashing of an already slashed validator with an
    invalid signature is rejected for the validator, which is checked first.
    """
    attester_slashing = get_signed_attester_slashing(spec, state)
    attester_slashing.signature_1 = get_invalid_signature(spec)
    state.validators[attester_slashing.validator_index].slashed = True

    yield from run_reject(spec, state, attester_slashing, "validator is not slashable")
