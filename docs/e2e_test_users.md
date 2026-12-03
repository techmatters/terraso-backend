# E2E Test users

# Define a test user

Go to the admin interface to `/admin/e2e_tests/testuser/` to define a test user.

# Generate a token

```bash
make generate-test-token email="[test user email]"
```

# Mobile E2E sign-in (local backend)

The mobile app's Maestro tests sign in with a refresh token rather than the token above (see mobile-client's `dev-client/e2e/README.md`). On a local backend, this creates the test user `testuser-mobile-e2e@terraso.org` (or `email=...`) if it doesn't exist, and prints a new 1-year refresh token as lines to paste into the mobile client's secrets file:

```bash
make e2e-refresh-token
```

It refuses to run unless `ENV=development`. On staging, mint the token in Django admin instead (Users → select the test user → "Mint 1-year partner refresh token").
