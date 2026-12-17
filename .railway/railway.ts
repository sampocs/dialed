// The Railway project `dialed` (environment `production`). Preview with `railway config plan`, apply with
// `railway config apply`. The repo is public, so secrets live in Railway as preserve() values, never here.
// Generated *.up.railway.app domains can't be declared; see docs/deploy.md.
import { defineRailway, github, image, preserve, project, service, volume } from "railway/iac";

const REGION = "us-east4-eqdc4a";
const PG_DATA_MOUNT = "/var/lib/postgresql/data";

export default defineRailway(() => {
  // Billed on bytes used, not on this ceiling. A few hundred rounds are well under a megabyte.
  const postgresVolume = volume("postgres-volume", {
    alerts: { usage: { "100": {}, "80": {}, "95": {} } },
    allowOnlineResize: true,
    region: REGION,
    sizeMB: 1000,
  });

  // The major version must stay 17 once the volume holds a PG 17 data directory.
  const Postgres = service("Postgres", {
    source: image("postgres:17"),
    replicas: { [REGION]: 1 },
    deploy: { requiredMountPath: PG_DATA_MOUNT },
    networking: { privateNetworkEndpoint: "postgres" },
    volumeMounts: { [PG_DATA_MOUNT]: postgresVolume },
    env: {
      POSTGRES_USER: "postgres",
      POSTGRES_PASSWORD: preserve(),
      POSTGRES_DB: "railway",
      // initdb refuses a non-empty directory, and the volume root holds lost+found.
      PGDATA: `${PG_DATA_MOUNT}/pgdata`,
      DATABASE_URL: "postgresql://${{POSTGRES_USER}}:${{POSTGRES_PASSWORD}}@${{RAILWAY_PRIVATE_DOMAIN}}:5432/${{POSTGRES_DB}}",
    },
  });

  // One container: migrations at startup, then uvicorn.
  const api = service("api", {
    // Every push to main redeploys (no watch patterns: Railway judged PR merge commits by their empty file lists
    // and skipped them in Chestnut). An app-only push costs a few seconds of downtime, which the app's outbox absorbs.
    // Railway builds the Dockerfile in the root directory without being told to.
    // checkSuites: deploy a commit only after its GitHub Actions checks (.github/workflows/ci.yaml) pass.
    source: github("sampocs/dialed", { branch: "main", rootDirectory: "server", checkSuites: true }),
    deploy: { healthcheckPath: "/health" },
    replicas: { [REGION]: 1 },
    env: {
      DATABASE_URL: Postgres.env.DATABASE_URL,
      APPLE_BUNDLE_ID: "io.github.sampocs.dialed",
      // Pinned because the generated domain targets port 8000.
      PORT: "8000",
    },
  });

  return project("dialed", {
    resources: [Postgres, api, postgresVolume],
  });
});
