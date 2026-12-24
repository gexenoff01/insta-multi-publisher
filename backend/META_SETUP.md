# Meta Instagram Login setup

This project uses the Instagram API with Instagram Login (Unified Login), not the Facebook Login flow.

## Redirect URI

Register this exact HTTPS redirect URI in the Instagram Login configuration:

`https://insta-multi-publisher.onrender.com/auth/callback`

Do not use the old placeholder `https://yourdomain.com/auth/callback`.

## Permissions

For Instagram Login, Meta's current Instagram API documentation identifies these scope names:

- `instagram_business_basic`
- `instagram_business_content_publish`

The app currently has older Facebook Login permissions (`instagram_basic`, `instagram_content_publish`, `pages_show_list`, `pages_read_engagement`) in its dashboard. Those belong to the Facebook Login-based Instagram API and should not be assumed to work with Instagram Login. Configure the scopes shown by the exact Unified Login setup in the Meta dashboard.

Official reference: https://developers.facebook.com/documentation/instagram-platform/instagram-api-with-instagram-login

## Current implementation status

The callback URL is deployed and responds, but it is only a landing page. It does not yet validate OAuth state, exchange authorization codes, encrypt/store tokens, or publish content. Do not treat a successful callback page load as an account connection.

Before enabling OAuth code, verify the exact authorization URL, token exchange method, and scope strings generated/displayed by this app's Unified Login configuration. Do not paste App Secret or access tokens into GitHub, chat, or the Android app. Store secrets only in Render environment variables.

## Required Render environment variables (not yet safe to enable)

- `META_APP_ID`
- `META_APP_SECRET`
- `META_REDIRECT_URI=https://insta-multi-publisher.onrender.com/auth/callback`
- `TOKEN_ENCRYPTION_KEY` (generated securely; never commit it)
- `PUBLIC_BASE_URL=https://insta-multi-publisher.onrender.com`

The backend must not enable publishing until OAuth state validation, token encryption, account ownership checks, and Meta's publishing requirements are implemented and tested.
