# SPH Brand Migration

Source defaults, package metadata, test-database guards, and documentation now use the SPH name. These changes do not rename provisioned infrastructure or rewrite local environment files.

## Before deployment

- Back up the database before changing database or role names. PostgreSQL resources are not renamed by this application update. Provision or rename the required resources, migrate data, then update `DATABASE_URL`, `TEST_DATABASE_URL`, and `CONTAINER_DATABASE_URL` in the relevant environment files. The test migration guard now expects `sph_market_test` and `sph_market_test_user`.
- Update `APP_NAME` to `SPH Market`, `JWT_ISSUER` to `sph-market`, and `REFRESH_COOKIE_NAME` to `sph_refresh_token` wherever they are explicitly set. Changing the JWT issuer and refresh-cookie name invalidates existing sessions; users will need to sign in again.
- Rebuild and redeploy both applications so the renamed Python and npm package metadata is used.
- Keep `PAYSTACK_CALLBACK_URL` set to `https://www.sphmarket.com/payment/return` and the frontend `API_ORIGIN` set to `https://api.sphmarket.com`.
- Set Paystack's webhook URL to `https://api.sphmarket.com/api/v1/webhooks/paystack` and configure its signing secret in the backend environment.

Do not switch production database URLs until the target database and role exist and the data migration has been verified.