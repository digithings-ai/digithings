-- Synthetic COPY blocks for the product-user dry run. Fake ids only.
-- project: core
COPY "auth"."users" ("id", "email", "encrypted_password", "email_confirmed_at", "confirmation_token") FROM stdin;
user-core-shared	shared@example.test	secret-hash	2020-01-01 00:00:00+00	token-should-not-leak
user-core-only	only-core@example.test	secret-hash	2020-01-02 00:00:00+00	\N
user-core-unverified	unverified@example.test	secret-hash	\N	\N
\.
COPY "auth"."identities" ("provider_id", "user_id", "identity_data", "provider") FROM stdin;
subj-core-google	user-core-shared	{"email":"shared@example.test"}	google
subj-repeat-sentinel	user-core-only	{}	github
subj-repeat-sentinel	user-core-unverified	{}	github
\.
COPY "public"."workspace_members" ("workspace_id", "user_id", "role", "created_at") FROM stdin;
ws-known	user-core-shared	owner	2020-01-01 00:00:00+00
ws-orphan	user-missing	owner	2020-01-01 00:00:00+00
\.
COPY "public"."workspaces" ("id", "stripe_customer_id", "stripe_subscription_id", "subscription_status") FROM stdin;
ws-known	cus_synthetic	\N	active
ws-empty	\N	\N	none
\.
-- project: twelve-x
COPY "auth"."users" ("id", "email", "encrypted_password", "email_confirmed_at") FROM stdin;
user-twelvex-shared	shared@example.test	secret-hash	2020-01-03 00:00:00+00
\.
COPY "auth"."identities" ("provider_id", "user_id", "identity_data", "provider") FROM stdin;
subj-twelvex-email	user-twelvex-shared	{"email":"shared@example.test"}	email
\.
COPY "public"."fx_hub_grants" ("email", "granted_at", "note") FROM stdin;
grant-person@example.test	2020-01-04 00:00:00+00	not a membership
\.
