# E2E Test users

# Define a test user

Go to the admin interface to `/admin/e2e_tests/testuser/` to define a test user.

# Generate a token

```bash
make generate-test-token email="[test user email]"
```

# Mobile E2E setup (local backend)

The mobile app's Maestro tests sign in with refresh tokens rather than the token above (see mobile-client's `dev-client/e2e/README.md`). On a local backend, this sets up what they need, and is safe to re-run:

```bash
make setup-mobile-e2e
```

- Creates the test users if they don't exist: `testuser-mobile-e2e@terraso.org`, whose data flows only read, and `testuser-mobile-e2e-new@terraso.org`, an empty user for flows that create data.
- Adds any missing seeded sites (`E2E seeded site 01` to `10`) to `testuser-mobile-e2e@terraso.org`.
- Prints a new 1-year refresh token per user, as lines to paste into the mobile client's secrets file. Older tokens keep working until they expire.

It refuses to run unless `ENV=development`. On staging, create the users and mint tokens in Django admin instead (Users → select the user → "Mint 1-year partner refresh token"); seeded sites aren't set up there yet.
