// The Railway project `dialed` (environment `production`). Preview with `railway config plan`, apply with
// `railway config apply`. The repo is public, so nothing secret may live here; the API needs no secrets today.
// Generated *.up.railway.app domains can't be declared; see docs/deploy.md.
import { defineRailway, github, project, service, volume } from "railway/iac";

const REGION = "us-east4-eqdc4a";
const DATA_MOUNT = "/data";

export default defineRailway(() => {
  // Holds the SQLite database. Billed on bytes used, not on this ceiling; a few hundred rounds are under a megabyte.
  const apiData = volume("api-data", {
    alerts: { usage: { "100": {}, "80": {}, "95": {} } },
    allowOnlineResize: true,
    region: REGION,
    sizeMB: 1000,
  });

  // One container: migrations run at startup, then uvicorn. A single replica, because SQLite is a local file.
  const api = service("api", {
    // Every push to main redeploys once CI passes (checkSuites: .github/workflows/ci.yaml). No watch patterns:
    // Railway judged a PR's merge commit by its own (empty) file list and skipped it in Chestnut. A deploy costs a
    // few seconds of downtime, since the volume can't be mounted twice; the app's outbox absorbs it.
    // Railway builds the Dockerfile in the root directory without being told to.
    source: github("sampocs/dialed", { branch: "main", rootDirectory: "server", checkSuites: true }),
    deploy: { healthcheckPath: "/health", requiredMountPath: DATA_MOUNT },
    replicas: { [REGION]: 1 },
    volumeMounts: { [DATA_MOUNT]: apiData },
    env: {
      DATABASE_PATH: `${DATA_MOUNT}/dialed.db`,
      APPLE_BUNDLE_ID: "io.github.sampocs.dialed",
      // Pinned because the generated domain targets port 8000.
      PORT: "8000",
    },
  });

  return project("dialed", {
    resources: [api, apiData],
  });
});
