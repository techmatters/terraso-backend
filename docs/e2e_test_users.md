# E2E Test users

# Define a test user

Go to the admin interface to `/admin/e2e_tests/testuser/` to define a test user.

# Generate a token

```bash
make generate-test-token email="[test user email]"
```

# Mobile E2E throwaway users

The mobile app's Maestro tests don't share test users. Each test asks the backend for a new, empty user and signs in as it, so tests can't affect each other and can run in parallel (see mobile-client's `dev-client/e2e/README.md`).

`POST /e2e/users`, with the header `X-E2E-Secret: <E2E_FACTORY_SECRET>` and an optional JSON body `{"label": "<test name>"}`, returns `{"id", "email", "access_token", "refresh_token"}`:

- The user has a random `@e2e.invalid` email (a reserved domain that can never receive mail), the default preferences of a new account with email notifications off, and the label as its last name, to find it in Django admin.
- The refresh token lasts 30 minutes, long enough for the app to trade it for its own tokens. The access token lets the test create the user's starting data through the GraphQL API.
- The user expires after 24 hours. Each request first soft-deletes expired throwaway users with their data; the `harddelete` command removes them for good later. Test users with no expiry, like the web client's, are never deleted.

The endpoint only exists when `ENV=development` and `E2E_FACTORY_SECRET` is set; otherwise the route isn't registered. It never takes an email, so it can't be used to get tokens for an existing account.

To set it up locally, generate a secret with `openssl rand -hex 32`, set `E2E_FACTORY_SECRET` to it in both the backend's and the mobile client's secrets `.env` files, then restart the backend.
