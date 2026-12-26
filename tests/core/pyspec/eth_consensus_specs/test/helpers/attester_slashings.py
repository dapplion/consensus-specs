from eth_consensus_specs.test.helpers.attestations import (
    build_attestation_data,
    get_attestation_signature,
    get_valid_attestation,
    sign_attestation,
    sign_indexed_attestation,
)
from eth_consensus_specs.test.helpers.forks import is_post_electra, is_post_gloas, is_post_izar
from eth_consensus_specs.test.helpers.keys import privkeys


def sign_attester_slashing(spec, state, attester_slashing, signed_1=True, signed_2=True):
    """
    Sign the votes of an Izar ``attester_slashing`` with the key of its
    validator.
    """
    privkey = privkeys[attester_slashing.validator_index]
    if signed_1:
        attester_slashing.signature_1 = get_attestation_signature(
            spec, state, attester_slashing.data_1, privkey
        )
    if signed_2:
        attester_slashing.signature_2 = get_attestation_signature(
            spec, state, attester_slashing.data_2, privkey
        )


def get_izar_attester_slashing(
    spec, state, validator_index, data_1, signed_1=False, signed_2=False
):
    """
    Return the Izar attester slashing of ``validator_index`` for a double vote
    with ``data_1`` and the same data with another target root.
    """
    data_2 = data_1.copy()
    data_2.target.root = b"\x01" * 32
    attester_slashing = spec.AttesterSlashing(
        validator_index=validator_index, data_1=data_1, data_2=data_2
    )
    sign_attester_slashing(spec, state, attester_slashing, signed_1=signed_1, signed_2=signed_2)
    return attester_slashing


def get_attester_slashings_from_indexed_attestations(spec, indexed_1, indexed_2):
    """
    Return the attester slashings of the validators in both signed indexed
    attestations: one for all of them, or from Izar one for each.
    """
    if not is_post_izar(spec):
        return [spec.AttesterSlashing(attestation_1=indexed_1, attestation_2=indexed_2)]
    signatures_1 = dict(zip(indexed_1.attesting_indices, indexed_1.signature, strict=True))
    signatures_2 = dict(zip(indexed_2.attesting_indices, indexed_2.signature, strict=True))
    return [
        spec.AttesterSlashing(
            validator_index=index,
            data_1=indexed_1.data,
            signature_1=signatures_1[index],
            data_2=indexed_2.data,
            signature_2=signatures_2[index],
        )
        for index in sorted(set(signatures_1).intersection(signatures_2))
    ]


def get_valid_attester_slashing(
    spec, state, slot=None, signed_1=False, signed_2=False, filter_participant_set=None
):
    if is_post_izar(spec):
        # From Izar an attester slashing names one validator: the attestation's
        # first participant
        attestation = get_valid_attestation(
            spec, state, slot=slot, filter_participant_set=filter_participant_set
        )
        validator_index = min(spec.get_attesting_indices(state, attestation))
        return get_izar_attester_slashing(
            spec, state, validator_index, attestation.data, signed_1=signed_1, signed_2=signed_2
        )

    attestation_1 = get_valid_attestation(
        spec, state, slot=slot, signed=signed_1, filter_participant_set=filter_participant_set
    )

    attestation_2 = attestation_1.copy()
    attestation_2.data.target.root = b"\x01" * 32

    if signed_2:
        sign_attestation(spec, state, attestation_2)

    return spec.AttesterSlashing(
        attestation_1=spec.get_indexed_attestation(state, attestation_1),
        attestation_2=spec.get_indexed_attestation(state, attestation_2),
    )


def get_valid_attester_slashing_by_indices(
    spec, state, indices_1, indices_2=None, slot=None, signed_1=False, signed_2=False
):
    if indices_2 is None:
        indices_2 = indices_1

    assert indices_1 == sorted(indices_1)
    assert indices_2 == sorted(indices_2)

    if is_post_izar(spec):
        # From Izar an attester slashing names one validator and reads no
        # committee, so its votes are built from their data alone
        assert indices_1 == indices_2
        assert len(indices_1) == 1
        data_1 = build_attestation_data(spec, state, state.slot if slot is None else slot, 0)
        return get_izar_attester_slashing(
            spec, state, indices_1[0], data_1, signed_1=signed_1, signed_2=signed_2
        )

    attester_slashing = get_valid_attester_slashing(spec, state, slot=slot)

    attester_slashing.attestation_1.attesting_indices = spec.AttestingIndices(data=indices_1)
    attester_slashing.attestation_2.attesting_indices = spec.AttestingIndices(data=indices_2)

    if signed_1:
        sign_indexed_attestation(spec, state, attester_slashing.attestation_1)
    if signed_2:
        sign_indexed_attestation(spec, state, attester_slashing.attestation_2)

    return attester_slashing


def get_indexed_attestation_participants(spec, indexed_att):
    """
    Wrapper around index-attestation to return the list of participant indices, regardless of spec phase.
    """
    return list(indexed_att.attesting_indices)


def get_attester_slashing_participants(spec, attester_slashing):
    """
    Return the indices that ``attester_slashing`` slashes if it is valid.
    """
    if is_post_izar(spec):
        return [attester_slashing.validator_index]
    return get_indexed_attestation_participants(spec, attester_slashing.attestation_1)


def get_attestation_1_data(spec, att_slashing):
    if is_post_izar(spec):
        return att_slashing.data_1
    return att_slashing.attestation_1.data


def get_attestation_2_data(spec, att_slashing):
    if is_post_izar(spec):
        return att_slashing.data_2
    return att_slashing.attestation_2.data


def get_max_attester_slashings(spec):
    if is_post_izar(spec):
        return spec.MAX_ATTESTER_SLASHINGS_IZAR
    if is_post_electra(spec):
        return spec.MAX_ATTESTER_SLASHINGS_ELECTRA
    else:
        return spec.MAX_ATTESTER_SLASHINGS


def needs_upgrade_to_gloas(spec, new_spec):
    return is_post_gloas(new_spec) and not is_post_gloas(spec)


def check_indexed_attestation_equal(spec, new_spec, data, upgraded):
    assert list(data.attesting_indices) == list(upgraded.attesting_indices)
    assert data.data == upgraded.data
    assert data.signature == upgraded.signature


def check_attester_slashing_equal(spec, new_spec, data, upgraded):
    check_indexed_attestation_equal(spec, new_spec, data.attestation_1, upgraded.attestation_1)
    check_indexed_attestation_equal(spec, new_spec, data.attestation_2, upgraded.attestation_2)


def upgrade_attester_slashing_to_new_spec(spec, new_spec, data):
    upgraded = data

    if needs_upgrade_to_gloas(spec, new_spec):
        upgraded = new_spec.upgrade_attester_slashing_to_gloas(upgraded)
        check_attester_slashing_equal(spec, new_spec, data, upgraded)

    return upgraded
