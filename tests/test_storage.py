# LLMWikiNG – Copyright (C) 2026 ZeroDot1
# Licensed under the GNU Affero General Public License v3.0 (AGPL-3.0-or-later).
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Tests für core.storage – User und API-Key CRUD."""

import pytest


def test_locked_write_preserves_original_io_error(tmp_path):
    from core.storage import _locked_write

    with pytest.raises(OSError, match="disk full"):
        with _locked_write(tmp_path / "users.json"):
            raise OSError("disk full")

    # The error must also release the lock for subsequent operations.
    with _locked_write(tmp_path / "users.json"):
        pass


class TestUserCRUD:
    """Tests für Benutzer-Operationen."""

    def test_create_user(self, tmp_project):
        from core.storage import create_user
        user = create_user("max", "Passwort123!", role="admin")
        assert user["username"] == "max"
        assert user["role"] == "admin"
        assert user["active"] is True
        assert "id" in user
        assert "password_hash" in user
        assert user["password_hash"] != "Passwort123!"  # Passwort nicht im Klartext

    def test_create_duplicate_user_raises(self, tmp_project):
        from core.storage import create_user
        create_user("max", "Passwort123!")
        with pytest.raises(ValueError, match="existiert bereits"):
            create_user("max", "AnderesPasswort!")

    def test_create_duplicate_case_insensitive(self, tmp_project):
        from core.storage import create_user
        create_user("Max", "Passwort123!")
        with pytest.raises(ValueError):
            create_user("max", "AnderesPasswort!")

    def test_list_users_empty(self, tmp_project):
        from core.storage import list_users
        assert list_users() == []

    def test_list_users(self, tmp_project):
        from core.storage import create_user, list_users
        create_user("alice", "pw1")
        create_user("bob", "pw2")
        users = list_users()
        assert len(users) == 2

    def test_get_user(self, tmp_project):
        from core.storage import create_user, get_user
        user = create_user("max", "pw")
        found = get_user(user["id"])
        assert found is not None
        assert found["username"] == "max"

    def test_get_user_not_found(self, tmp_project):
        from core.storage import get_user
        assert get_user("nonexistent") is None

    def test_get_user_by_name(self, tmp_project):
        from core.storage import create_user, get_user_by_name
        create_user("Max", "pw")
        found = get_user_by_name("max")  # case-insensitive
        assert found is not None

    def test_get_user_by_name_not_found(self, tmp_project):
        from core.storage import get_user_by_name
        assert get_user_by_name("nobody") is None

    def test_update_user(self, tmp_project):
        from core.storage import create_user, update_user
        user = create_user("max", "altes_passwort")
        updated = update_user(user["id"], username="max_neu")
        assert updated is not None
        assert updated["username"] == "max_neu"

    def test_update_user_password(self, tmp_project):
        from core.security import verify_password
        from core.storage import create_user, update_user, get_user
        user = create_user("max", "altes_passwort")
        update_user(user["id"], password="neues_passwort")
        updated = get_user(user["id"])
        assert verify_password("neues_passwort", updated["password_hash"]) is True

    def test_update_user_not_found(self, tmp_project):
        from core.storage import update_user
        result = update_user("nonexistent", username="new")
        assert result is None

    def test_concurrent_admin_demotions_keep_one_active_admin(self, tmp_project):
        from concurrent.futures import ThreadPoolExecutor
        from threading import Barrier
        from core.storage import create_user, list_users, update_user

        first = create_user("first-admin", "pw", role="admin")
        second = create_user("second-admin", "pw", role="admin")
        start = Barrier(2)

        def demote(user_id):
            start.wait()
            try:
                update_user(user_id, role="editor")
                return "demoted"
            except ValueError:
                return "retained"

        with ThreadPoolExecutor(max_workers=2) as pool:
            a = pool.submit(demote, first["id"])
            b = pool.submit(demote, second["id"])
            assert sorted((a.result(), b.result())) == ["demoted", "retained"]
        assert sum(u["role"] == "admin" and u["active"] for u in list_users()) == 1

    def test_update_user_rejects_duplicate_name(self, tmp_project):
        from core.storage import create_user, update_user
        create_user("alice", "pw", role="admin")
        bob = create_user("bob", "pw", role="editor")
        with pytest.raises(ValueError, match="bereits vergeben"):
            update_user(bob["id"], username="ALICE")

    def test_delete_user(self, tmp_project):
        from core.storage import create_user, delete_user, get_user
        user = create_user("max", "pw", role="editor")
        delete_user(user["id"])
        assert get_user(user["id"]) is None

    def test_concurrent_admin_deletions_keep_one_admin(self, tmp_project):
        from concurrent.futures import ThreadPoolExecutor
        from threading import Barrier
        from core.storage import create_user, delete_user, list_users

        first = create_user("first-admin", "pw", role="admin")
        second = create_user("second-admin", "pw", role="admin")
        start = Barrier(2)

        def delete(user_id):
            start.wait()
            try:
                delete_user(user_id)
                return "deleted"
            except ValueError:
                return "retained"

        with ThreadPoolExecutor(max_workers=2) as pool:
            a = pool.submit(delete, first["id"])
            b = pool.submit(delete, second["id"])
            assert sorted((a.result(), b.result())) == ["deleted", "retained"]
        assert sum(u["role"] == "admin" for u in list_users()) == 1

    def test_inactive_admin_does_not_allow_last_active_admin_deletion(self, tmp_project):
        from core.storage import create_user, delete_user, get_user, update_user

        active = create_user("active-admin", "pw", role="admin")
        inactive = create_user("inactive-admin", "pw", role="admin")
        update_user(inactive["id"], active=False)
        with pytest.raises(ValueError, match="letzte Administrator"):
            delete_user(active["id"])
        assert get_user(active["id"]) is not None

    def test_delete_nonexistent_user_no_error(self, tmp_project):
        from core.storage import delete_user
        delete_user("nonexistent")  # Should not raise


class TestAPIKeyCRUD:
    """Tests für API-Key-Operationen."""

    def test_create_key(self, tmp_project):
        from core.storage import create_user, create_key
        user = create_user("admin", "pw")
        key_obj, raw = create_key(user["id"], "Test-Key")
        assert "llmw_" in raw
        assert key_obj["name"] == "Test-Key"
        assert key_obj["user_id"] == user["id"]
        assert key_obj["active"] is True

    def test_create_key_with_scopes(self, tmp_project):
        from core.storage import create_user, create_key
        user = create_user("admin", "pw")
        key_obj, _ = create_key(user["id"], "Scoped-Key", scopes=["read"])
        assert key_obj["scopes"] == ["read"]

    def test_create_key_default_scopes(self, tmp_project):
        from core.storage import create_user, create_key
        user = create_user("admin", "pw")
        key_obj, _ = create_key(user["id"], "Default-Key")
        assert key_obj["scopes"] == ["read", "write"]

    def test_create_key_require_password(self, tmp_project):
        from core.storage import create_user, create_key
        user = create_user("admin", "pw")
        key_obj, _ = create_key(user["id"], "Secure-Key", require_password=True)
        assert key_obj["require_password"] is True

    def test_list_keys(self, tmp_project):
        from core.storage import create_user, create_key, list_keys
        user = create_user("admin", "pw")
        create_key(user["id"], "Key1")
        create_key(user["id"], "Key2")
        keys = list_keys()
        assert len(keys) == 2

    def test_delete_key(self, tmp_project):
        from core.storage import create_user, create_key, delete_key, list_keys
        user = create_user("admin", "pw")
        key_obj, _ = create_key(user["id"], "ToDelete")
        delete_key(key_obj["id"])
        assert len(list_keys()) == 0

    def test_get_key_by_hash(self, tmp_project):
        from core.storage import create_user, create_key, get_key_by_hash
        from core.security import gen_api_key
        user = create_user("admin", "pw")
        key_obj, raw = create_key(user["id"], "FindMe")
        found = get_key_by_hash(key_obj["hash"])
        assert found is not None
        assert found["name"] == "FindMe"

    def test_get_key_by_hash_not_found(self, tmp_project):
        from core.storage import get_key_by_hash
        assert get_key_by_hash("nonexistent_hash") is None

    def test_encrypted_key_is_reversible(self, tmp_project):
        from core.security import decrypt_api_key
        from core.storage import create_user, create_key
        user = create_user("admin", "pw")
        key_obj, raw = create_key(user["id"], "EncKey")
        decrypted = decrypt_api_key(key_obj["encrypted_key"])
        assert decrypted == raw
