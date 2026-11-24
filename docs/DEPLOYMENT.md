# Deployment (Linux server)

Not yet run: Docker was not available where this was developed. Expect to check each step.

1. Install Docker Engine with the Compose plugin. Point a DNS name at the server; open ports 80 and 443 only.
2. Copy the project and create `.env` from `.env.example`:

   ```
   ACM_ENVIRONMENT=production
   ACM_SECRET_KEY=<48 random bytes>
   ACM_ENCRYPTION_KEY=<Fernet key>
   ACM_COOKIE_SECURE=true
   POSTGRES_PASSWORD=<random, URL-safe characters>
   PUBLIC_HOST=shop.example.com
   ACM_ALLOW_LIVE_ACTIONS=false
   ```

   Production refuses to start with default or missing keys. `chmod 600 .env` and keep an offline copy.
3. `docker compose --profile production up -d --build`. Caddy obtains the certificate.
4. Open the site **immediately** and create the owner account: until then anyone who reaches it could.
5. Leave the server lock closed until a simulation run and one test draft look right. Then set `ACM_ALLOW_LIVE_ACTIONS=true`,
   run `docker compose up -d`, and turn on the Live switch in Automations.

**Update:** take a backup, `git pull`, `docker compose --profile production up -d --build` (migrations run first).

**Backups:** nightly dumps in `./backups`, 14 days. Copy them and the `storage` volume off the server. Test a restore:
`docker compose exec -T db createdb -U acm verify && docker compose exec -T db pg_restore -U acm -d verify --no-owner < backups/<file>.dump`.

**Key rotation:** put a new key first, `ACM_ENCRYPTION_KEY=new,old`; re-save each credential and reconnect shops; then drop the old key.

**S3:** set `ACM_STORAGE_BACKEND=s3` and the `ACM_S3_*` values before uploading files; existing local files are not migrated.

**Ollama:** set `DOCKER_OLLAMA_URL`. On Linux it must listen on the Docker bridge, firewalled from the internet.

**Incident:** press Emergency stop. If the site is unreachable: `docker compose stop worker beat api`.
Then check Activity Logs > External operations for unconfirmed actions.
