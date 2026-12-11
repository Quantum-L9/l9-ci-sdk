# Regression fixture for l9_ci/rulesets/semgrep/python/l9-baseline-security.yml
# (L9-PYTHON-SQL-STRING-FORMAT, l9.baseline.python.sql-string-format).
#
# Run with: semgrep --test --config l9_ci/rulesets/semgrep/python \
#               tests/fixtures/semgrep/rules/python
# (tests/rulesets/test_semgrep_rule_fixtures.py does exactly this.)
#
# Lines annotated ruleid are dynamic SQL the rule MUST flag; lines annotated ok
# are the false positives that blocked Quantum-L9/Enrichment.Inference.Engine at
# 12d8b351 (migrations/versions/002_tenant_scoped_idempotency.py) and must stay
# quiet. The proof of safety is a constant VALUE, never an UPPER_CASE name.
# Scan INPUT only, never imported, and listed in .semgrepignore.
# ruff: noqa
# type: ignore
from alembic import op

_OLD_UNIQUE = "enrichment_results_idempotency_key_key"
_KEY_INDEX = "ix_enrichment_results_idempotency_key"
# An UPPER_CASE name is not a trust proof.
TABLE_FROM_USER = input()


def eie_12d8b351_migration_constants():
    # ok: l9.baseline.python.sql-string-format
    op.execute(
        f"ALTER TABLE enrichment_results DROP CONSTRAINT IF EXISTS {_OLD_UNIQUE}"
    )
    # ok: l9.baseline.python.sql-string-format
    op.execute(
        f"CREATE INDEX IF NOT EXISTS {_KEY_INDEX} ON enrichment_results (idempotency_key)"
    )
    # ok: l9.baseline.python.sql-string-format
    op.execute(
        f"ALTER TABLE enrichment_results ADD CONSTRAINT {_OLD_UNIQUE} UNIQUE (idempotency_key)"
    )
    # ok: l9.baseline.python.sql-string-format
    op.execute(f"DROP INDEX IF EXISTS {_KEY_INDEX!s}")
    # A static f-string interpolates nothing.
    # ok: l9.baseline.python.sql-string-format
    op.execute(f"SELECT 1")


def parameterized(cursor, user_id):
    # ok: l9.baseline.python.sql-string-format
    cursor.execute("SELECT * FROM users WHERE id = %s", (user_id,))


def must_still_catch(cursor, user, request, query):
    LOCAL_UPPER = request.args["table"]
    # ruleid: l9.baseline.python.sql-string-format
    cursor.execute(f"SELECT * FROM users WHERE name = '{user}'")
    # ruleid: l9.baseline.python.sql-string-format
    cursor.execute(f"DROP TABLE {TABLE_FROM_USER}")
    # ruleid: l9.baseline.python.sql-string-format
    cursor.execute(f"DROP TABLE {LOCAL_UPPER}")
    # One constant does not vouch for the rest.
    # ruleid: l9.baseline.python.sql-string-format
    cursor.execute(f"ALTER TABLE {_KEY_INDEX} RENAME TO {user}")
    # ruleid: l9.baseline.python.sql-string-format
    cursor.execute(f"SELECT {user.name} FROM t")
    # ruleid: l9.baseline.python.sql-string-format
    cursor.execute(f"SELECT {user!r}")
    # ruleid: l9.baseline.python.sql-string-format
    cursor.execute(f"SELECT {user:>10}")
    # ruleid: l9.baseline.python.sql-string-format
    cursor.execute(f"SELECT {user=}")
    # ruleid: l9.baseline.python.sql-string-format
    cursor.execute(f"SELECT * FROM t LIMIT {len(user)}")
    # ruleid: l9.baseline.python.sql-string-format
    cursor.execute(f"DELETE FROM t WHERE id = {request.args['id']}", ())
    # ruleid: l9.baseline.python.sql-string-format
    cursor.execute(f"SELECT * FROM t WHERE a = {user} " "AND b = 1")  # fmt: skip
    # ruleid: l9.baseline.python.sql-string-format
    op.execute(f"DROP INDEX {_KEY_INDEX + user}")
    # The % and .format() forms are unchanged.
    # ruleid: l9.baseline.python.sql-string-format
    cursor.execute(query % (user,))
    # ruleid: l9.baseline.python.sql-string-format
    cursor.execute(query.format(user))


# --- l9.baseline.python.hardcoded-credential (L9-PYTHON-HARDCODED-CREDENTIAL) ---
# A credential is a VALUE. Every ok line below reproduces a false positive from
# Cursor-Governance run 44848823829 (an environment variable NAME, a
# secret-store PATH, an MCP tool NAME); every ruleid line is a secret-shaped
# literal. The values are documentation examples, not credentials.
def credential_values():
    # ruleid: l9.baseline.python.hardcoded-credential
    secret = "sk-live-EXAMPLE-NOT-A-KEY-0000"
    # ruleid: l9.baseline.python.hardcoded-credential
    aws_secret_token = "AKIAIOSFODNN7EXAMPLE"
    # ruleid: l9.baseline.python.hardcoded-credential
    API_KEY = "Docs+Example+Key+0001"
    # ruleid: l9.baseline.python.hardcoded-credential
    signing_secret = "0a0a0a0a0a0a0a0a0a0a0a0a0a0a0a0a0a0a"
    # ruleid: l9.baseline.python.hardcoded-credential
    db_password = "Hunter22hunter"
    # ruleid: l9.baseline.python.hardcoded-credential
    client(api_key="Docs+Example+Key+0002")
    # Codex review on #140: a lowercase, punctuation-bearing Django key.
    # ruleid: l9.baseline.python.hardcoded-credential
    SECRET_KEY = "django-insecure-a1!a1!a1!a1!a1!a1!a1!a1!"
    # ruleid: l9.baseline.python.hardcoded-credential
    app_secret = "a1!a1!a1!a1!a1!a1!a1!a1!a1!a1!a1!a1!a1!a1!"
    return (
        secret,
        aws_secret_token,
        API_KEY,
        signing_secret,
        db_password,
        SECRET_KEY,
        app_secret,
    )


def credential_names():
    # ok: l9.baseline.python.hardcoded-credential
    ENV_AGENTS_DOOR_SECRET = "L9_MEMORY_AGENTS_DOOR_SECRET"
    # ok: l9.baseline.python.hardcoded-credential
    ENV_CLIENT_SECRET = "L9_INFISICAL_CLIENT_SECRET"
    # ok: l9.baseline.python.hardcoded-credential
    INVENTORY_LOGIN_SECRET = "cursor-governance/infisical-login"
    # ok: l9.baseline.python.hardcoded-credential
    AWS_SM_LOGIN_SECRET = "openclaw-igorbot/infisical-cursor-governance"
    # ok: l9.baseline.python.hardcoded-credential
    AGENT_WRITE_TOKEN = "memory.write_agent"
    # ok: l9.baseline.python.hardcoded-credential
    ENV_PASSWORD = "SERVICE_DB_PASSWORD"
    # ok: l9.baseline.python.hardcoded-credential
    password = ""
    # ok: l9.baseline.python.hardcoded-credential
    token_header = "Authorization"
    return (
        ENV_AGENTS_DOOR_SECRET,
        ENV_CLIENT_SECRET,
        INVENTORY_LOGIN_SECRET,
        AWS_SM_LOGIN_SECRET,
        AGENT_WRITE_TOKEN,
        ENV_PASSWORD,
        password,
        token_header,
    )


# L9-PYTHON-BROAD-EXCEPT, l9.baseline.python.broad-except (l9-ci-sdk#158).
# The finding is anchored on the try statement, as it always was, so a
# consumer's existing findings keep their location and fingerprint. Every
# handler that catches Exception or BaseException is broad, however spelled:
# bound to a name, inside a tuple, or qualified through builtins. A handler
# naming only specific types, ExceptionGroup, or a lookalike name is not.
def broad_except_forms(work, log):
    # ruleid: l9.baseline.python.broad-except
    try:
        work()
    except:
        # Deliberately empty: Semgrep fixture input, never executed.
        pass
    # ruleid: l9.baseline.python.broad-except
    try:
        work()
    except Exception:
        # Deliberately empty: Semgrep fixture input, never executed.
        pass
    # ruleid: l9.baseline.python.broad-except
    try:
        work()
    except Exception as exc:
        log(exc)
    # ruleid: l9.baseline.python.broad-except
    try:
        work()
    except BaseException:
        # Deliberately empty: Semgrep fixture input, never executed.
        pass
    # ruleid: l9.baseline.python.broad-except
    try:
        work()
    except BaseException as err:
        log(err)
    # ruleid: l9.baseline.python.broad-except
    try:
        work()
    except (Exception, KeyError):
        # Deliberately empty: Semgrep fixture input, never executed.
        pass
    # ruleid: l9.baseline.python.broad-except
    try:
        work()
    except (KeyError, Exception) as exc:
        log(exc)
    # ruleid: l9.baseline.python.broad-except
    try:
        work()
    except builtins.Exception:
        # Deliberately empty: Semgrep fixture input, never executed.
        pass
    # ruleid: l9.baseline.python.broad-except
    try:
        work()
    except ValueError:
        # Deliberately empty: Semgrep fixture input, never executed.
        pass
    except Exception as exc:
        log(exc)
    # ruleid: l9.baseline.python.broad-except
    try:
        work()
    except Exception:
        # Deliberately empty: Semgrep fixture input, never executed.
        pass
    finally:
        log("done")
    # ruleid: l9.baseline.python.broad-except
    try:
        work()
    except:
        # Deliberately empty: Semgrep fixture input, never executed.
        pass
    finally:
        log("done")
    # ruleid: l9.baseline.python.broad-except
    try:
        work()
    except Exception as exc:
        log(exc)
    else:
        log("ok")
    # ruleid: l9.baseline.python.broad-except
    try:
        work()
    except (OSError, BaseException) as exc:
        log(exc)
    else:
        log("ok")
    finally:
        log("done")


def narrow_except_forms(work, log):
    # ok: l9.baseline.python.broad-except
    try:
        work()
    except ValueError:
        # Deliberately empty: Semgrep fixture input, never executed.
        pass
    # ok: l9.baseline.python.broad-except
    try:
        work()
    except (KeyError, ValueError) as exc:
        log(exc)
    # ok: l9.baseline.python.broad-except
    try:
        work()
    except MyException:
        # Deliberately empty: Semgrep fixture input, never executed.
        pass
    # ok: l9.baseline.python.broad-except
    try:
        work()
    except ExceptionGroup as group:
        log(group)
    # ok: l9.baseline.python.broad-except
    try:
        work()
    except (KeyError, ValueError):
        # Deliberately empty: Semgrep fixture input, never executed.
        pass
    else:
        log("ok")
    finally:
        log("done")
    # ok: l9.baseline.python.broad-except
    try:
        work()
    finally:
        log("except Exception: in a string is not a handler")
