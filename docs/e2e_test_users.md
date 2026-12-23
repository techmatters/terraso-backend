# Mobile E2E throwaway users

To set up for local mobile E2E tests, run `npm run e2e:setup` from mobile-client's `dev-client` directory, then restart the backend. It puts the same random `E2E_FACTORY_SECRET` in `~/secrets/terraso-backend/.env` and `~/secrets/terraso-mobile-client/.env`, without printing it. (To do it by hand instead, generate a secret with `openssl rand -hex 32` and set `E2E_FACTORY_SECRET` to it in both files. Each developer makes their own; it only has to match between their two files.)

The mobile app's Maestro tests don't share test users. Each test asks the backend for a new, empty user and signs in as it, so tests can't affect each other (see mobile-client's `dev-client/e2e/README.md`).

`POST /e2e/users`, with the header `X-E2E-Secret: <E2E_FACTORY_SECRET>` and an optional JSON body `{"label": "<test name>"}`, returns `{"id", "email", "access_token", "refresh_token"}`:

- The user has a random `@e2e.invalid` email (a reserved domain that can never receive mail), the default preferences of a new account with email notifications off, and the label as its last name, to find it in Django admin.
- The refresh token lasts 30 minutes, long enough for the app to trade it for its own tokens. The access token lets the test create the user's starting data through the GraphQL API.
- The user expires after 24 hours. Each request first soft-deletes expired throwaway users with their data; the `harddelete` command removes them for good later. Test users with no expiry, like the web client's, are never deleted.

The endpoint only exists when `ENV=development` and `E2E_FACTORY_SECRET` is set; otherwise the route isn't registered. It never takes an email, so it can't be used to get tokens for an existing account.

# Web client: long-lived test users

(Used by the `terraso-web-client-e2e` repo)
Define a test user in the admin interface at `/admin/e2e_tests/testuser/`, leaving the expiry empty. Then generate a token for it:

```bash
make generate-test-token email="[test user email]"
```
