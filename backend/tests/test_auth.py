import time
import pytest

from auth import AuthError, AuthManager


def test_pairing_is_closed_until_opened(tmp_path):
    a = AuthManager(tmp_path)
    assert not a.pairing_open and a.pin is None
    with pytest.raises(AuthError) as e:
        a.pair_with_pin("1234", "10.0.0.5")
    assert e.value.reason == "pairing_closed"


def test_opened_pin_is_four_new_digits(tmp_path):
    a = AuthManager(tmp_path)
    pins = {a.open_pairing() for _ in range(50)}
    assert all(len(p) == 4 and p.isdigit() for p in pins) and len(pins) > 1
    assert a.pairing_open and 0 < a.seconds_left() <= 120


def test_correct_pin_returns_token_and_token_works(tmp_path):
    a = AuthManager(tmp_path)
    a.open_pairing("1234")
    token = a.pair_with_pin("1234", "10.0.0.5", "Galaxy Tab")
    assert len(token) > 30
    assert a.verify_token(token)
    assert a.device_name(token) == "Galaxy Tab"
    assert not a.verify_token("not-a-token")
    assert not a.verify_token(None)


def test_pin_works_only_once(tmp_path):
    a = AuthManager(tmp_path)
    a.open_pairing("1234")
    a.pair_with_pin("1234", "10.0.0.5")
    assert not a.pairing_open                                  # used up: the next device needs a new PIN
    with pytest.raises(AuthError) as e:
        a.pair_with_pin("1234", "10.0.0.6")
    assert e.value.reason == "pairing_closed"


def test_pairing_closes_by_itself(tmp_path, monkeypatch):
    a = AuthManager(tmp_path, window_seconds=120)
    a.open_pairing("1234")
    now = time.time()
    monkeypatch.setattr(time, "time", lambda: now + 121)       # two minutes later
    assert not a.pairing_open
    with pytest.raises(AuthError) as e:
        a.pair_with_pin("1234", "10.0.0.5")
    assert e.value.reason == "pairing_closed"


def test_token_survives_restart(tmp_path):
    a = AuthManager(tmp_path)
    a.open_pairing("1111")
    token = a.pair_with_pin("1111", "10.0.0.5")
    again = AuthManager(tmp_path)                              # new process: paired devices stay, pairing closed
    assert again.verify_token(token) and not again.pairing_open
    assert token not in (tmp_path / "paired_devices.json").read_text()   # only hashes stored


def test_wrong_pins_from_anyone_close_pairing(tmp_path):
    a = AuthManager(tmp_path, max_attempts=3)
    a.open_pairing("1234")
    for ip in ("10.0.0.9", "10.0.0.10"):                       # different devices count together
        with pytest.raises(AuthError) as e:
            a.pair_with_pin("0000", ip)
        assert e.value.reason == "invalid_pin"
    with pytest.raises(AuthError) as e:
        a.pair_with_pin("0000", "10.0.0.11")
    assert e.value.reason == "too_many_attempts"
    with pytest.raises(AuthError) as e:                        # even the right PIN is refused now
        a.pair_with_pin("1234", "10.0.0.12")
    assert e.value.reason == "pairing_closed"
    a.open_pairing("5678")                                     # the owner opens it again: fresh start
    assert a.pair_with_pin("5678", "10.0.0.12")


def test_revoke_all(tmp_path):
    a = AuthManager(tmp_path)
    a.open_pairing("1234")
    t = a.pair_with_pin("1234", "1.1.1.1")
    assert a.revoke_all() == 1
    assert not a.verify_token(t)


def test_corrupted_device_file_does_not_crash(tmp_path):
    (tmp_path / "paired_devices.json").write_text("{broken")
    assert AuthManager(tmp_path).paired_devices() == []
