# Tests and self-tests

Read this before running the app, writing a test or finishing a change.

## Never touch real data

Importing `app` creates tables, runs startup migrations and writes to `uploads/`. So any run of the app or of your own scripts uses a throwaway database and upload folder:

- Set `DATABASE_URL` to a temporary SQLite file **before** `import app`, and set `app.config['UPLOAD_FOLDER']` to a temporary folder afterwards (`UPLOAD_FOLDER` is not read from the environment). Use the scratchpad directory for both.
- There is no virtualenv in the project. Create one in the scratchpad with `virtualenv <scratchpad>/venv` (`python3 -m venv` fails here: no `ensurepip`) and `pip install -r requirements.txt`. The full `python -m unittest` takes about 20 seconds.
- Do not use the `.env` in the project folder for tests; it holds the real settings. `tests/test_app.py` removes all `AI_`, `MAIL_`, `GRAPH_`, … variables, blocks sockets and disables `dotenv`; copy that pattern for ad-hoc scripts.
- For database work also try MariaDB with a table prefix if the change touches SQL or models (see `database-deploy.md`), not only SQLite.

## Running the tests against MariaDB and PostgreSQL

`python -m unittest` uses SQLite. For anything that touches models or SQL, run the same, unchanged tests against throwaway MariaDB and PostgreSQL servers with a table prefix (Docker):

```bash
docker run -d --rm --name taskify-test-mariadb -e MARIADB_ROOT_PASSWORD=testonly \
  -e MARIADB_DATABASE=taskify_test -p 127.0.0.1::3306 mariadb:11.8
docker run -d --rm --name taskify-test-postgres -e POSTGRES_PASSWORD=testonly \
  -e POSTGRES_DB=taskify_test -p 127.0.0.1::5432 postgres:16-alpine
docker port taskify-test-mariadb 3306        # the free port, e.g. 32768 (same for 5432)
python tests/run_db.py mariadb 32768 tkt_    # whole suite; add tests.test_app.IsolationTest for one class
python tests/run_db.py postgresql 32769 tkt_
docker stop taskify-test-mariadb taskify-test-postgres      # --rm removes them
```

- The wrapper sets the URL and prefix after the tests have wiped their settings and lets only that one address through the network block. The tests themselves stay untouched.
- Use a fresh database for each run (MariaDB: `drop database taskify_test; create database taskify_test character set utf8mb4`; PostgreSQL: `psql -U postgres -c "drop database taskify_test" -c "create database taskify_test"`) and run once with an empty prefix (`''`) as well.
- The virtualenv needs `psycopg2-binary` for PostgreSQL; it is not in `requirements.txt`, so install it in the scratchpad virtualenv only.
- Stop only the containers you started; other database containers on the machine are not yours. Without Docker, say in the report which database was not tested.
- Last full run (21 December 2026): SQLite, MariaDB 11.8 and PostgreSQL 16, each with prefix `tkt_` and without, all 13 tests green.

## Test first, tests are frozen

The rule is in `CLAUDE.md`; in practice:

1. Write the test before the code and run it: it must fail, and for the reason you expect (not an import error or a typo).
2. Build the feature until the test and the whole suite pass.
3. From then on the test is **frozen**: no edits to its assertions, expected values, fixtures, helper classes (such as the lists in `IsolationTest`) or snapshot entries, no `skipTest`, no deleting, unless the user explicitly agrees in this conversation. A failing old test means the new code is wrong or the user must decide; say so and stop.
4. What is allowed without asking: new tests, new cases, new snapshot entries for new routes, commands or self-tests (`UPDATE_SNAPSHOT=1`, then read the diff: it may only add lines).
5. When the user does agree to change a frozen test, name the test and the reason in the commit message.

## Unit tests

```bash
python -m unittest
```

- `tests/test_app.py` checks routes, commands, before-request functions and template names against `tests/snapshot.json`, renders the main pages for anonymous, contact and admin, and runs the admin self-tests with AI, without AI and in German.
- `IsolationTest` (same file) checks the hard rule of `roles-access.md` over every route, the portal's lists and counters, and the mails. After changing access, listing or mail code, run it on its own: `python -m unittest tests.test_app.IsolationTest` (a few seconds). A good way to trust such a test is to break the guard on purpose (remove `_require_ticket_access` from a route, `git checkout` afterwards) and see it fail.
- The only failure that is expected is `('Email', 'SMTP connectivity')`; there is no mail server.
- After an intended change (new route, command, self-test, mail): `UPDATE_SNAPSHOT=1 python -m unittest`, then read the diff of `tests/snapshot.json`. Never renew it to silence a failure you do not understand.

## Admin self-tests (`selftests.py`)

Admins run them on `/admin/tests` in production, so they must be safe there: they work on **sentinel records** (e-mail ending in `@taskify-test.invalid`) and delete them again, even on failure.

- Register with `check('Category', 'Name', function)` inside `_run_admin_tests()`, next to similar checks. A function returns `('pass'|'info'|'warn'|'fail', message[, detail])`.
- Fixtures `_with_ticket`, `_with_employee`, `_with_contact` create one sentinel record, call your body with a `steps` log, and clean up in `finally`. Use `steps.add(...)` for every action. Clean up everything else you create (messages, uploads, watches) in a `finally` of your own.
- Test doubles name the module that defines the function (`mails.send_email`, not `core.send_email`), otherwise a test sends real mail.
- Compare texts in the language of the page; the German run fails checks that depend on English wording.
- Every new feature gets a check, including new access restrictions (`roles-access.md`) and mail texts.
- A request made inside a self-test shares the admin's login (`g` is bound to the application context). To act as a contact or visitor open the request inside `with app.app_context():`, as `contact_routes_isolated` does.

## Before reporting a change done

1. `python -m unittest` is green apart from the expected SMTP failure.
2. The changed function was run once for real against the throwaway database (a request with the test client is enough for a route).
3. UI changes: look at the page in a browser or screenshot, at about 1000 CSS pixels for tables.
4. State what was run and what its result was; say so if something was not checked.
