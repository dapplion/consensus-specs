from eth_consensus_specs.test.context import always_bls, spec_state_test, with_izar_and_later
from eth_consensus_specs.test.helpers.attester_slashings import (
    get_valid_attester_slashing,
    sign_attester_slashing,
)
from eth_consensus_specs.test.helpers.signatures import get_invalid_signature
from eth_consensus_specs.test.helpers.state import next_epoch_via_block
from eth_consensus_specs.test.phase0.block_processing.test_process_attester_slashing import (
    run_attester_slashing_processing,
)


def run_double_vote_at_target_epoch(spec, state, target_epoch):
    """
    Process a double vote whose two votes both have target epoch
    ``target_epoch``, each signed over the domain of that epoch. The signatures
    are at a leaf unrelated to that epoch, which verification accepts.
    """
    attester_slashing = get_valid_attester_slashing(spec, state)
    attester_slashing.data_1.target.epoch = target_epoch
    attester_slashing.data_2.target.epoch = target_epoch
    sign_attester_slashing(spec, state, attester_slashing)

    yield from run_attester_slashing_processing(spec, state, attester_slashing)


@with_izar_and_later
@spec_state_test
@always_bls
def test_target_epoch_2_pow_29(spec, state):
    """
    Test that a double vote at target epoch ``2**29`` is slashable.
    """
    yield from run_double_vote_at_target_epoch(spec, state, spec.Epoch(2**29))


@with_izar_and_later
@spec_state_test
@always_bls
def test_target_epoch_2_pow_53(spec, state):
    """
    Test that a double vote at target epoch ``2**53`` is slashable.
    """
    yield from run_double_vote_at_target_epoch(spec, state, spec.Epoch(2**53))


@with_izar_and_later
@spec_state_test
@always_bls
def test_target_epoch_max(spec, state):
    """
    Test that a double vote at target epoch ``2**64 - 1`` is slashable.
    """
    yield from run_double_vote_at_target_epoch(spec, state, spec.Epoch(2**64 - 1))


@with_izar_and_later
@spec_state_test
@always_bls
def test_double_vote(spec, state):
    """
    Test that a double vote slashes its validator and no other.
    """
    attester_slashing = get_valid_attester_slashing(spec, state, signed_1=True, signed_2=True)
    others = [
        index
        for index, validator in enumerate(state.validators)
        if index != attester_slashing.validator_index and not validator.slashed
    ]

    yield from run_attester_slashing_processing(spec, state, attester_slashing)

    assert not any(state.validators[index].slashed for index in others)


@with_izar_and_later
@spec_state_test
@always_bls
def test_surround_vote(spec, state):
    """
    Test that a surround vote slashes its validator.
    """
    next_epoch_via_block(spec, state)
    state.current_justified_checkpoint.epoch += 1
    attester_slashing = get_valid_attester_slashing(spec, state)
    attester_slashing.data_1.source.epoch = attester_slashing.data_2.source.epoch - 1
    attester_slashing.data_1.target.epoch = attester_slashing.data_2.target.epoch + 1
    sign_attester_slashing(spec, state, attester_slashing)

    yield from run_attester_slashing_processing(spec, state, attester_slashing)


@with_izar_and_later
@spec_state_test
@always_bls
def test_invalid_same_data(spec, state):
    """
    Test that two signatures of the same data do not slash.
    """
    attester_slashing = get_valid_attester_slashing(spec, state)
    attester_slashing.data_2 = attester_slashing.data_1.copy()
    sign_attester_slashing(spec, state, attester_slashing)

    yield from run_attester_slashing_processing(spec, state, attester_slashing, valid=False)


@with_izar_and_later
@spec_state_test
@always_bls
def test_invalid_not_slashable_data(spec, state):
    """
    Test that two votes with other targets, neither a double vote nor a
    surround vote, do not slash.
    """
    attester_slashing = get_valid_attester_slashing(spec, state)
    attester_slashing.data_1.target.epoch += 1
    sign_attester_slashing(spec, state, attester_slashing)

    yield from run_attester_slashing_processing(spec, state, attester_slashing, valid=False)


@with_izar_and_later
@spec_state_test
@always_bls
def test_invalid_bad_signature_1(spec, state):
    """
    Test that an invalid first signature does not slash.
    """
    attester_slashing = get_valid_attester_slashing(spec, state, signed_2=True)
    attester_slashing.signature_1 = get_invalid_signature(spec)

    yield from run_attester_slashing_processing(spec, state, attester_slashing, valid=False)


@with_izar_and_later
@spec_state_test
@always_bls
def test_invalid_bad_signature_2(spec, state):
    """
    Test that an invalid second signature does not slash.
    """
    attester_slashing = get_valid_attester_slashing(spec, state, signed_1=True)
    attester_slashing.signature_2 = get_invalid_signature(spec)

    yield from run_attester_slashing_processing(spec, state, attester_slashing, valid=False)


@with_izar_and_later
@spec_state_test
@always_bls
def test_invalid_signatures_of_another_validator(spec, state):
    """
    Test that two valid signatures of another validator do not slash the
    named validator.
    """
    attester_slashing = get_valid_attester_slashing(spec, state)
    validator_index = attester_slashing.validator_index
    attester_slashing.validator_index = validator_index + 1
    sign_attester_slashing(spec, state, attester_slashing)
    attester_slashing.validator_index = validator_index

    yield from run_attester_slashing_processing(spec, state, attester_slashing, valid=False)


@with_izar_and_later
@spec_state_test
@always_bls
def test_invalid_validator_already_slashed(spec, state):
    """
    Test that a slashing of an already slashed validator is invalid.
    """
    attester_slashing = get_valid_attester_slashing(spec, state, signed_1=True, signed_2=True)
    state.validators[attester_slashing.validator_index].slashed = True

    yield from run_attester_slashing_processing(spec, state, attester_slashing, valid=False)


@with_izar_and_later
@spec_state_test
@always_bls
def test_invalid_validator_withdrawable(spec, state):
    """
    Test that a slashing of a validator that is already withdrawable is
    invalid.
    """
    attester_slashing = get_valid_attester_slashing(spec, state, signed_1=True, signed_2=True)
    validator = state.validators[attester_slashing.validator_index]
    validator.exit_epoch = spec.get_current_epoch(state)
    validator.withdrawable_epoch = spec.get_current_epoch(state)

    yield from run_attester_slashing_processing(spec, state, attester_slashing, valid=False)


@with_izar_and_later
@spec_state_test
@always_bls
def test_invalid_validator_index_out_of_range(spec, state):
    """
    Test that a slashing that names no validator is invalid.
    """
    attester_slashing = get_valid_attester_slashing(spec, state, signed_1=True, signed_2=True)
    attester_slashing.validator_index = len(state.validators)

    yield from run_attester_slashing_processing(spec, state, attester_slashing, valid=False)
